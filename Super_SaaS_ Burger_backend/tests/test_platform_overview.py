import json
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.routers import platform_operations as operations
from app.routers import platform_overview as routes


def test_overview_and_commercial_filters_require_platform_operator(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'overview.db'}")
    for model in (routes.Tenant, routes.AdminUser, routes.Plan, routes.Subscription,
                  routes.AdminAuditLog, routes.PlatformSupportCase, routes.BillingEvent):
        model.__table__.create(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        db.add_all([
            routes.Tenant(id=1, slug="live", is_active=True, created_at=now),
            routes.Tenant(id=2, slug="expired", is_active=False, created_at=now),
            routes.Tenant(id=3, slug="trial", is_active=True, created_at=now),
            routes.Plan(id=1, name="Essencial", code="essential", active=True),
            routes.Subscription(tenant_id=1, plan_id=1, status=routes.Status.ACTIVE, current_period_end=now + timedelta(days=30)),
            routes.Subscription(tenant_id=2, plan_id=1, status=routes.Status.ACTIVE, current_period_end=now - timedelta(days=1)),
            routes.Subscription(tenant_id=3, plan_id=1, status=routes.Status.TRIALING, trial_end=now + timedelta(days=2)),
        ])
        db.commit()

    def database():
        with Session(engine) as db:
            yield db

    def unauthenticated():
        raise HTTPException(401, "Admin não autenticado")

    app = FastAPI()
    app.include_router(operations.router)
    app.include_router(routes.router)
    app.dependency_overrides[routes.get_db] = database
    app.dependency_overrides[operations.authenticate_platform_operator] = unauthenticated
    monkeypatch.setenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "22")
    monkeypatch.delenv("FOOD99_TEST_TENANT_SLUG", raising=False)
    with TestClient(app, base_url="http://testserver/api/platform/operations/") as client:
        endpoints = ("overview", "commercial", "billing-events", "team", "stores")
        for path in endpoints:
            assert client.get(path).status_code == 401
        app.dependency_overrides[operations.authenticate_platform_operator] = lambda: routes.AdminUser(id=21, name="Dono de loja")
        for path in endpoints:
            assert client.get(path).status_code == 403
        app.dependency_overrides[operations.authenticate_platform_operator] = lambda: routes.AdminUser(id=22, name="Operador")
        response = client.get("overview")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        overview = response.json()
        assert overview["operator"]["name"] == "Operador"
        assert overview["stores"] == {"total": 3, "active": 2, "inactive": 1, "new_this_month": 3}
        assert overview["subscriptions"] == {"active": 1, "trial": 1, "past_due": 0, "trial_ending": 1}
        assert overview["delinquency_rate"] == 0
        assert len(overview["registrations"]) == 12
        assert overview["registrations"][-1]["count"] == 3
        assert [row["tenant_id"] for row in client.get("commercial?status=active").json()["subscriptions"]] == [1]
        assert [row["tenant_id"] for row in client.get("commercial?status=trial_ending").json()["subscriptions"]] == [3]
        assert [row["id"] for row in client.get("stores?active=false&plan=essential").json()["stores"]] == [2]
        assert client.get("billing-events").json()["events"] == []
        assert client.get("team").json()["operators"] == []
    engine.dispose()



def test_recent_activity_hides_test_and_unverified_subscription_audits(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'activities.db'}")
    for model in (routes.Tenant, routes.AdminUser, routes.Plan, routes.Subscription,
                  routes.AdminAuditLog, routes.PlatformSupportCase, routes.BillingEvent):
        model.__table__.create(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as db, db.begin():
        db.add(routes.Plan(id=1, name="Essencial", code="essential", active=True))
        for tenant_id in range(1, 7):
            db.add(routes.Tenant(id=tenant_id, slug=f"store-{tenant_id}", business_name=f"Loja {tenant_id}",
                                 created_at=now - timedelta(days=30)))
            db.add(routes.Subscription(id=tenant_id, tenant_id=tenant_id, plan_id=1))
        for event_id, tenant_id, provider, environment, verified in (
            (1, 1, "hotmart", "sandbox", True),
            (2, 2, "hotmart", "production", True),
            (3, 3, "hotmart", "production", False),
            (4, 4, "stripe", "production", True),
        ):
            db.add(routes.BillingEvent(
                id=event_id, tenant_id=tenant_id, subscription_id=tenant_id, provider=provider,
                environment=environment, provider_event_id=f"evt-{event_id}", provider_account_id="fixture",
                event_type="canceled", payload_hash="a" * 64, raw_payload="{}",
                processing_status="processed", verification_status="verified" if verified else "pending",
                processed_at=now, verified_at=now if verified else None,
            ))
        for tenant_id, origin, correlation in (
            (1, "hotmart", "1"), (2, "hotmart", "2"), (3, "hotmart", "3"),
            (4, "stripe", "evt-4"), (5, "internal", None), (6, "hotmart", "2"),
        ):
            db.add(routes.AdminAuditLog(
                tenant_id=tenant_id, actor_type="provider", action="subscription.canceled",
                entity_type="subscription", entity_id=tenant_id,
                meta_json=json.dumps({"origin": origin, "correlation_id": correlation}),
                created_at=(now - timedelta(minutes=tenant_id)).replace(tzinfo=None),
            ))
        db.add(routes.PlatformSupportCase(id=1, tenant_id=1, status="open", subject="Chamado", created_at=now))

    with Session(engine) as db:
        activity = routes.overview(routes.AdminUser(name="Operador"), db)["activities"]

    assert [(item["kind"], item["store_id"]) for item in activity[:3]] == [
        ("case", 1), ("subscription.canceled", 2), ("subscription.canceled", 4),
    ]
    assert [item["store_id"] for item in activity if item["kind"] == "subscription.canceled"] == [2, 4]
    engine.dispose()
