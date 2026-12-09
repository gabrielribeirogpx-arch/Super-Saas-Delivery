from datetime import datetime, timedelta, timezone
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
URL = "https://merchant.99app.com/pt-BR/manager/app-authorize?app_id=9007199254740993&proof=synthetic-only"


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
    for key in ("APP_SHOP", "SHOP"):
        monkeypatch.delenv(f"FOOD99_CONNECTION_PILOT_{key}", raising=False)
    for key, value in {
        "FOOD99_CONNECTION_PILOT_ENABLED": "1",
        "FOOD99_CONNECTION_PILOT_TENANT": "1",
        "FOOD99_PRODUCTION_APP_ID": "9007199254740993",
        "FOOD99_CONNECTION_PILOT_AUTHORIZATION_URL": URL,
        "FOOD99_CONNECTION_PILOT_AUTHORIZATION_APP_ID": "9007199254740993",
        "FOOD99_CONNECTION_PILOT_AUTHORIZATION_EXPIRES_AT": (
            datetime.now(timezone.utc) + timedelta(days=1)
        ).isoformat(),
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


def test_closed_by_default_and_isolated(lab, monkeypatch, caplog):
    client, _ = lab
    assert client.get(PATH).status_code == 401
    assert client.get(PATH, headers=cookie(3)).status_code == 403
    assert client.get(PATH, headers=cookie(2, 2)).json() == {"status": "unavailable"}
    assert client.get(PATH + "?tenant_id=2", headers=cookie()).status_code == 403
    result = client.get(PATH, headers=cookie())
    assert result.headers["Cache-Control"] == "no-store"
    assert "synthetic-only" not in caplog.text
    assert result.json() == {"status": "pending", "authorization_url": URL}
    assert client.post("/api/webhooks/99food/production", json={}).status_code == 404
    monkeypatch.delenv("FOOD99_CONNECTION_PILOT_ENABLED")
    assert client.get(PATH, headers=cookie()).json() == {"status": "unavailable"}


@pytest.mark.parametrize("url", ["", "http://fixture.99food.com/a", "https://99food.com.example.test/a",
                                 "https://fixture.99food.com@other.test/a",
                                 "https://merchant.99app.com:444/pt-BR/manager/app-authorize",
                                 "https://merchant.99app.com/other",
                                 URL.replace("app_id=9007199254740993", "app_id=9007199254740994"),
                                 URL + "&app_id=9007199254740993"])
def test_invalid_link_is_never_returned(lab, monkeypatch, url):
    client, _ = lab
    monkeypatch.setenv("FOOD99_CONNECTION_PILOT_AUTHORIZATION_URL", url)
    assert client.get(PATH, headers=cookie()).json() == {"status": "pending", "authorization_url": None}


def test_exact_verified_binding_and_suspension(lab, monkeypatch):
    client, engine = lab
    now = datetime.now(timezone.utc)
    monkeypatch.setenv("FOOD99_CONNECTION_PILOT_APP_SHOP", "fixture-one")
    monkeypatch.setenv("FOOD99_CONNECTION_PILOT_SHOP", "9007199254740995")
    assert client.get(PATH, headers=cookie()).json() == {"status": "verifying"}
    with Session(engine) as db, db.begin():
        db.add(Food99ProductionBinding(app_id="9007199254740993", app_shop_id="fixture-one", shop_id="9007199254740995",
                                       tenant_id=2, verified_at=now))
    assert client.get(PATH, headers=cookie()).json() == {"status": "unavailable"}
    with Session(engine) as db, db.begin():
        binding = db.get(Food99ProductionBinding, ("9007199254740993", "fixture-one"))
        binding.tenant_id = 1
        binding.shop_id = "702"
    assert client.get(PATH, headers=cookie()).json() == {"status": "unavailable"}
    with Session(engine) as db, db.begin():
        binding = db.get(Food99ProductionBinding, ("9007199254740993", "fixture-one"))
        binding.shop_id = "9007199254740995"
        binding.verified_at = None
    assert client.get(PATH, headers=cookie()).json() == {"status": "verifying"}
    with Session(engine) as db, db.begin():
        db.get(Food99ProductionBinding, ("9007199254740993", "fixture-one")).verified_at = now
    assert client.get(PATH, headers=cookie()).json() == {"status": "verified"}
    assert client.get(PATH, headers=cookie(2, 2)).json() == {"status": "unavailable"}
    with Session(engine) as db, db.begin():
        db.get(Food99ProductionBinding, ("9007199254740993", "fixture-one")).suspended_at = now
    assert client.get(PATH, headers=cookie()).json() == {"status": "suspended"}



@pytest.mark.parametrize("key,value", [
    ("SHOP", "9007199254740995"), ("APP_SHOP", "fixture-one"),
    ("SHOP", ""), ("APP_SHOP", ""),
])
def test_authorization_requires_both_unit_identifiers_absent(lab, monkeypatch, key, value):
    client, _ = lab
    assert client.get(PATH, headers=cookie()).json() == {"status": "pending", "authorization_url": URL}
    monkeypatch.setenv(f"FOOD99_CONNECTION_PILOT_{key}", value)
    assert client.get(PATH, headers=cookie()).json() == {"status": "unavailable"}


@pytest.mark.parametrize("key,value", [
    ("AUTHORIZATION_APP_ID", "9007199254740994"),
    ("AUTHORIZATION_EXPIRES_AT", "2020-01-01T00:00:00+00:00"),
    ("AUTHORIZATION_EXPIRES_AT", "2099-01-01T00:00:00+00:00"),
    ("AUTHORIZATION_EXPIRES_AT", "2099-01-01T00:00:00"),
])
def test_link_requires_app_provenance_and_valid_window(lab, monkeypatch, key, value):
    client, _ = lab
    monkeypatch.setenv(f"FOOD99_CONNECTION_PILOT_{key}", value)
    assert client.get(PATH, headers=cookie()).json() == {"status": "pending", "authorization_url": None}


def test_partial_configuration_cannot_hide_existing_binding(lab, monkeypatch):
    client, engine = lab
    monkeypatch.setenv("FOOD99_CONNECTION_PILOT_APP_SHOP", "fixture-one")
    with Session(engine) as db, db.begin():
        db.add(Food99ProductionBinding(
            app_id="9007199254740993", app_shop_id="fixture-one", shop_id="9007199254740995",
            tenant_id=1, suspended_at=datetime.now(timezone.utc),
        ))
    assert client.get(PATH, headers=cookie()).json() == {"status": "unavailable"}
    monkeypatch.setenv("FOOD99_CONNECTION_PILOT_SHOP", " 9007199254740995")
    assert client.get(PATH, headers=cookie()).json() == {"status": "unavailable"}


def test_opaque_link_uses_operations_provenance(lab, monkeypatch):
    client, _ = lab
    url = URL.split("?", 1)[0] + "?proof=synthetic-only"
    monkeypatch.setenv("FOOD99_CONNECTION_PILOT_AUTHORIZATION_URL", url)
    assert client.get(PATH, headers=cookie()).json() == {"status": "pending", "authorization_url": url}
    monkeypatch.delenv("FOOD99_CONNECTION_PILOT_AUTHORIZATION_APP_ID")
    assert client.get(PATH, headers=cookie()).json() == {"status": "pending", "authorization_url": None}
