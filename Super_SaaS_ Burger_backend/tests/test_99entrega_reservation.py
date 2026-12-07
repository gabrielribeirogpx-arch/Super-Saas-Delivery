"""Regression for durable 99Entrega reservations with a simulated provider."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock
from uuid import uuid4
import json
import os
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

import app.models
from app.core.database import Base, get_db
from app.deps import get_request_tenant_id, require_admin_user
from app.models.admin_user import AdminUser
from app.models.finance import OrderPayment
from app.models.order import Order
from app.models.tenant import Tenant
from app.routers import admin_99entrega, admin_ifood_on_demand, orders


@pytest.fixture
def lab(tmp_path):
    socket = os.getenv("FZ_99_PILOT_PG_SOCKET")
    root = None
    if socket:
        path = Path(socket).resolve()
        assert path.parent == Path("/dev/shm") and path.name.startswith("fz-99-pilot-")
        assert (path / ".s.PGSQL.55432").is_socket()
        url = sa.URL.create("postgresql+psycopg", username="fz_fixture", database="postgres",
                            query={"host": str(path), "port": "55432"})
        schema = f"fixture_{uuid4().hex}"
        root = sa.create_engine(url)
        with root.begin() as conn:
            assert conn.scalar(sa.text("SELECT inet_server_addr()")) is None
            conn.execute(sa.schema.CreateSchema(schema))
        engine = sa.create_engine(url.update_query_dict({"options": f"-csearch_path={schema}"}))
    else:
        engine = sa.create_engine(f"sqlite:///{tmp_path / 'fixture.sqlite'}")
    try:
        tables = [Base.metadata.tables[name] for name in (
            "tenants", "customers", "coupons", "admin_users", "orders", "order_items", "order_payments", "order_outbox",
            "native_dispatch_reservations",
        )]
        Base.metadata.create_all(engine, tables=tables)
        app = FastAPI()
        for router in (admin_99entrega.router, admin_ifood_on_demand.router, orders.router):
            app.include_router(router)

        def database():
            with Session(engine) as db:
                yield db

        app.dependency_overrides[get_db] = database
        yield engine, app
    finally:
        engine.dispose()
        if root is not None:
            with root.begin() as conn:
                conn.execute(sa.schema.DropSchema(schema, cascade=True))
            root.dispose()


@pytest.mark.parametrize("outcome", ["success", "timeout", "missing_identity", 6102, 6105, 4002])
def test_creation_retains_reservation_until_detail_confirms(lab, monkeypatch, outcome):
    engine, app = lab
    address = {"street": "Rua Fictícia", "number": "10", "neighborhood": "Centro", "city": "Cidade",
               "state": "SP", "cep": "01000-000"}
    monkeypatch.setenv("FOOD99_ENTREGA_CONNECTIONS", json.dumps({
        str(tenant): {"client_id": f"fixture-{tenant}", "client_secret": "fixture-only",
                      "pickup": {**address, "name": "Loja fictícia", "phone": "11999990000"}}
        for tenant in (17, 18)
    }))
    with Session(engine) as db:
        db.add_all([Tenant(id=17, slug="fixture-one"), Tenant(id=18, slug="fixture-two")])
        db.flush()
        db.add(Order(id=10, tenant_id=17, status="READY", order_type="delivery", itens="Fixture",
                     cliente_nome="Cliente fictício", cliente_telefone="11999990001",
                     total_cents=2000, delivery_address_json=address))
        db.flush()
        db.add(OrderPayment(order_id=10, tenant_id=17, amount_cents=2000, method="pix", status="paid"))
        db.commit()

    user = AdminUser(id=1, tenant_id=17, role="owner")
    foreign_user = AdminUser(id=2, tenant_id=18, role="owner")
    app.dependency_overrides[admin_99entrega.owner] = lambda: user
    app.dependency_overrides[admin_ifood_on_demand.owner] = lambda: user
    app.dependency_overrides[require_admin_user] = lambda: user
    app.dependency_overrides[get_request_tenant_id] = lambda: user.tenant_id
    monkeypatch.setattr(admin_ifood_on_demand, "_access", lambda *_: ("fixture-only", "fixture-merchant"))
    monkeypatch.setattr(httpx, "post", lambda *_a, **_kw: pytest.fail("Disparo iFood inesperado"))
    calls = []
    entered, release = Event(), Event()
    blocking = engine.dialect.name == "postgresql" and outcome in (6102, 6105)
    reference = "fomizero-17-10"

    def provider(request):
        assert request.url.host == "entrega-api.99app.com"
        operation = request.url.path.rsplit("/", 1)[-1]
        calls.append(operation)
        if operation == "token":
            data = {"access_token": "fixture-token"}
        elif operation == "estimate":
            data = {"id": "estimate", "fee": 1290, "currency": "BRL",
                    "expires_time": int(time.time()) + 300, "delivery_distance": 1200}
        elif operation == "create":
            assert json.loads(request.content)["external_order_id"] == reference
            if blocking:
                entered.set()
                assert release.wait(5)
            if outcome == "timeout":
                raise httpx.ReadTimeout("synthetic")
            if type(outcome) is int:
                return httpx.Response(200, json={"errno": outcome})
            data = {"order_id": "fixture-delivery"}
            if outcome == "success":
                data["external_order_id"] = reference
        else:
            assert operation == "detail" and request.url.params["external_order_id"] == reference
            data = {"external_order_id": reference, "status": "delivering"}
        return httpx.Response(200, json={"errno": 0, "data": data})

    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(
        **kwargs, transport=httpx.MockTransport(provider),
    ))
    path = "/api/admin/99entrega/orders/10"
    params = {"quote_id": "estimate", "package_weight": "1kg"}

    def competing_dispatches(client):
        qty = len(calls)
        own = client.patch("/api/orders/10/start-delivery")
        ifood = client.post("/api/admin/ifood-on-demand/10/request", json={"quote_id": str(uuid4())})
        assert [own.status_code, ifood.status_code] == [409, 409]
        assert "99Entrega" in own.json()["detail"]
        assert "sem entregador atribuído" in ifood.json()["detail"]
        assert len(calls) == qty

    with TestClient(app) as client:
        app.dependency_overrides[admin_99entrega.owner] = lambda: foreign_user
        assert client.post(path + "/quote", json={}).status_code == 404
        assert not calls
        app.dependency_overrides[admin_99entrega.owner] = lambda: user
        quote = client.post(path + "/quote", json={})
        assert quote.status_code == 200 and quote.json()["price_cents"] == 1290
        if blocking:
            with ThreadPoolExecutor(4) as pool:
                creation = pool.submit(client.post, path + "/contract", json=params)
                try:
                    assert entered.wait(5)
                    with Session(engine) as db:
                        assert db.get(Order, 10).entrega99_delivery["external_order_id"] == reference
                    waiting, mutex, arrivals = Event(), Lock(), []

                    @sa.event.listens_for(engine, "before_cursor_execute")
                    def observe_lock(conn, cursor, statement, parameters, context, executemany):
                        if "FROM orders" in statement and "FOR UPDATE" in statement:
                            with mutex:
                                arrivals.append(1)
                                if len(arrivals) == 3:
                                    waiting.set()

                    own = pool.submit(client.patch, "/api/orders/10/start-delivery")
                    ifood = pool.submit(client.post, "/api/admin/ifood-on-demand/10/request",
                                        json={"quote_id": str(uuid4())})
                    repeated = pool.submit(client.post, path + "/contract", json=params)
                    assert waiting.wait(4)
                finally:
                    release.set()
                result = creation.result(5)
                assert result.json() == {"status": "pending"}
                assert [own.result(5).status_code, ifood.result(5).status_code] == [409, 409]
                assert repeated.result(5).json() == {"status": "pending"}
        else:
            result = client.post(path + "/contract", json=params)

    with Session(engine) as db:
        booking = db.get(Order, 10).entrega99_delivery
        if outcome == 4002:
            assert result.status_code == 502 and booking is None
            assert calls == ["token", "estimate", "token", "create"]
            return
        expected = "finding" if outcome == "success" else "pending"
        assert booking is not None
        assert (booking["external_order_id"], booking["status"]) == (reference, expected)
    assert result.json() == {"status": expected}
    with TestClient(app) as reopened:
        app.dependency_overrides[admin_99entrega.owner] = lambda: foreign_user
        assert reopened.post(path + "/refresh").status_code == 404
        assert reopened.post(path + "/contract", json=params).status_code == 404
        app.dependency_overrides[admin_99entrega.owner] = lambda: user
        competing_dispatches(reopened)
        assert reopened.post(path + "/contract", json=params).json() == {"status": expected}
        assert reopened.post(path + "/refresh").json() == {"status": "delivering"}
    assert calls == ["token", "estimate", "token", "create", "token", "detail"]
