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
from app.routers import admin_99entrega


def test_99entrega_quotes_only_eligible_orders_for_configured_tenant(tmp_path, monkeypatch):
    address = {"street": "Rua Teste", "number": "10", "neighborhood": "Centro",
               "city": "São Paulo", "state": "SP", "cep": "01310-100"}
    monkeypatch.setenv("FOOD99_ENTREGA_CONNECTIONS", json.dumps({
        "21": {"client_id": "test", "client_secret": "secret-test", "pickup": address},
    }))
    engine = create_engine(f"sqlite:///{tmp_path / 'quote.db'}")
    Order.__table__.create(engine)
    with Session(engine) as db:
        for order_id, tenant, status in ((10, 21, "READY"), (11, 22, "READY"), (12, 21, "OUT_FOR_DELIVERY")):
            db.add(Order(id=order_id, tenant_id=tenant, status=status, order_type="delivery",
                         cliente_telefone="", itens="Pedido teste", delivery_address_json=address))
        db.commit()

    calls = []

    def provider(request):
        calls.append(request.url.path)
        payload = json.loads(request.content)
        if request.url.path == "/oauth/v1/token":
            assert payload["grant_type"] == "client_credentials"
            assert payload["scope"] == "entrega.order"
            return httpx.Response(200, json={"errno": 0, "data": {"access_token": "test-token"}})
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
        user.tenant_id = 22
        assert client.get(f"{path}/availability").json() == {"enabled": False}
        assert client.post(f"{path}/orders/11/quote", json={}).status_code == 409
    assert calls == ["/oauth/v1/token", "/entrega/v1/order/estimate"]
