import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_admin_user
from app.models.admin_user import AdminUser
from app.models.ifood_event import IFoodEvent
from app.models.ifood_order import IFoodOrder
from app.models.tenant import Tenant
from app.routers import admin_ifood_orders
from app.services.ifood_orders import ORDERS_URL, import_pilot_orders


def test_order_import_retry_deduplicates_and_waits_for_confirmation_event(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'ifood-orders.db'}")
    for model in (Tenant, IFoodEvent, IFoodOrder):
        model.__table__.create(engine)
    now = datetime.now(timezone.utc)
    merchant_id = uuid4()
    order_id = str(uuid4())
    with Session(engine) as db:
        db.add_all([Tenant(id=1, slug="pilot"), Tenant(id=2, slug="other")])
        db.add(IFoodEvent(
            event_id=str(uuid4()), tenant_id=1, order_id=order_id,
            merchant_id=str(merchant_id), code="PLACED", occurred_at=now,
        ))
        db.commit()

    request_count = 0

    def details(request):
        nonlocal request_count
        request_count += 1
        assert str(request.url) == f"{ORDERS_URL}/{order_id}"
        if request_count == 1:
            return httpx.Response(404)
        return httpx.Response(200, json={
            "id": order_id, "merchant": {"id": str(merchant_id)},
            "category": "FOOD", "isTest": request_count != 2,
            "createdAt": now.isoformat(), "displayId": "001",
            "orderType": "DELIVERY", "total": {"orderAmount": 29.90},
            "delivery": {"deliveredBy": "IFOOD"},
            "items": [{"name": "Burger", "quantity": 1, "options": [{"name": "Bacon", "quantity": 1}]}],
            "payments": {"methods": [{"method": "PIX", "type": "ONLINE", "transaction": {"secret": True}}]},
        })

    with Session(engine) as db, httpx.Client(transport=httpx.MockTransport(details)) as client:
        args = (client, db, "pilot-token", 1, merchant_id)
        assert import_pilot_orders(*args) == 0
        assert import_pilot_orders(*args) == 0
        assert import_pilot_orders(*args) == 1
        assert import_pilot_orders(*args) == 0
        assert request_count == 3

    monkeypatch.setenv("IFOOD_PILOT_ENABLED", "true")
    monkeypatch.setenv("IFOOD_PILOT_ACCESS_TOKEN", "pilot-token")
    monkeypatch.setenv("IFOOD_PILOT_MERCHANT_ID", str(merchant_id))
    monkeypatch.setenv("IFOOD_PILOT_TENANT_ID", "1")
    remote_calls = []
    own_order_id = str(uuid4())

    def order_action(request):
        remote_calls.append(request)
        assert request.method == "POST"
        assert str(request.url) in {
            f"{ORDERS_URL}/{order_id}/confirm", f"{ORDERS_URL}/{order_id}/readyToPickup",
            f"{ORDERS_URL}/{own_order_id}/dispatch",
        }
        assert request.headers["authorization"] == "Bearer pilot-token"
        if len(remote_calls) == 2:
            return httpx.Response(503)
        return httpx.Response(202)

    transport = httpx.MockTransport(order_action)
    http_client = httpx.Client
    monkeypatch.setattr(admin_ifood_orders.httpx, "Client", lambda **kwargs: http_client(transport=transport, **kwargs))

    def open_session():
        with Session(engine) as db:
            yield db

    user = AdminUser(id=1, tenant_id=1, role="operator")
    app = FastAPI()
    app.include_router(admin_ifood_orders.router)
    app.dependency_overrides[get_db] = open_session
    app.dependency_overrides[require_admin_user] = lambda: user
    path = "/api/admin/ifood-orders"
    with TestClient(app) as client:
        order = client.get(path).json()["orders"][0]
        assert order["can_confirm"] is True
        assert order["can_mark_ready"] is False
        deliveries_path = f"{path}/deliveries"
        initial_delivery = client.get(deliveries_path).json()["deliveries"][0]
        assert initial_delivery["order_id"] == order_id
        assert initial_delivery["state"] == "PLACED" and initial_delivery["can_track"] is False
        assert order["delivered_by"] == "IFOOD"
        assert client.post(f"{path}/{order_id}/ready").status_code == 409
        assert order["payment"] == [{"method": "PIX", "type": "ONLINE"}]
        with Session(engine) as db:
            db.get(IFoodOrder, order_id).created_at = now - timedelta(minutes=9)
            db.commit()
        assert client.post(f"{path}/{order_id}/confirm").status_code == 409
        assert not remote_calls
        with Session(engine) as db:
            db.get(IFoodOrder, order_id).created_at = now
            db.commit()
        assert client.post(f"{path}/{order_id}/confirm").status_code == 202
        assert client.post(f"{path}/{order_id}/confirm").status_code == 202
        assert len(remote_calls) == 1
        order = client.get(path).json()["orders"][0]
        assert order["state"] == "PLACED" and order["confirmation_pending"] is True
        with Session(engine) as db:
            db.add(IFoodEvent(
                event_id=str(uuid4()), tenant_id=1, order_id=order_id, merchant_id=str(merchant_id),
                code="CONFIRMED", occurred_at=now + timedelta(seconds=1),
            ))
            db.commit()
        order = client.get(path).json()["orders"][0]
        assert order["state"] == "CONFIRMED" and order["confirmation_pending"] is False
        assert order["can_mark_ready"] is True
        assert client.post(f"{path}/{order_id}/ready").status_code == 502
        assert client.get(path).json()["orders"][0]["can_mark_ready"] is True
        assert client.post(f"{path}/{order_id}/ready").json() == {"ready_pending": True}
        assert client.post(f"{path}/{order_id}/ready").json() == {"ready_pending": True}
        assert [request.url.path.rsplit("/", 1)[-1] for request in remote_calls] == [
            "confirm", "readyToPickup", "readyToPickup",
        ]
        order = client.get(path).json()["orders"][0]
        assert order["state"] == "CONFIRMED" and order["ready_pending"] is True
        assert client.get(deliveries_path).json()["deliveries"][0]["ready_pending"] is True
        assert order["can_mark_ready"] is False
        with Session(engine) as db:
            db.add(IFoodEvent(
                event_id=str(uuid4()), tenant_id=1, order_id=order_id, merchant_id=str(merchant_id),
                code="READY_TO_PICKUP", occurred_at=now + timedelta(seconds=2),
            ))
            db.commit()
        order = client.get(path).json()["orders"][0]
        assert order["state"] == "READY_TO_PICKUP" and order["ready_pending"] is False
        assert client.post(f"{path}/{order_id}/ready").json() == {"ready_pending": False}
        assert len(remote_calls) == 3
        tracking_path = f"{path}/{order_id}/tracking"
        assert client.get(deliveries_path).json()["deliveries"] == [{
            "order_id": order_id, "display_id": "001", "state": "READY_TO_PICKUP",
            "driver_assigned": False, "can_track": False, "ready_pending": False,
        }]
        assert client.get(tracking_path).status_code == 404
        assert client.post(f"{path}/{order_id}/dispatch").status_code == 409
        with Session(engine) as db:
            db.add(IFoodEvent(
                event_id=str(uuid4()), tenant_id=1, order_id=order_id, merchant_id=str(merchant_id),
                code="ASSIGN_DRIVER", occurred_at=now + timedelta(seconds=3),
            ))
            own_order = IFoodOrder(
                order_id=own_order_id, tenant_id=1, merchant_id=str(merchant_id), created_at=now,
                details={"display_id": "002", "order_type": "DELIVERY", "delivered_by": "MERCHANT"},
            )
            db.add(own_order)
            db.commit()
        own_dispatch = f"{path}/{own_order_id}/dispatch"
        assert client.post(own_dispatch).status_code == 409
        with Session(engine) as db:
            db.add(IFoodEvent(
                event_id=str(uuid4()), tenant_id=1, order_id=own_order_id,
                merchant_id=str(merchant_id), code="READY_TO_PICKUP", occurred_at=now,
            ))
            db.commit()
        assert client.post(own_dispatch).json() == {"dispatch_pending": True}
        assert client.post(own_dispatch).json() == {"dispatch_pending": True}
        assert len(remote_calls) == 4
        own = next(item for item in client.get(path).json()["orders"] if item["order_id"] == own_order_id)
        assert (own["state"], own["dispatch_pending"], own["can_dispatch"]) == ("READY_TO_PICKUP", True, False)
        with Session(engine) as db:
            db.add(IFoodEvent(
                event_id=str(uuid4()), tenant_id=1, order_id=own_order_id, merchant_id=str(merchant_id),
                code="DISPATCHED", occurred_at=now + timedelta(seconds=3),
            ))
            db.commit()
        own = next(item for item in client.get(path).json()["orders"] if item["order_id"] == own_order_id)
        assert (own["state"], own["dispatch_pending"], own["can_dispatch"]) == ("DISPATCHED", False, False)
        partner = client.get(deliveries_path).json()["deliveries"]
        assert len(partner) == 1 and partner[0]["can_track"] is True
        def tracking(token, requested_id):
            assert (token, requested_id) == ("pilot-token", order_id)
            return {"latitude": -23.55, "longitude": -46.63}
        monkeypatch.setattr(admin_ifood_orders, "fetch_ifood_tracking", tracking)
        assert client.get(tracking_path).json() == {"tracking": {"latitude": -23.55, "longitude": -46.63}}
        with Session(engine) as db:
            db.add(IFoodEvent(
                event_id=str(uuid4()), tenant_id=1, order_id=order_id, merchant_id=str(merchant_id),
                code="DELIVERED", occurred_at=now + timedelta(seconds=4),
            ))
            db.commit()
        assert client.get(deliveries_path).json()["deliveries"][0]["state"] == "DELIVERED"
        assert client.get(tracking_path).status_code == 404
        user.tenant_id = 2
        assert client.post(own_dispatch).status_code == 404
        assert client.get(deliveries_path).json() == {"enabled": False, "deliveries": []}
        assert client.get(tracking_path).status_code == 404
        assert client.get(path).json()["orders"] == []
        assert client.post(f"{path}/{order_id}/confirm").status_code == 404
        assert client.post(f"{path}/{order_id}/ready").status_code == 404
    engine.dispose()


