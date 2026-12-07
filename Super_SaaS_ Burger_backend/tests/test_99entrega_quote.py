import json
import time

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.admin_user import AdminUser
from app.models.order import Order
from app.models.finance import OrderPayment
from app.routers import admin_99entrega


def test_99entrega_quotes_only_eligible_orders_for_configured_tenant(tmp_path, monkeypatch):
    address = {"street": "Rua Teste", "number": "10", "neighborhood": "Centro",
               "city": "São Paulo", "state": "SP", "cep": "01310-100"}
    monkeypatch.setenv("FOOD99_ENTREGA_CONNECTIONS", json.dumps({
        "21": {"client_id": "test", "client_secret": "secret-test", "pickup": {**address, "name": "Loja teste", "phone": "11999998888"}},
    }))
    engine = create_engine(f"sqlite:///{tmp_path / 'quote.db'}")
    Order.__table__.create(engine)
    OrderPayment.__table__.create(engine)
    from app.services.native_dispatch_reservation import NativeDispatchReservation
    NativeDispatchReservation.__table__.create(engine)
    from app.models.order_durability import OrderOutbox
    OrderOutbox.__table__.create(engine)
    with Session(engine) as db:
        for order_id, tenant, status in ((10, 21, "READY"), (11, 22, "READY"), (12, 21, "OUT_FOR_DELIVERY")):
            db.add(Order(id=order_id, tenant_id=tenant, status=status, order_type="delivery",
                         cliente_nome="Cliente teste", cliente_telefone="11999990000", itens="Pedido teste",
                         total_cents=2000, delivery_address_json=address))
        db.flush()
        db.add(OrderPayment(order_id=10, tenant_id=21, amount_cents=2000, method="pix", status="paid"))
        db.commit()

    calls = []

    def provider(request):
        calls.append(request.url.path)
        payload = json.loads(request.content) if request.content else {}
        if request.url.path == "/oauth/v1/token":
            assert payload["grant_type"] == "client_credentials"
            assert payload["scope"] == "entrega.order"
            return httpx.Response(200, json={"errno": 0, "data": {"access_token": "test-token"}})
        if request.url.path.endswith("/create"):
            assert payload["estimate_id"] == "estimate-test"
            assert payload["package_info"] == {"package_type": "food", "package_weight": "1kg"}
            assert payload["pickup_info"]["phone"] == "11999998888"
            assert payload["external_order_id"] == "fomizero-21-10"
            return httpx.Response(200, json={"errno": 0, "data": {
                "order_id": "remote-test", "external_order_id": "fomizero-21-10",
            }})
        if request.url.path.endswith("/detail"):
            assert request.url.params["external_order_id"] == "fomizero-21-10"
            return httpx.Response(200, json={"errno": 0, "data": {
                "external_order_id": "fomizero-21-10", "status": "delivering",
            }})
        assert request.url.path == "/entrega/v1/order/estimate"
        assert request.headers["Authorization"] == "Bearer test-token"
        assert payload["vehicle_type"] == "entrega_car"
        assert payload["external_order_id"] == "fomizero-21-10"
        assert payload["pickup_info"]["structured_address"]["CEP"] == "01310-100"
        assert payload["dropoff_info"]["structured_address"]["street"] == "Rua Teste"
        return httpx.Response(200, json={"errno": 0, "data": {
            "id": "estimate-test", "fee": 1290, "currency": "BRL",
            "expires_time": str(int(time.time()) + 300), "delivery_distance": 3200,
        }})

    original_client = httpx.Client
    monkeypatch.setattr(admin_99entrega.httpx, "Client", lambda **kwargs: original_client(
        **kwargs, transport=httpx.MockTransport(provider),
    ))

    def database():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(admin_99entrega.router)
    app.dependency_overrides[get_db] = database
    user = AdminUser(tenant_id=21, role="owner")
    app.dependency_overrides[admin_99entrega.owner] = lambda: user
    path = "/api/admin/99entrega"
    with TestClient(app) as client:
        assert client.get(f"{path}/availability").json() == {"enabled": True}
        assert client.post(f"{path}/orders/11/quote", json={}).status_code == 404
        assert client.post(f"{path}/orders/12/quote", json={}).status_code == 409
        result = client.post(f"{path}/orders/10/quote", json={"vehicle_type": "entrega_car"})
        assert result.status_code == 200
        assert result.headers["Cache-Control"] == "no-store"
        assert result.json()["price_cents"] == 1290
        contract = {"quote_id": "estimate-test", "package_weight": "1kg"}
        assert client.post(f"{path}/orders/10/contract", json={**contract, "quote_id": "outro"}).status_code == 409
        for _ in range(2):
            assert client.post(f"{path}/orders/10/contract", json=contract).json() == {"status": "finding"}
        assert client.post(f"{path}/orders/10/quote", json={}).status_code == 409
        assert client.post(f"{path}/orders/10/refresh").json() == {"status": "delivering"}
        user.tenant_id = 22
        assert client.get(f"{path}/availability").json() == {"enabled": False}
        assert client.post(f"{path}/orders/11/quote", json={}).status_code == 409
    assert calls == [
        "/oauth/v1/token", "/entrega/v1/order/estimate",
        "/oauth/v1/token", "/entrega/v1/order/create",
        "/oauth/v1/token", "/entrega/v1/order/detail",
    ]


def test_marketplace_quote_requires_online_payment_and_uses_store_entrega_api(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    import pytest
    from fastapi import HTTPException, Response
    from app.routers import admin_food99_entrega as integration

    order_id = "5764704118019001066"
    address = {"street": "Rua Teste", "neighborhood": "Centro", "city": "São Paulo", "state": "SP", "cep": "01310100"}
    details = {"delivery_type": 2, "pay_type": 2, "shop": address, "receive_address": address}
    monkeypatch.setattr(integration, "_credentials", lambda *_: ("app", "test", "loja", "123"))
    monkeypatch.setattr(integration, "_load_food99_order", lambda *_: SimpleNamespace(card={"status": "ready", "delivery_type": 2}))
    monkeypatch.setattr(integration, "fetch_order", lambda *_: details)
    provider = Mock(return_value={"id": "estimate-test", "fee": 600, "currency": "R$",
                                  "expires_time": int(time.time()) + 300, "delivery_duration": 33})
    monkeypatch.setattr(integration, "request_entrega", provider)
    db = Mock()
    db.scalar.return_value = None
    user = AdminUser(tenant_id=21, role="owner")
    with pytest.raises(HTTPException) as unpaid:
        integration.quote(order_id, integration.Food99QuoteRequest(), Response(), user, db)
    assert unpaid.value.status_code == 409
    provider.assert_not_called()

    details["pay_type"] = 1
    result = integration.quote(order_id, integration.Food99QuoteRequest(), Response(), user, db)
    assert result["price_cents"] == 600 and result["duration_minutes"] == 33
    assert provider.call_args.args[-1] == "/v3/entrega/order/estimation"
    assert provider.call_args.kwargs["pickup_info"]["structured_address"]["cep"] == "01310-100"

    assert integration.activate(user, db) == {"enabled": True}
    assert provider.call_args.args[-1] == "/v3/entrega/authorization/register"
