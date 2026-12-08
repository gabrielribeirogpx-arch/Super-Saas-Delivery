from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config

from fastapi.testclient import TestClient
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.database import Base, get_db
from app.main import app
from app.models.admin_user import AdminUser
from app.models.food99_production import Food99ProductionBinding
from app.models.tenant import Tenant
from app.services import admin_auth

PATH = "/api/admin/99food/connection"
URL = "https://fixture.99food.com/authorize"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'fixture.db'}")
    root = Path(__file__).resolve().parents[1]
    # A config file would reconfigure process-wide logging in alembic/env.py.
    config = Config()
    config.set_main_option("script_location", str(root / "alembic"))
    config.set_main_option("sqlalchemy.url", engine.url.render_as_string(hide_password=False))
    # The API fixture starts from the current schema snapshot. Migration
    # roundtrips are tested separately against PostgreSQL.
    Base.metadata.create_all(engine)
    command.stamp(config, "head")
    with Session(engine) as db, db.begin():
        db.add_all([Tenant(id=1, slug="one"), Tenant(id=2, slug="two")])
        db.flush()
        for user, tenant, role in ((1, 1, "owner"), (2, 2, "owner"), (3, 1, "admin")):
            db.add(AdminUser(id=user, tenant_id=tenant, name="Fixture", role=role, active=True,
                             email=f"fixture-{user}@example.test", password_hash="unused"))
    monkeypatch.setattr(admin_auth, "ADMIN_SESSION_SECRET", "fixture-session")
    for key, value in {
        "FOOD99_CONNECTION_PILOT_ENABLED": "1",
        "FOOD99_CONNECTION_PILOT_TENANT": "1",
        "FOOD99_CONNECTION_PILOT_APP_SHOP": "fixture-one",
        "FOOD99_CONNECTION_PILOT_SHOP": "701",
        "FOOD99_PRODUCTION_APP_ID": "901",
        "FOOD99_CONNECTION_PILOT_AUTHORIZATION_URL": URL,
        "FOOD99_PRODUCTION_INGRESS_ENABLED": "0",
    }.items():
        monkeypatch.setenv(key, value)

    def database():
        with Session(engine) as db:
            yield db

    monkeypatch.setattr("app.main.engine", engine)
    monkeypatch.setattr("app.main.SessionLocal", lambda: Session(engine))
    monkeypatch.setattr("app.middleware.tenant_context.SessionLocal", lambda: Session(engine))
    monkeypatch.setenv("ORDER_OUTBOX_EMBEDDED", "false")
    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    try:
        with TestClient(app) as client:
            yield client, engine
    finally:
        engine.dispose()


def cookie(user=1, tenant=1):
    token = admin_auth.create_admin_session({"user_id": user, "tenant_id": tenant})
    return {"Cookie": "admin_session=" + token}


def test_closed_by_default_and_isolated(lab, monkeypatch):
    client, _ = lab
    assert client.get(PATH).status_code == 401
    assert client.get(PATH, headers=cookie(3)).status_code == 403
    assert client.get(PATH, headers=cookie(2, 2)).json() == {"status": "unavailable"}
    assert client.get(PATH + "?tenant_id=2", headers=cookie()).status_code == 403
    result = client.get(PATH, headers=cookie())
    assert result.headers["Cache-Control"] == "no-store"
    assert result.json() == {"status": "pending", "authorization_url": URL}
    assert client.post("/api/webhooks/99food/production", json={}).status_code == 404
    monkeypatch.delenv("FOOD99_CONNECTION_PILOT_ENABLED")
    assert client.get(PATH, headers=cookie()).json() == {"status": "unavailable"}


@pytest.mark.parametrize("url", ["", "http://fixture.99food.com/a", "https://99food.com.example.test/a",
                                 "https://fixture.99food.com@other.test/a",
                                 "https://fixture.99food.com:444/a"])
def test_invalid_link_is_never_returned(lab, monkeypatch, url):
    client, _ = lab
    monkeypatch.setenv("FOOD99_CONNECTION_PILOT_AUTHORIZATION_URL", url)
    assert client.get(PATH, headers=cookie()).json() == {"status": "pending", "authorization_url": None}


def test_exact_verified_binding_and_suspension(lab):
    client, engine = lab
    now = datetime.now(timezone.utc)
    with Session(engine) as db, db.begin():
        db.add(Food99ProductionBinding(app_id="901", app_shop_id="fixture-one", shop_id="701",
                                       tenant_id=2, verified_at=now))
    assert client.get(PATH, headers=cookie()).json() == {"status": "unavailable"}
    with Session(engine) as db, db.begin():
        binding = db.get(Food99ProductionBinding, ("901", "fixture-one"))
        binding.tenant_id = 1
        binding.shop_id = "702"
    assert client.get(PATH, headers=cookie()).json() == {"status": "unavailable"}
    with Session(engine) as db, db.begin():
        binding = db.get(Food99ProductionBinding, ("901", "fixture-one"))
        binding.shop_id = "701"
        binding.verified_at = None
    assert client.get(PATH, headers=cookie()).json()["status"] == "pending"
    with Session(engine) as db, db.begin():
        db.get(Food99ProductionBinding, ("901", "fixture-one")).verified_at = now
    assert client.get(PATH, headers=cookie()).json() == {"status": "verified"}
    assert client.get(PATH, headers=cookie(2, 2)).json() == {"status": "unavailable"}
    with Session(engine) as db, db.begin():
        db.get(Food99ProductionBinding, ("901", "fixture-one")).suspended_at = now
    assert client.get(PATH, headers=cookie()).json() == {"status": "suspended"}
