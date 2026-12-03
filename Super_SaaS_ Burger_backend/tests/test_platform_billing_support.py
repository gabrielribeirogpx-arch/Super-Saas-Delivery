import json
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.routers import platform_operations as operations
from test_hotmart_billing import sessions


def test_billing_support_reports_expired_access_and_limits_evidence_to_store(sessions, monkeypatch):
    time = datetime.now(timezone.utc)
    with sessions() as db, db.begin():
        tenant = operations.Tenant(name="Loja de suporte", slug="billing-support")
        db.add(tenant)
        db.flush()
        store_id = tenant.id
        plan_id = db.scalar(select(operations.Plan.id).where(operations.Plan.code == "essential"))
        subscription = operations.Subscription(
            tenant_id=store_id, plan_id=plan_id, provider="hotmart",
            status=operations.SubscriptionStatus.ACTIVE,
            current_period_end=time - timedelta(days=1),
        )
        db.add(subscription)
        db.flush()
        for index in range(26):
            db.add(operations.BillingEvent(
                provider="hotmart", environment="sandbox", provider_account_id="synthetic",
                provider_event_id=str(index), event_type="PURCHASE_APPROVED", payload_hash="a" * 64,
                raw_payload="internal-only-payload", tenant_id=store_id, subscription_id=subscription.id,
            ))
        db.flush()
        db.add_all([
            operations.BillingEvent(
                provider="hotmart", environment="sandbox", provider_account_id="synthetic",
                provider_event_id="unlinked", event_type="UNLINKED", payload_hash="a" * 64, raw_payload="{}",
            ),
            operations.AdminAuditLog(
                tenant_id=store_id, action="subscription.activated", entity_type="subscription",
                actor_type="provider", meta_json=json.dumps({
                    "before": {"status": "inactive"}, "after": {"status": "active"},
                    "origin": "hotmart", "correlation_id": "1", "private": "internal-only-meta",
                }),
            ),
        ])

    def session():
        with sessions() as db:
            yield db

    app = FastAPI()
    app.include_router(operations.router)
    app.dependency_overrides[operations.get_db] = session
    app.dependency_overrides[operations.authenticate_platform_operator] = lambda: operations.AdminUser(id=22)
    client = TestClient(app)
    path = f"/api/platform/operations/stores/{store_id}/billing-support"
    monkeypatch.delenv("FOMIZERO_PLATFORM_OPERATOR_IDS", raising=False)
    assert client.get(path).status_code == 403
    monkeypatch.setenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "22")
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    data = response.json()
    assert data["subscription"]["status"] == "active"
    assert data["access_reason"] == "subscription_expired"
    assert len(data["events"]) == 25
    assert all(event["event_type"] == "PURCHASE_APPROVED" for event in data["events"])
    assert data["history"][0]["before_status"] == "inactive"
    assert data["history"][0]["after_status"] == "active"
    assert data["history"][0]["billing_event_id"] == 1
    assert "internal-only" not in response.text
    remaining = client.get(path, params={"events_before": data["next_events_before"]}).json()
    assert len(remaining["events"]) == 1
    assert client.get("/api/platform/operations/stores/999/billing-support").status_code == 404
