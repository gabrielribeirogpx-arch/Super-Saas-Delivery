from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from pathlib import Path
from threading import Event

from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import BaseModel, StrictInt
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

# Register the existing tables used by the isolated fixture.
import app.models
from app.core.database import Base, get_db
from app.deps import require_admin_user
from app.models.admin_user import AdminUser
from app.models.finance import OrderPayment
from app.models.order import Order
from app.models.tenant import Tenant
from app.services import admin_auth
from app.services.native_dispatch_reservation import NativeDispatchReservation
from manual_delivery_rehearsal_fixture import (
    ManualDeliveryIntent, ManualDeliveryRehearsal, RehearsalAccount, SimulatedLookupProof,
)


class Options(BaseModel):
    minutes: StrictInt | None = None


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setattr(admin_auth, "ADMIN_SESSION_SECRET", "synthetic-local-test-only")
    socket = os.environ.get("FZ_MANUAL_REHEARSAL_PG_SOCKET")
    if socket:
        directory = Path(socket).resolve()
        assert directory.parent == Path("/dev/shm") and directory.name.startswith("fz-delmatch-")
        assert (directory / ".s.PGSQL.55432").is_socket()
        url = sa.URL.create("postgresql+psycopg", username="fz_fixture", database="postgres",
                            query={"host": str(directory), "port": "55432"})
    else:
        url = f"sqlite:///{tmp_path / 'delivery.sqlite'}"

    # Fixture tables are recreated for each test in the disposable database.
    engine = sa.create_engine(url)
    tables = [Base.metadata.tables[name] for name in (
        "tenants", "admin_users", "customers", "coupons", "orders", "order_payments",
        "order_items", "order_outbox",
    )]
    Base.metadata.create_all(engine, tables=tables)
    ManualDeliveryIntent.__table__.create(engine)
    address = {"street": "Rua Sintética", "number": "100B", "city": "Cidade",
               "neighborhood": "Bairro", "state": "CE"}
    with Session(engine) as db:
        db.add_all(Tenant(id=id_, slug=f"fixture-{id_}") for id_ in (1, 2, 3))
        for user_id, tenant_id, role in ((10, 1, "owner"), (11, 1, "owner"), (12, 1, "admin"),
                                          (20, 2, "owner"), (30, 3, "owner")):
            db.add(AdminUser(id=user_id, tenant_id=tenant_id, role=role, active=True,
                             email=f"fixture{user_id}@example.test", name="Fixture", password_hash="unused"))
        for id_, tenant, status, channel, destination in (
            (101, 1, "READY", "pdv", address), (102, 2, "READY", "pdv", address),
            (103, 1, "CANCELADO", "pdv", address), (104, 1, "READY", "pdv", {}),
            (105, 1, "READY", "ifood", address), (106, 1, "READY", "pdv", address),
        ):
            db.add(Order(id=id_, tenant_id=tenant, status=status, channel=channel, order_type="delivery",
                         cliente_nome="Pessoa Fictícia", cliente_telefone="00000000000",
                         itens="Item sintético", valor_total=100, delivery_address_json=destination))
        db.flush()
        for id_, tenant in ((101, 1), (102, 2), (103, 1), (104, 1), (105, 1), (106, 2)):
            db.add(OrderPayment(order_id=id_, tenant_id=tenant, amount_cents=100, method="pix", status="paid"))
        db.commit()

    def cookie(user=10, tenant=1):
        return {"Cookie": "admin_session=" + admin_auth.create_admin_session({
            "user_id": user, "tenant_id": tenant,
        })}

    def application(simulate, accounts=None, lookup=None):
        NativeDispatchReservation.__table__.create(engine, checkfirst=True)
        flow = ManualDeliveryRehearsal(
            accounts if accounts is not None else {
                1: RehearsalAccount(10, "fixture-one"), 2: RehearsalAccount(20, "fixture-two"),
            }, simulate)
        app = FastAPI()

        def database():
            with Session(engine) as db:
                yield db

        app.dependency_overrides[get_db] = database

        @app.post("/fixture/orders/{order_id}/preview")
        def preview(order_id: int, options: Options, db=Depends(get_db), user=Depends(require_admin_user)):
            return flow.preview(db, user, order_id, options.minutes)

        @app.post("/fixture/orders/{order_id}/submit")
        def submit(order_id: int, options: Options, db=Depends(get_db), user=Depends(require_admin_user)):
            return flow.submit(db, user, order_id, options.minutes)

        if lookup is not None:
            @app.post("/fixture/orders/{order_id}/reconcile")
            def reconcile(order_id: int, db=Depends(get_db), user=Depends(require_admin_user)):
                return flow.reconcile(db, user, order_id, lookup)

        return app

    try:
        yield engine, application, cookie
    finally:
        NativeDispatchReservation.__table__.drop(engine, checkfirst=True)
        ManualDeliveryIntent.__table__.drop(engine)
        Base.metadata.drop_all(engine, tables=tables)
        engine.dispose()


