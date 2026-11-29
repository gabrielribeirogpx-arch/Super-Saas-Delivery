from datetime import datetime, timezone
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_admin_user
from app.models.admin_user import AdminUser
from app.models.ifood_driver_delivery import IFoodDriverDelivery
from app.models.ifood_event import IFoodEvent
from app.models.ifood_order import IFoodOrder
from app.models.tenant import Tenant
from app.routers import admin_ifood_orders


def test_shipping_requests_quote_and_prevents_double_assignment(tmp_path, monkeypatch):
    merchant, order_id, quote_id = (str(uuid4()) for _ in range(3))
    engine = create_engine(f"sqlite:///{tmp_path / 'shipping.db'}")
    for model in (Tenant, IFoodOrder, IFoodEvent, IFoodDriverDelivery):
        model.__table__.create(engine)
    with Session(engine) as db:
        db.add(Tenant(id=1, slug="pilot"))
        db.add(IFoodOrder(
            order_id=order_id, tenant_id=1, merchant_id=merchant, created_at=datetime.now(timezone.utc),
            details={"display_id": "1234", "order_type": "DELIVERY", "delivered_by": "MERCHANT"},
        ))
        db.add(IFoodDriverDelivery(order_id=order_id, destination={}, assigned_driver_id=2))
        db.commit()

    def event(code):
        with Session(engine) as db:
            db.add(IFoodEvent(
                event_id=str(uuid4()), tenant_id=1, merchant_id=merchant, order_id=order_id,
                code=code, occurred_at=datetime.now(timezone.utc),
            ))
            db.commit()

    event("READY_TO_PICKUP")
    for key, value in {
        "ENABLED": "true", "TENANT_ID": "1", "MERCHANT_ID": merchant, "ACCESS_TOKEN": "test-token",
    }.items():
        monkeypatch.setenv(f"IFOOD_PILOT_{key}", value)

    def session():
        with Session(engine) as db:
            yield db

    def quote(url, **kwargs):
        assert url.endswith(f"/shipping/v1.0/orders/{order_id}/deliveryAvailabilities")
        assert kwargs["headers"]["Authorization"] == "Bearer test-token"
        return httpx.Response(200, request=httpx.Request("GET", url), json={
            "id": quote_id, "expirationAt": "2030-01-01T00:00:00Z", "quote": {"netValue": 8.5},
            "deliveryTime": {"min": 1200, "max": 1800},
        })

    requests = []

    def request(url, **kwargs):
        assert url.endswith(f"/shipping/v1.0/orders/{order_id}/requestDriver")
        requests.append(kwargs["json"])
        return httpx.Response(202)

    monkeypatch.setattr(admin_ifood_orders.httpx, "get", quote)
    monkeypatch.setattr(admin_ifood_orders.httpx, "post", request)
    app = FastAPI()
    app.include_router(admin_ifood_orders.router)
    app.dependency_overrides[get_db] = session
    app.dependency_overrides[require_admin_user] = lambda: AdminUser(id=1, tenant_id=1, role="owner")
    root = "/api/admin/ifood-orders"
    path = f"{root}/{order_id}/shipping"
    with TestClient(app) as client:
        assert client.get(path + "/quote").status_code == 409
        with Session(engine) as db:
            delivery = db.query(IFoodDriverDelivery).one()
            delivery.assigned_driver_id = None
            db.commit()
        assert client.get(path + "/quote").json()["price"] == 8.5
        assert client.post(path + "/request", json={"quote_id": quote_id}).status_code == 202
        assert client.post(path + "/request", json={"quote_id": quote_id}).status_code == 409
        assert requests == [{"quoteId": quote_id}]
        assert client.post(f"{root}/{order_id}/dispatch").status_code == 409
        assert client.get(root).json()["orders"][0]["shipping_status"] == "pending"
        assert client.get(root + "/deliveries").json()["deliveries"][0]["can_track"] is False
        event("REQUEST_DRIVER_FAILED")
        assert client.get(root).json()["orders"][0]["can_request_shipping"] is True
        assert client.post(path + "/request", json={"quote_id": quote_id}).status_code == 202
        event("ASSIGN_DRIVER")
        assert client.get(root + "/deliveries").json()["deliveries"][0]["can_track"] is True
    engine.dispose()