@pytest.mark.parametrize("remote_reasons", [
    {"reasons": [{"code": "503", "description": "Item indisponível"}]},
    [
        {"code": "503", "description": "Item indisponível", "enabled": True},
        {"code": "509", "description": "Dificuldades internas", "enabled": False},
    ],
    {"cancellationReasons": [{"cancelCodeId": 503, "reason": "Item indisponível"}]},
])
def test_cancel_uses_remote_reason_and_waits_for_the_ifood_event(tmp_path, monkeypatch, remote_reasons):
    engine = create_engine(f"sqlite:///{tmp_path / 'ifood-cancel.db'}")
    for model in (Tenant, IFoodEvent, IFoodOrder):
        model.__table__.create(engine)
    merchant_id, order_id = str(uuid4()), str(uuid4())
    with Session(engine) as db:
        db.add(Tenant(id=1, slug="pilot"))
        db.add(IFoodOrder(
            order_id=order_id, tenant_id=1, merchant_id=merchant_id,
            created_at=datetime.now(timezone.utc), details={"display_id": "001", "order_type": "DELIVERY"},
        ))
        db.commit()
    monkeypatch.setenv("IFOOD_PILOT_ENABLED", "true")
    monkeypatch.setenv("IFOOD_PILOT_TENANT_ID", "1")
    monkeypatch.setenv("IFOOD_PILOT_MERCHANT_ID", merchant_id)
    monkeypatch.setenv("IFOOD_PILOT_ACCESS_TOKEN", "pilot-token")

    cancellations = []
    refusals = [httpx.Response(400, json={"code": "OrderExceededCancellationDeadline"})]
    reasons = [{"code": "503", "description": "Item indisponível"}]

    def upstream(request):
        assert request.headers["authorization"] == "Bearer pilot-token"
        if request.method == "GET":
            assert str(request.url) == f"{ORDERS_URL}/{order_id}/cancellationReasons"
            return httpx.Response(200, json=remote_reasons)
        assert str(request.url) == f"{ORDERS_URL}/{order_id}/requestCancellation"
        if refusals:
            return refusals.pop()
        cancellations.append(request.content)
        return httpx.Response(202)

    remote_client = httpx.Client
    monkeypatch.setattr(admin_ifood_orders.httpx, "Client", lambda **kwargs: remote_client(
        transport=httpx.MockTransport(upstream), **kwargs,
    ))

    def open_session():
        with Session(engine) as db:
            yield db

    def add_event(code):
        with Session(engine) as db:
            db.add(IFoodEvent(
                event_id=str(uuid4()), tenant_id=1, merchant_id=merchant_id, order_id=order_id,
                code=code, occurred_at=datetime.now(timezone.utc),
            ))
            db.commit()

    user = AdminUser(id=1, tenant_id=1, role="operator")
    app = FastAPI()
    app.include_router(admin_ifood_orders.router)
    app.dependency_overrides[get_db] = open_session
    app.dependency_overrides[require_admin_user] = lambda: user
    path = "/api/admin/ifood-orders"
    cancel_path = f"{path}/{order_id}/cancel"
    with TestClient(app) as client:
        assert client.get(f"{path}/{order_id}/cancellation-reasons").json() == {"reasons": reasons}
        assert client.post(cancel_path, json={"reason": "unknown"}).status_code == 409
        assert client.post(cancel_path, json={"reason": "509"}).status_code == 409
        refused = client.post(cancel_path, json={"reason": "503"})
        assert refused.status_code == 409
        assert refused.json()["detail"] == "O prazo de cancelamento deste pedido no iFood terminou."
        assert client.get(path).json()["orders"][0]["cancellation_status"] is None
        assert client.post(cancel_path, json={"reason": "503"}).status_code == 202
        assert client.post(cancel_path, json={"reason": "503"}).json() == {"cancellation_status": "pending"}
        assert [json.loads(body) for body in cancellations] == [
            {"cancellationCode": "503", "reason": "Item indisponível"},
        ]
        order = client.get(path).json()["orders"][0]
        assert (order["state"], order["cancellation_status"], order["can_cancel"]) == ("PLACED", "pending", False)
        add_event("CANCELLATION_REQUEST_FAILED")
        order = client.get(path).json()["orders"][0]
        assert (order["cancellation_status"], order["can_cancel"]) == ("rejected", True)
        assert client.post(cancel_path, json={"reason": "503"}).status_code == 202
        add_event("CANCELLED")
        order = client.get(path).json()["orders"][0]
        assert (order["state"], order["cancellation_status"], order["can_cancel"]) == ("CANCELLED", None, False)
        assert len(cancellations) == 2
        user.tenant_id = 2
        assert client.get(f"{path}/{order_id}/cancellation-reasons").status_code == 404
        assert client.post(cancel_path, json={"reason": "503"}).status_code == 404
    engine.dispose()