def test_preview_and_account_tenant_eligibility(lab):
    engine, app, cookie = lab
    calls = []
    with TestClient(app(lambda *args: calls.append(args))) as client:
        path = "/fixture/orders/101/preview"
        assert client.post(path, json={}).status_code == 401
        assert client.post(path, json={}, headers=cookie(10, 2)).status_code == 401
        assert client.post(path, json={}, headers=cookie(12)).status_code == 403
        assert client.post(path, json={}, headers=cookie(11)).status_code == 404
        assert client.post(path, json={}, headers=cookie(30, 3)).status_code == 404
        assert client.post(path, json={}, headers=cookie(20, 2)).status_code == 404
        assert client.post("/fixture/orders/102/preview", json={}, headers=cookie(20, 2)).status_code == 200
        response = client.post(path, json={"minutes": 15}, headers=cookie())
        assert response.json() == {
            "deliveryAddress": {"streetName": "Rua Sintética", "streetNumber": "100B",
                                "city": "Cidade", "neighborhood": "Bairro", "state": "CE"},
            "customer": {"name": "Pessoa Fictícia", "phone": "00000000000"},
            "type": "DELIVERY", "minutes": 15,
        }
        assert client.post(path, json={"minutes": True}, headers=cookie()).status_code == 422
        assert client.post(path, json={"minutes": 181}, headers=cookie()).status_code == 422
        for id_, code in ((103, 409), (104, 422), (105, 409), (106, 422)):
            response = client.post(f"/fixture/orders/{id_}/submit", json={}, headers=cookie())
            assert response.status_code == code
            if id_ == 104:
                assert "logradouro" in response.json()["detail"]
    with Session(engine) as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(ManualDeliveryIntent)) == 0
    assert calls == []


def test_clicks_share_reservation_before_simulator_returns(lab):
    engine, app, cookie = lab
    started, release = Event(), Event()
    calls = []

    def simulate(intent_id, identity, payload):
        with Session(engine) as db:
            row = db.get(ManualDeliveryIntent, intent_id)
            assert (row.status, row.account_id, row.admin_id) == ("pending", "fixture-one", 10)
            assert row.environment == "simulation" and row.external_reference != intent_id
        assert identity.account_id == "fixture-one" and "shortReference" not in payload
        calls.append(intent_id)
        started.set()
        assert release.wait(5)
        return True

    path = "/fixture/orders/101/submit"
    with TestClient(app(simulate)) as client, ThreadPoolExecutor() as pool:
        first = pool.submit(client.post, path, json={}, headers=cookie())
        try:
            assert started.wait(5)
            second = pool.submit(client.post, path, json={}, headers=cookie()).result(timeout=5)
            assert second.json() == {"mode": "simulated", "intent_id": calls[0], "status": "pending"}
        finally:
            release.set()
        confirmed = first.result(timeout=5).json()
        assert confirmed["status"] == "confirmed_simulated"
        assert client.post(path, json={}, headers=cookie()).json() == confirmed
    assert calls == [confirmed["intent_id"]]


@pytest.mark.parametrize("failure", ["timeout", "interruption", "ambiguous"])
def test_pending_survives_new_app_and_blocks_another_account(lab, failure):
    engine, app, cookie = lab
    calls = []

    def simulate(intent_id, *_):
        calls.append(intent_id)
        if failure == "timeout":
            raise TimeoutError()
        if failure == "interruption":
            raise RuntimeError("simulated interruption")
        return {"success": True}

    path = "/fixture/orders/101/submit"
    with TestClient(app(simulate), raise_server_exceptions=False) as client:
        first = client.post(path, json={}, headers=cookie())
        assert first.status_code == (500 if failure == "interruption" else 200)
        if first.status_code == 200:
            assert first.json()["status"] == "pending"
    engine.dispose()
    with TestClient(app(simulate)) as client:
        replay = client.post(path, json={}, headers=cookie())
        assert replay.json() == {"mode": "simulated", "intent_id": calls[0], "status": "pending"}
    with TestClient(app(simulate, {1: RehearsalAccount(10, "replacement")})) as client:
        assert client.post(path, json={}, headers=cookie()).status_code == 409
    assert len(calls) == 1


