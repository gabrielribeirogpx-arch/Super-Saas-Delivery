"""Observe the recovery contract in two processes with fixture-only traffic."""

from contextlib import contextmanager
import multiprocessing
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core import config
from app.core.rate_limiter import InMemoryRateLimiterService
from app.models.admin_audit_log import AdminAuditLog
from app.models.admin_user import AdminUser
from app.models.tenant import Tenant
from app.routers import password_recovery as routes


def _instance(channel, database_url, budget):
    sends = 0

    def capture_mail(_address, _message):
        nonlocal sends
        sends += 1
        return "accepted"

    engine = create_engine(database_url)
    app = FastAPI()
    app.include_router(routes.router)
    app.include_router(routes.driver_router)

    def database():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[routes.get_db] = database
    try:
        with (
            patch.object(config, "ADMIN_SESSION_SECRET", "synthetic-recovery-session"),
            patch.object(routes, "_limiter", InMemoryRateLimiterService(limit=budget, window_seconds=60)),
            patch.object(routes.recovery, "ready", return_value=None),
            patch.object(routes.recovery, "base_domain", return_value="example.test"),
            patch.object(routes.recovery, "send_email", side_effect=capture_mail),
            TestClient(app) as client,
        ):
            while (command := channel.recv()) is not None:
                path, payload = command
                response = client.post(path, json=payload)
                channel.send((response.status_code, response.json(), response.headers.get("Retry-After"), sends))
    finally:
        engine.dispose()
        channel.close()


@contextmanager
def _lab_instance(database_url, budget):
    context = multiprocessing.get_context("spawn")
    controller, worker = context.Pipe()
    process = context.Process(target=_instance, args=(worker, database_url, budget))
    process.start()
    worker.close()

    def post(path, payload):
        controller.send((path, payload))
        assert controller.poll(15), "Recovery fixture did not respond"
        return controller.recv()

    try:
        yield post
    finally:
        if process.is_alive():
            controller.send(None)
        process.join(timeout=5)
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)
        controller.close()


def test_recovery_limits_and_delivery_cooldown_in_two_instances(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'recovery.sqlite'}"
    engine = create_engine(database_url)
    try:
        for model in (Tenant, AdminUser, AdminAuditLog):
            model.__table__.create(engine)
        with Session(engine) as db, db.begin():
            db.add(Tenant(id=1, slug="synthetic-shop", business_name="Loja de teste", is_active=True))
            db.add(AdminUser(
                id=1, tenant_id=1, email="account@example.com", name="Conta de teste",
                password_hash="fixture-hash", role="owner", active=True,
            ))
    finally:
        engine.dispose()

    admin = "/api/admin/auth/forgot-password"
    driver = "/api/driver/auth/forgot-password"
    unknown = {"tenant_slug": "synthetic-shop", "email": "unknown@example.com"}
    known = {**unknown, "email": "account@example.com"}
    expected = {"message": routes.recovery.MESSAGE}
    with _lab_instance(database_url, budget=2) as first, _lab_instance(database_url, budget=2) as second:
        assert first(admin, known) == (202, expected, None, 1)
        assert first(driver, unknown) == (202, expected, None, 1)
        reset = {"tenant_slug": known["tenant_slug"], "token": "synthetic-reset-token", "password": "fixture-password"}
        for audience in ("admin", "driver"):
            status, body, retry_after, sends = first(f"/api/{audience}/auth/reset-password", reset)
            assert status == 429
            assert body == {"detail": "Muitas tentativas. Aguarde um minuto."}
            assert int(retry_after) > 0
            assert sends == 1

        assert second(driver, unknown) == (202, expected, None, 0)
        assert second(admin, known) == (202, expected, None, 0)
