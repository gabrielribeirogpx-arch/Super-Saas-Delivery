import json
from datetime import datetime, timezone
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.models
from app.core.database import Base, get_db
from app.deps import require_admin_user
from app.models.admin_user import AdminUser
from app.models.finance import OrderPayment
from app.models.ifood_event import IFoodEvent
from app.models.order import Order
from app.models.order_item import OrderItem
from app.routers import admin_ifood_on_demand


def test_native_order_contract_binds_quote_and_exposes_partner_tracking(tmp_path, monkeypatch):
    merchant, quote_id, remote_id = (str(uuid4()) for _ in range(3))
    engine = create_engine(f"sqlite:///{tmp_path / 'on-demand.db'}")
    Base.metadata.create_all(engine, tables=[Order.__table__, OrderItem.__table__, OrderPayment.__table__, IFoodEvent.__table__])
    with Session(engine) as db:
        db.add(Order(
            id=10, tenant_id=1, cliente_nome="Cliente teste", cliente_telefone="5511999990000",
            status="READY", order_type="delivery", itens="Lanche", total_cents=3000, delivery_fee=5,
            destination_lat=-23.55, destination_lng=-46.63,
            delivery_address_json={
                "street": "Rua de Teste", "number": "100", "zip": "01310-100",
                "neighborhood": "Centro", "city": "São Paulo", "state": "SP",
            },
            order_items=[OrderItem(tenant_id=1, name="Lanche", quantity=1, unit_price_cents=2500, subtotal_cents=2500)],
        ))
        db.commit()

    def session():
        with Session(engine) as db:
            yield db

    monkeypatch.setattr(admin_ifood_on_demand, "_order_access", lambda db, tenant: ("token", merchant, True))
    calls = []

    def upstream(request):
        assert request.headers["authorization"] == "Bearer token"
        prefix = f"/shipping/v1.0/merchants/{merchant}/"
        assert request.url.path.startswith(prefix)
        if request.method == "GET":
            assert request.url.path == prefix + "deliveryAvailabilities"
            assert dict(request.url.params) == {"latitude": "-23.55", "longitude": "-46.63"}
            return httpx.Response(200, json={
                "id": quote_id, "expirationAt": "2099-01-01T00:00:00Z",
                "quote": {"netValue": 8}, "deliveryTime": {"min": 900, "max": 1500},
            })
        assert request.url.path == prefix + "orders"
        body = json.loads(request.content)
        calls.append(body)
        assert body["delivery"]["quoteId"] == quote_id
        assert body["customer"]["phone"]["areaCode"] == "11"
        assert body["items"][0]["totalPrice"] == 25
        assert "payments" not in body
        return httpx.Response(202, json={
            "id": remote_id, "trackingUrl": f"https://meupedido.ifood.com.br/{remote_id}",
        })

    application = FastAPI()
    application.include_router(admin_ifood_on_demand.router)
    application.dependency_overrides[get_db] = session
    application.dependency_overrides[require_admin_user] = lambda: AdminUser(id=1, tenant_id=1, role="owner")
    with httpx.Client(transport=httpx.MockTransport(upstream)) as remote, TestClient(application) as client:
        monkeypatch.setattr(admin_ifood_on_demand.httpx, "get", remote.get)
        monkeypatch.setattr(admin_ifood_on_demand.httpx, "post", remote.post)
        path = "/api/admin/ifood-on-demand/10"
        assert client.post(path + "/quote").status_code == 422
        with Session(engine) as db:
            db.add(OrderPayment(order_id=10, tenant_id=1, method="pix", amount_cents=3000, status="paid"))
            db.commit()
        assert client.post(path + "/quote").json()["price"] == 8
        assert client.post(path + "/request", json={"quote_id": str(uuid4())}).status_code == 409
        assert client.post(path + "/request", json={"quote_id": quote_id}).status_code == 202
        assert client.post(path + "/request", json={"quote_id": quote_id}).status_code == 409
        assert len(calls) == 1
        with Session(engine) as db:
            db.add(IFoodEvent(
                event_id=str(uuid4()), tenant_id=1, merchant_id=merchant, order_id=remote_id,
                code="ASSIGN_DRIVER", occurred_at=datetime.now(timezone.utc),
            ))
            db.commit()
        assert client.get(path).json()["shipment"] == {
            "status": "assigned", "tracking_url": f"https://meupedido.ifood.com.br/{remote_id}",
        }
        application.dependency_overrides[require_admin_user] = lambda: AdminUser(id=2, tenant_id=2, role="owner")
        assert client.get(path).status_code == 404
    engine.dispose()