def test_application_preview_fails_closed_and_has_no_dispatch(lab, monkeypatch):
    from cryptography.fernet import Fernet
    import json

    from app.main import app
    from app.middleware import tenant_context

    engine, _, cookie = lab

    def database():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    monkeypatch.setattr(tenant_context, "SessionLocal", lambda: Session(engine))
    enable_delmatch_staging(monkeypatch)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
    # A separate test key is made available only to the actual route.
    key = Fernet.generate_key()
    cipher = Fernet(key)
    monkeypatch.setenv("DEL_MATCH_CONNECTION_KEY", key.decode())
    token = "synthetic-delmatch-token"
    sealed = cipher.encrypt(json.dumps({
        "tenant_id": 1, "environment": "staging", "restaurant_token": token,
    }).encode()).decode()
    monkeypatch.setenv("DEL_MATCH_STAGING_CONNECTIONS", json.dumps({"1": sealed, "2": sealed}))
    monkeypatch.delenv("DEL_MATCH_PREVIEW_ENABLED", raising=False)
    monkeypatch.delenv("DEL_MATCH_SEND_ENABLED", raising=False)
    base = "/api/admin/delmatch"
    with closing(TestClient(app, base_url="http://localhost")) as client:
        assert client.get(base + "/availability").status_code == 401
        assert client.get(base + "/availability", headers=cookie()).json() == {
            "preview_enabled": False, "dispatch_enabled": False,
        }
        assert client.get(base + "/orders/101/preview", headers=cookie()).status_code == 404
        monkeypatch.setenv("DEL_MATCH_PREVIEW_ENABLED", "1")
        response = client.get(base + "/orders/101/preview", headers=cookie())
        assert response.json() == {"order_id": 101, "preview_valid": True, "dispatch_enabled": False}
        assert response.headers["cache-control"] == "no-store"
        assert token not in response.text and sealed not in response.text
        assert client.get(base + "/orders/102/preview", headers=cookie()).status_code == 404
        assert client.get(base + "/orders/102/preview", headers=cookie(20, 2)).status_code == 404
        assert client.get(base + "/orders/104/preview", headers=cookie()).status_code == 422
        with ThreadPoolExecutor() as pool:
            requests = [pool.submit(client.post, base + "/orders/101/submit", headers=cookie(), json={"confirmed": True})
                        for _ in range(2)]
            assert [request.result(timeout=5).status_code for request in requests] == [404, 404]
        for field, value in (
            ("assigned_delivery_user_id", 10),
            ("ifood_on_demand", {"fixture": True}),
            ("entrega99_delivery", {"fixture": True}),
        ):
            # Emulate the existing provider's write while the Del Match request races it.
            with Session(engine) as competing_provider, ThreadPoolExecutor() as pool:
                order = competing_provider.get(Order, 101)
                setattr(order, field, value)
                competing_provider.flush()
                blocked = pool.submit(client.post, base + "/orders/101/submit", headers=cookie(), json={"confirmed": True})
                assert blocked.result(timeout=5).status_code == 404
                competing_provider.commit()
            assert client.get(base + "/orders/101/preview", headers=cookie()).status_code == 409
            with Session(engine) as db:
                setattr(db.get(Order, 101), field, None)
                db.commit()
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
        assert not client.get(base + "/availability", headers=cookie()).json()["preview_enabled"]
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
        monkeypatch.delenv("DEL_MATCH_CONNECTION_KEY")
        assert not client.get(base + "/availability", headers=cookie()).json()["preview_enabled"]
    with Session(engine) as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(ManualDeliveryIntent)) == 0


