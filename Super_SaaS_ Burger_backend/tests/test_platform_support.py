from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.routers import platform_operations as operations


def test_support_requires_write_permission_and_scopes_diagnostics_to_store(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'support.db'}")
    for model in (operations.Tenant, operations.Food99TestOrder, operations.IFoodOrder,
                  operations.IFoodEvent, operations.IFoodConnection, operations.Food99Callback, operations.Food99CallbackFailure,
                  operations.PlatformSupportNote):
        model.__table__.create(engine)
    order_id = "5764704118019001066"
    ifood_id = str(uuid4())
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        db.add_all([
            operations.Tenant(id=21, slug="tempero"),
            operations.Tenant(id=29, slug="outra-loja"),
            operations.Food99TestOrder(
                tenant_id=21, order_id=order_id,
                card={"status": "pending", "created_at": now.isoformat(), "customer_phone": "internal"},
            ),
            operations.Food99CallbackFailure(
                body_digest="failed-digest", tenant_id=21, app_id="123", app_shop_id="shop-test",
                event_type="orderNew", event_timestamp=1, order_id=order_id,
                reason="order_lookup_failed", failed_at=now,
            ),
            operations.Food99Callback(
                body_digest="test-digest", app_id="123", app_shop_id="shop-test",
                event_type="orderNew", event_timestamp=1, received_at=now,
            ),
            operations.IFoodEvent(
                event_id=str(uuid4()), tenant_id=21, merchant_id=str(uuid4()),
                order_id=ifood_id, code="REQUEST_DRIVER_FAILED", occurred_at=now, received_at=now,
            ),
            operations.IFoodEvent(
                event_id=str(uuid4()), tenant_id=21, merchant_id=str(uuid4()),
                order_id=ifood_id, code="PLACED", occurred_at=now, received_at=now,
            ),
        ])
        db.commit()

    def database():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(operations.router)
    app.dependency_overrides[operations.get_db] = database
    app.dependency_overrides[operations.authenticate_platform_operator] = lambda: operations.AdminUser(id=22, name="Operador")
    client = TestClient(app)
    base = "/api/platform/operations/stores"
    notes = f"{base}/21/support-notes"
    diagnostic = lambda store: f"{base}/{store}/order-diagnostic"
    monkeypatch.setenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "22")
    monkeypatch.delenv("FOMIZERO_PLATFORM_SUPPORT_WRITER_IDS", raising=False)
    params = {"source": "99food", "reference": order_id}

    result = client.get(diagnostic(21), params=params)
    assert result.status_code == 200
    assert result.json()["status"] == "pending"
    assert "internal" not in result.text
    assert client.get(diagnostic(29), params=params).status_code == 404
    result = client.get(diagnostic(21), params={"source": "ifood", "reference": ifood_id})
    assert {event["label"] for event in result.json()["events"]} == {
        "Evento iFood: PLACED", "Evento iFood: REQUEST_DRIVER_FAILED",
    }

    monkeypatch.setenv("IFOOD_PILOT_TENANT_ID", "21")
    monkeypatch.setenv("IFOOD_PILOT_ENABLED", "false")
    monkeypatch.setenv("FOOD99_TEST_TENANT_SLUG", "tempero")
    monkeypatch.setenv("FOOD99_TEST_APP_ID", "123")
    monkeypatch.setenv("FOOD99_TEST_APP_SHOP_ID", "shop-test")
    health = client.get(f"{base}/21/integration-health").json()
    assert health["ifood"]["status"] == "configuration_required"
    assert health["ifood"]["last_failure"]["code"] == "REQUEST_DRIVER_FAILED"
    assert health["food99"]["last_event"]["code"] == "orderNew"
    assert health["food99"]["last_failure"]["order_id"] == order_id
    other_health = client.get(f"{base}/29/integration-health").json()
    assert other_health["ifood"]["last_event"] is None
    assert other_health["food99"]["last_event"] is None
    assert other_health["food99"]["last_failure"] is None

    headers = {"X-Platform-Support": "1"}
    payload = {"note": " Pedido conferido "}
    assert client.post(notes, json=payload, headers=headers).status_code == 403
    monkeypatch.setenv("FOMIZERO_PLATFORM_SUPPORT_WRITER_IDS", "22")
    assert client.post(notes, json=payload).status_code == 422
    assert client.post(notes, json=payload, headers=headers).status_code == 201
    [record] = client.get(notes).json()["notes"]
    assert record["note"] == "Pedido conferido"
    assert record["operator_name"] == "Operador"
    assert client.get(f"{base}/29/support-notes").json()["notes"] == []
    monkeypatch.setenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "")
    assert client.get(notes).status_code == 403