@pytest.mark.parametrize(("winner", "pre_effect"), [
    ("99entrega", False), ("ifood", False), ("delmatch", False),
    ("99entrega", True), ("ifood", True), ("own", False), ("delmatch_real", False),
])
def test_cross_provider_posts_share_durable_owner(lab, monkeypatch, winner, pre_effect):
    from datetime import datetime, timezone
    from uuid import uuid4
    import httpx
    from app.deps import get_current_delivery_user, get_request_tenant_id
    from app.models.order_item import OrderItem
    from app.routers import admin_99entrega, admin_delmatch_preview, admin_ifood_on_demand, driver_api, orders
    from app.services.native_dispatch_reservation import NativeDispatchReservation

    engine, app, cookie = lab
    enable_delmatch_staging(monkeypatch)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
    monkeypatch.setenv("NATIVE_DISPATCH_RESERVATION_TENANTS", "1")
    NativeDispatchReservation.__table__.create(engine, checkfirst=True)
    from app.services import delmatch_registration

    enable_delmatch_send(monkeypatch)
    quote_id = str(uuid4())
    with Session(engine) as db:
        order = db.get(Order, 101)
        order.destination_lat, order.destination_lng = -23.55, -46.63
        order.delivery_address_json = {**order.delivery_address_json, "cep": "01000-000"}
        order.order_items = [OrderItem(tenant_id=1, name="Fixture", quantity=1,
                                       unit_price_cents=100, subtotal_cents=100)]
        expiry = datetime(2099, 1, 1, tzinfo=timezone.utc).isoformat()
        order.ifood_on_demand_quote = {"quote_id": quote_id, "merchant": "fixture-merchant",
                                      "expires_at": expiry, "price": 5,
                                      "address": admin_ifood_on_demand._address(order)}
        order.entrega99_quote = {"id": "fixture-quote", "client_id": "fixture-99",
                                "expires_at": expiry, "pickup": {},
                                "dropoff": admin_99entrega._destination_address(order),
                                "vehicle_type": "entrega_moto", "price_cents": 100}
        db.commit()

    entered, release = Event(), Event()
    calls = []

    def effect(provider):
        calls.append(provider)
        assert provider == winner
        with Session(engine) as db:
            assert db.get(NativeDispatchReservation, (1, 101)).provider == provider.removesuffix("_real")
        entered.set()
        assert release.wait(5)

    def ifood_post(*args, **kwargs):
        effect("ifood")
        if pre_effect:
            raise httpx.ConnectTimeout("synthetic pre-effect failure")
        raise httpx.ReadTimeout("synthetic")

    def entrega_token(*_):
        effect("99entrega")
        if pre_effect:
            raise HTTPException(502, "synthetic auth failure")
        return "synthetic"

    def entrega_create(*args, **kwargs):
        raise HTTPException(502, "synthetic ambiguous result")

    def delmatch_send(*_):
        effect("delmatch")
        raise TimeoutError()

    def real_post(_payload):
        effect("delmatch_real")
        return delmatch_registration.RegistrationOutcome.UNKNOWN

    monkeypatch.setattr(delmatch_registration, "post_registration", real_post)
    from fastapi import HTTPException
    connection = admin_99entrega.Connection(client_id="fixture-99", client_secret="synthetic",
                                            pickup={"name": "Loja Fictícia", "phone": "11999990000"})
    monkeypatch.setattr(admin_99entrega, "_connection", lambda *_: (connection, {}))
    monkeypatch.setattr(admin_99entrega, "_token", entrega_token)
    monkeypatch.setattr(admin_99entrega, "_provider_post", entrega_create)
    monkeypatch.setattr(admin_ifood_on_demand, "_access", lambda *_: ("synthetic", "fixture-merchant"))
    monkeypatch.setattr(admin_ifood_on_demand.httpx, "post", ifood_post)

    def lookup_without_identity(_):
        # Sanitized HTTP 200 body observed by the Windows utility. This is
        # a fixture input only: the product has no Del Match GET adapter.
        return {
            "success": True,
            "response": {"status": "Awaiting acceptance", "message": ""},
        }

    def application():
        mounted = app(delmatch_send, lookup=lookup_without_identity)
        mounted.include_router(admin_delmatch_preview.router)
        mounted.include_router(admin_99entrega.router)
        mounted.include_router(admin_ifood_on_demand.router)
        mounted.include_router(orders.router)
        mounted.include_router(driver_api.router)

        def tenant(request: Request):
            return int(request.headers.get("X-Fixture-Tenant", "1"))

        mounted.dependency_overrides[get_request_tenant_id] = tenant
        mounted.dependency_overrides[get_current_delivery_user] = lambda: AdminUser(id=12, tenant_id=1)
        return mounted

    actions = {
        "99entrega": ("POST", "/api/admin/99entrega/orders/101/contract", {"quote_id": "fixture-quote", "package_weight": "1kg"}),
        "ifood": ("POST", "/api/admin/ifood-on-demand/101/request", {"quote_id": quote_id}),
        "delmatch": ("POST", "/fixture/orders/101/submit", {}),
        "own": ("PATCH", "/api/orders/101/start-delivery", {}),
    }

    if winner != "delmatch":
        actions["delmatch_real"] = ("POST", "/api/admin/delmatch/orders/101/submit", {"confirmed": True})
    if winner == "delmatch_real":
        del actions["delmatch"]

    def request(client, provider):
        method, path, body = actions[provider]
        return client.request(method, path, json=body, headers=cookie())

    try:
        with TestClient(application()) as client, ThreadPoolExecutor() as pool:
            if winner == "own":
                assert request(client, "own").status_code == 200
                losers = [pool.submit(request, client, provider) for provider in actions if provider != winner]
                assert [job.result(timeout=5).status_code for job in losers] == [409] * len(losers)
                assert not calls
                return
            first = pool.submit(request, client, winner)
            try:
                assert entered.wait(5), first.result(timeout=1).text
                contenders = [] if pre_effect else [
                    pool.submit(request, client, provider) for provider in actions if provider != winner
                ]
            finally:
                release.set()
            result = first.result(timeout=5)
            if pre_effect:
                assert result.status_code == 502
                with Session(engine) as db:
                    assert db.get(NativeDispatchReservation, (1, 101)) is None
                assert request(client, "own").status_code == 200
                assert calls == [winner]
                return
            assert result.status_code in {200, 202}
            assert [job.result(timeout=5).status_code for job in contenders] == [409] * len(contenders)
        engine.dispose()
        if winner in {"delmatch", "delmatch_real"}:
            def ifood_quote(url, **_):
                return httpx.Response(200, request=httpx.Request("GET", url), json={
                    "id": quote_id, "expirationAt": expiry,
                    "quote": {"netValue": 5}, "deliveryTime": {"min": 900, "max": 1200},
                })

            def entrega_quote(_client, path, _payload, **_):
                assert path == "/entrega/v1/order/estimate"
                return {"id": "fixture-quote", "currency": "BRL", "fee": 100,
                        "expires_time": 4070908800}

            monkeypatch.setattr(admin_ifood_on_demand.httpx, "get", ifood_quote)
            monkeypatch.setattr(admin_99entrega, "_token", lambda *_: "synthetic")
            monkeypatch.setattr(admin_99entrega, "_provider_post", entrega_quote)
        if winner == "delmatch_real":
            assert result.json()["state"] == "pending"
            monkeypatch.delenv("DEL_MATCH_SEND_ENABLED")
            monkeypatch.delenv("NATIVE_DISPATCH_RESERVATION_TENANTS")
            monkeypatch.delenv("DEL_MATCH_CONNECTION_KEY")
        with TestClient(application()) as client:
            if winner in {"delmatch", "delmatch_real"}:
                assert client.post("/api/admin/ifood-on-demand/101/quote", headers=cookie()).status_code == 200
                assert client.post("/api/admin/99entrega/orders/101/quote", json={}, headers=cookie()).status_code == 200
                for provider in ("own", "ifood", "99entrega"):
                    assert request(client, provider).status_code == 409
            if winner == "delmatch":
                path = "/fixture/orders/101/reconcile"
                assert client.post(path, headers=cookie(20, 2)).status_code == 404
                pending = result.json()
                assert pending["status"] == "pending"
                assert client.post(path, headers=cookie()).json() == pending
                assert request(client, "delmatch").json() == pending
                for provider in ("own", "ifood", "99entrega"):
                    assert request(client, provider).status_code == 409
                with Session(engine) as db:
                    reservation = db.get(NativeDispatchReservation, (1, 101))
                    assert reservation.provider == "delmatch"
                    assert reservation.delmatch_confirmed is False
                    assert db.get(ManualDeliveryIntent, pending["intent_id"]).status == "pending"
                    assert db.get(Order, 101).status == "READY"
                    assert db.get(NativeDispatchReservation, (2, 102)) is None
            else:
                assert request(client, "own").status_code == 409
                if winner == "delmatch_real":
                    reference = result.json()["reference"]
                    assert request(client, winner).status_code == 404
                    assert client.get("/api/admin/delmatch/availability", headers=cookie()).json() == {
                        "preview_enabled": False, "dispatch_enabled": False,
                    }
                    rows = client.get("/api/delivery/orders", headers=cookie()).json()
                    pending = next(row for row in rows if row["id"] == 101)
                    assert pending["dispatch_reserved"] is True
                    assert pending["delmatch_dispatch"] == "pending"
                    staff = client.get("/api/delivery/orders", headers=cookie(12, 1)).json()
                    staff_order = next(row for row in staff if row["id"] == 101)
                    assert staff_order["dispatch_reserved"] is True
                    assert "delmatch_reference" not in staff_order
                    assert client.post("/api/driver/orders/101/accept").status_code == 409
                    other_response = client.get("/api/delivery/orders", headers={
                        **cookie(20, 2), "X-Fixture-Tenant": "2",
                    })
                    assert other_response.status_code == 200
                    other = other_response.json()
                    assert any(row["id"] == 102 for row in other)
                    assert all("dispatch_reserved" not in row and "delmatch_reference" not in row for row in other)
                    assert pending["delmatch_reference"] == reference
                    assert all("delmatch_reference" not in row for row in rows if row["id"] != 101)
                    with Session(engine) as db:
                        reservation = db.get(NativeDispatchReservation, (1, 101))
                        assert reservation.delmatch_reference == reference
                        assert not reservation.delmatch_confirmed
        assert calls == [winner]
    finally:
        NativeDispatchReservation.__table__.drop(engine)


def test_additive_reservation_migration_round_trip(lab):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    engine, _, _ = lab
    from importlib.util import module_from_spec, spec_from_file_location
    path = Path(__file__).resolve().parents[1] / "alembic/versions/20261204_02_native_dispatch.py"
    spec = spec_from_file_location("native_reservation_migration", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        migration.upgrade()
        assert sa.inspect(conn).has_table("native_dispatch_reservations")
        conn.execute(sa.text("INSERT INTO native_dispatch_reservations (tenant_id, order_id, provider)"
                             " VALUES (1, 101, 'delmatch')"))
        confirmation_spec = spec_from_file_location("confirmation_migration",
            path.with_name("20261204_03_delmatch_confirmation.py"))
        confirmation = module_from_spec(confirmation_spec)
        confirmation_spec.loader.exec_module(confirmation)
        confirmation.upgrade()
        assert not conn.scalar(sa.text("SELECT delmatch_confirmed FROM native_dispatch_reservations"))
        reference_spec = spec_from_file_location("reference_migration",
            path.with_name("20261205_01_delmatch_reference.py"))
        reference = module_from_spec(reference_spec)
        reference_spec.loader.exec_module(reference)
        reference.upgrade()
        outcome_spec = spec_from_file_location("outcome_migration",
            path.with_name("20261205_02_delmatch_outcome.py"))
        outcome = module_from_spec(outcome_spec)
        outcome_spec.loader.exec_module(outcome)
        outcome.upgrade()
        assert conn.scalar(sa.text("SELECT delmatch_outcome FROM native_dispatch_reservations")) is None
        conn.execute(sa.text("UPDATE native_dispatch_reservations SET delmatch_outcome = 'unknown'"))
        with pytest.raises(RuntimeError, match="Preserve"):
            outcome.downgrade()
        conn.execute(sa.text("UPDATE native_dispatch_reservations SET delmatch_outcome = NULL"))
        outcome.downgrade()

        assert sa.inspect(conn).get_indexes("native_dispatch_reservations")[0]["unique"]
        conn.execute(sa.text("UPDATE native_dispatch_reservations SET delmatch_reference = 'fixture'"))
        with pytest.raises(RuntimeError, match="Preserve"):
            reference.downgrade()
        conn.execute(sa.text("UPDATE native_dispatch_reservations SET delmatch_reference = NULL"))
        reference.downgrade()
        confirmation.downgrade()
        assert conn.scalar(sa.text("SELECT provider FROM native_dispatch_reservations")) == "delmatch"
        with pytest.raises(RuntimeError, match="Preserve"):
            migration.downgrade()
        # Simulate an empty disposable schema, never a production release of a pending row.
        conn.execute(sa.text("DELETE FROM native_dispatch_reservations"))
        migration.downgrade()
        assert not sa.inspect(conn).has_table("native_dispatch_reservations")
        assert conn.scalar(sa.text("SELECT count(*) FROM orders")) == 6


def test_reconcile_only_with_proven_identity_after_restart(lab, monkeypatch):
    from dataclasses import replace
    from datetime import datetime, timezone

    from app.services.native_dispatch_reservation import NativeDispatchReservation

    engine, app, cookie = lab
    enable_delmatch_staging(monkeypatch)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
    monkeypatch.setenv("NATIVE_DISPATCH_RESERVATION_TENANTS", "1,2")
    NativeDispatchReservation.__table__.create(engine, checkfirst=True)

    try:
        with Session(engine) as db:
            first, other_store = db.get(Order, 101), db.get(Order, 102)
            first.daily_order_number = other_store.daily_order_number = 7
            first.created_at = other_store.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
            db.add(Order(
                id=107, tenant_id=1, status="READY", channel="pdv", order_type="delivery",
                cliente_nome=first.cliente_nome, cliente_telefone=first.cliente_telefone,
                itens="Outro pedido sintético", valor_total=100,
                delivery_address_json=first.delivery_address_json,
                daily_order_number=7, created_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
            ))
            db.flush()
            db.add(OrderPayment(order_id=107, tenant_id=1, amount_cents=100, method="pix", status="paid"))
            db.commit()

        sent = {}
        pending = {}
        batches = ((101, 10, 1), (107, 10, 1), (102, 20, 2))

        def submit_unknown(intent_id, identity, payload):
            assert "shortReference" not in payload
            sent[intent_id] = identity
            raise TimeoutError()

        def request(client, action, order_id=101, user_id=10, tenant_id=1):
            return client.post(f"/fixture/orders/{order_id}/{action}", json={}, headers=cookie(user_id, tenant_id))

        with TestClient(app(submit_unknown)) as client:
            for order_id, user_id, tenant_id in batches:
                response = request(client, "submit", order_id, user_id, tenant_id)
                assert response.status_code == 200
                pending[order_id] = response.json()
                assert pending[order_id]["status"] == "pending"

        identities = {order_id: sent[result["intent_id"]] for order_id, result in pending.items()}
        assert len({identity.reference for identity in identities.values()}) == 3
        assert identities[101].account_id == identities[107].account_id
        assert identities[101].account_id != identities[102].account_id
        assert all(identities[id_].reference != value["intent_id"] for id_, value in pending.items())

        # New application and new pool connections, same persisted order/tenant binding.
        engine.dispose()
        expected = identities[101]
        observed = []

        def never_send(*_):
            pytest.fail("recovery must not call create")

        def timeout(_):
            raise TimeoutError()

        for lookup in (
            lambda _: {"status": 404},
            timeout,
            lambda _: {"success": True},
            lambda _: {"identity": expected},
            lambda _: SimulatedLookupProof(identities[107]),
            lambda _: SimulatedLookupProof(identities[102]),
            lambda _: SimulatedLookupProof(replace(expected, account_id="wrong-account")),
            lambda _: SimulatedLookupProof(replace(expected, environment="wrong-environment")),
        ):
            with TestClient(app(never_send, lookup=lookup)) as client:
                assert request(client, "reconcile").json() == pending[101]
                assert request(client, "submit").json() == pending[101]

        def lookup_exact(identity):
            observed.append(identity)
            return SimulatedLookupProof(expected)

        with TestClient(app(never_send, lookup=lookup_exact)) as client:
            assert request(client, "reconcile", 101, 20, 2).status_code == 404
            assert request(client, "reconcile", 106).status_code == 404
        with TestClient(app(never_send, {1: RehearsalAccount(10, "fixture-one", "other-env")},
                            lookup_exact)) as client:
            assert request(client, "reconcile").status_code == 409
        with TestClient(app(never_send, {1: RehearsalAccount(10, "other-account")}, lookup_exact)) as client:
            assert request(client, "reconcile").status_code == 409
        assert observed == []

        with TestClient(app(never_send, lookup=lookup_exact)) as client:
            confirmed = {**pending[101], "status": "confirmed_simulated"}
            assert request(client, "reconcile").json() == confirmed
            assert request(client, "reconcile").json() == confirmed
            assert request(client, "submit").json() == confirmed
        assert observed == [expected]

        with Session(engine) as db:
            for order_id, _, tenant_id in batches:
                reservation = db.get(NativeDispatchReservation, (tenant_id, order_id))
                assert reservation.provider == "delmatch"
                assert reservation.delmatch_confirmed is (order_id == 101)
                intent = db.get(ManualDeliveryIntent, pending[order_id]["intent_id"])
                assert intent.external_reference == identities[order_id].reference
                assert intent.status == ("confirmed_simulated" if order_id == 101 else "pending")
    finally:
        NativeDispatchReservation.__table__.drop(engine)


def enable_delmatch_staging(monkeypatch):
    from app.services import manual_delivery_preview, native_dispatch_reservation

    # Startup tests can reload app.core.config. Patch the bindings used by the
    # dispatch and preview guards so this fixture works in either suite order.
    for guard in (manual_delivery_preview, native_dispatch_reservation):
        monkeypatch.setattr(guard.config, "IS_STAGE", True)
        monkeypatch.setattr(guard.config, "IS_PROD", False)


def enable_delmatch_send(monkeypatch):
    import json
    from cryptography.fernet import Fernet

    enable_delmatch_staging(monkeypatch)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
    monkeypatch.setenv("NATIVE_DISPATCH_RESERVATION_TENANTS", "1,2")
    monkeypatch.setenv("DEL_MATCH_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("DEL_MATCH_SEND_ENABLED", "1")
    monkeypatch.setenv("DEL_MATCH_SEND_ENVIRONMENT", "staging")
    monkeypatch.setenv("DEL_MATCH_SEND_TENANT_ID", "1")
    key = Fernet.generate_key()
    monkeypatch.setenv("DEL_MATCH_CONNECTION_KEY", key.decode())
    cipher = Fernet(key)
    monkeypatch.setenv("DEL_MATCH_STAGING_CONNECTIONS", json.dumps({
        str(tenant): cipher.encrypt(json.dumps({
            "tenant_id": tenant, "environment": "staging", "restaurant_token": "fixture-only",
        }).encode()).decode() for tenant in (1, 2)
    }))


@pytest.mark.parametrize(("outcome", "expected"), [
    ("success", "requested"), ("negative", "pending"), ("timeout", "pending"),
    ("redirect", "pending"), ("duplicate", "pending"), ("unavailable", "pending"),
    ("ambiguous", "pending"), ("interruption", "pending"), ("other_2xx", "pending"),
    ("write_failure", "pending"),
])
def test_real_registration_with_synthetic_transport(lab, monkeypatch, outcome, expected):
    from email.message import Message
    import json
    from unittest.mock import Mock

    from app.routers.admin_delmatch_preview import router
    from app.services import delmatch_registration as registration
    from app.services.native_dispatch_reservation import NativeDispatchReservation

    engine, build_app, cookie = lab
    enable_delmatch_send(monkeypatch)
    NativeDispatchReservation.__table__.create(engine, checkfirst=True)

    def application():
        app = build_app(lambda *_: pytest.fail("fixture submit called"))
        app.include_router(router)
        return app

    entered, release = Event(), Event()
    calls = []

    def exchange(method, path, *, body, headers):
        assert method == "POST" and path == "/api/deliveries/default/"
        assert headers["Content-Type"] == "application/json" and "Authorization" not in headers
        payload = json.loads(body)
        assert payload["merchant"] == {"restaurantId": "fixture-only"}
        assert payload["type"] == "DELIVERY"
        assert set(payload["deliveryAddress"]) >= {"streetName", "streetNumber", "city", "state", "neighborhood"}
        with Session(engine) as db:
            reserved = db.get(NativeDispatchReservation, (1, 101))
            assert reserved.delmatch_reference == payload["shortReference"]
            assert not reserved.delmatch_confirmed
        calls.append(payload["shortReference"])
        entered.set()
        assert release.wait(5)

    def connect(host, port, *, timeout, context):
        assert (host, port, timeout) == ("homl.delmatchapp.com", 443, 8)
        assert context.check_hostname
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Location"] = "https://fixture.invalid"
        response = Mock(headers=headers, status={"redirect": 301, "duplicate": 400, "unavailable": 503, "other_2xx": 201}.get(outcome, 200))
        response.read.return_value = json.dumps({
            "success": {"success": True, "write_failure": True, "other_2xx": True, "ambiguous": "true"}.get(outcome, False),
            "message": "fixture-only",
        }).encode()
        client = Mock()
        client.request.side_effect = exchange
        client.getresponse.return_value = response
        if outcome == "timeout":
            client.getresponse.side_effect = TimeoutError()
        if outcome == "interruption":
            client.getresponse.side_effect = RuntimeError("simulated interruption")
        return client

    transport = Mock(side_effect=connect)
    monkeypatch.setattr(registration.http.client, "HTTPSConnection", transport)
    if outcome == "write_failure":
        from sqlalchemy import event
        from sqlalchemy.exc import OperationalError

        @event.listens_for(engine, "before_cursor_execute")
        def fail_result_write(conn, cursor, statement, parameters, context, executemany):
            if statement.startswith("UPDATE native_dispatch_reservations"):
                raise OperationalError(None, None, RuntimeError("synthetic"))

    path = "/api/admin/delmatch/orders/101/submit"

    def post(client, headers=None):
        return client.post(path, headers=headers or cookie(), json={"confirmed": True})

    try:
        with TestClient(application(), raise_server_exceptions=False) as client, ThreadPoolExecutor() as pool:
            monkeypatch.delenv("DEL_MATCH_SEND_ENABLED")
            assert post(client).status_code == 404
            monkeypatch.setenv("DEL_MATCH_SEND_ENABLED", "1")
            assert post(client, cookie(20, 2)).status_code == 404
            assert post(client, cookie(12, 1)).status_code == 404
            with monkeypatch.context() as blocked:
                blocked.delenv("DEL_MATCH_SEND_ENVIRONMENT")
                assert post(client).status_code == 404
                blocked.setenv("DEL_MATCH_SEND_ENVIRONMENT", "production")
                assert post(client).status_code == 404
                blocked.setenv("DEL_MATCH_SEND_ENVIRONMENT", "staging")
                blocked.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
                assert post(client).status_code == 404
                blocked.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
                blocked.delenv("DEL_MATCH_CONNECTION_KEY")
                assert post(client).status_code == 404
                blocked.setenv("DEL_MATCH_STAGING_CONNECTION_KEY", "invalid")
                assert post(client).status_code == 404
            assert client.post(path, headers=cookie(), json={"confirmed": False}).status_code == 422
            assert client.post(path.replace("/101/", "/102/"), headers=cookie(),
                               json={"confirmed": True}).status_code == 404
            assert client.post(path.replace("/101/", "/106/"), headers=cookie(),
                               json={"confirmed": True}).status_code == 422
            transport.assert_not_called()
            first = pool.submit(post, client)
            try:
                assert entered.wait(5)
                pending = pool.submit(post, client).result(timeout=5)
                assert pending.json() == {"state": "pending", "reference": calls[0]}
            finally:
                release.set()
            reply = first.result(timeout=5)
            if outcome == "interruption":
                assert reply.status_code == 500
            else:
                assert reply.json() == {"state": expected, "reference": calls[0]}
                assert "fixture-only" not in reply.text

        engine.dispose()
        with TestClient(application()) as client:
            assert post(client).json() == {"state": expected, "reference": calls[0]}
        transport.assert_called_once()
        with Session(engine) as db:
            reserved = db.get(NativeDispatchReservation, (1, 101))
            assert reserved.delmatch_outcome == {
                "success": "accepted", "negative": "rejected",
            }.get(outcome, "unknown")
            assert (reserved.delmatch_observed_at is None) == (outcome in {"interruption", "write_failure"})
            assert reserved.delmatch_confirmed is (expected == "requested")
            assert reserved.delmatch_reference == calls[0]
            assert db.get(Order, 101).status == "READY"
    finally:
        NativeDispatchReservation.__table__.drop(engine)


def test_process_exit_after_stub_post_preserves_dispatch(lab, monkeypatch, tmp_path):
    import multiprocessing
    from unittest.mock import Mock

    from fastapi import HTTPException
    from app.services import delmatch_registration as registration
    from app.services.native_dispatch_reservation import NativeDispatchReservation, reserve_dispatch

    engine, _, _ = lab
    if engine.dialect.name != "postgresql" or "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("requires disposable PostgreSQL and fork")
    enable_delmatch_send(monkeypatch)
    NativeDispatchReservation.__table__.create(engine, checkfirst=True)
    trace = tmp_path / "stub-reference"

    def stub_request(method, path, *, body, headers):
        import json
        assert (method, path) == ("POST", registration.PATH)
        with trace.open("x") as output:
            output.write(json.loads(body)["shortReference"])

    response = Mock(status=200)
    response.headers.get_content_type.return_value = "application/json"
    response.read.side_effect = lambda _: os._exit(77)
    client = Mock()
    client.request.side_effect = stub_request
    client.getresponse.return_value = response
    monkeypatch.setattr(registration.http.client, "HTTPSConnection", lambda *_a, **_kw: client)

    def worker():
        engine.dispose(close=False)
        with Session(engine) as db:
            order = db.scalar(sa.select(Order).where(Order.id == 101, Order.tenant_id == 1).with_for_update())
            registration.register_order(db, order, "fixture-only")

    process = multiprocessing.get_context("fork").Process(target=worker)
    try:
        process.start()
        process.join(10)
        assert process.exitcode == 77
        reference = trace.read_text()
        engine.dispose()
        with Session(engine) as db:
            order = db.scalar(sa.select(Order).where(Order.id == 101, Order.tenant_id == 1).with_for_update())
            row = db.get(NativeDispatchReservation, (1, 101))
            assert (row.delmatch_reference, row.delmatch_outcome, row.delmatch_observed_at) == (
                reference, "unknown", None,
            )
            assert registration.register_order(db, order, "fixture-only") == {
                "state": "pending", "reference": reference,
            }
            monkeypatch.delenv("NATIVE_DISPATCH_RESERVATION_TENANTS")
            for provider in ("own", "99entrega", "ifood"):
                with pytest.raises(HTTPException) as error:
                    reserve_dispatch(db, order, provider)
                assert error.value.status_code == 409
    finally:
        if process.is_alive():
            process.kill()
            process.join()
        NativeDispatchReservation.__table__.drop(engine)
