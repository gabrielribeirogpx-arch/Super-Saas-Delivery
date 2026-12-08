"""Write-only enrollment via the real administrative API."""
from concurrent.futures import ThreadPoolExecutor

from alembic.migration import MigrationContext
from alembic.operations import Operations
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.database import Base, get_db
from app.main import app
from app.models.admin_user import AdminUser
from app.models.tenant import Tenant
from app.routers.admin_delmatch_enrollment import codes
from app.services import admin_auth

PATH = "/api/admin/delmatch/enrollment"
ORIGIN = "https://fixture.example.test"
CODE = "synthetic-write-only-code"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    from pathlib import Path
    import runpy

    revision = runpy.run_path(str(Path(__file__).parents[1] / "alembic/versions/20261208_01_delmatch_enroll.py"))
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'enrollment.db'}", hide_parameters=True)
    Base.metadata.create_all(engine, tables=[Tenant.__table__, AdminUser.__table__])
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        revision["upgrade"]()
    with Session(engine) as db:
        db.add_all([Tenant(id=1, slug="one"), Tenant(id=2, slug="two")])
        db.flush()
        for user, tenant, role in ((1, 1, "owner"), (2, 2, "owner"), (3, 1, "admin")):
            db.add(AdminUser(id=user, tenant_id=tenant, name="Fixture", role=role, active=True,
                             email=f"fixture-{user}@example.test", password_hash="unused"))
        db.commit()
    monkeypatch.setattr(admin_auth, "ADMIN_SESSION_SECRET", "fixture-session")
    monkeypatch.setenv("DEL_MATCH_CODE_ENROLLMENT_ENABLED", "1")
    monkeypatch.setenv("DEL_MATCH_CODE_ENROLLMENT_TENANTS", "1,2")
    monkeypatch.setenv("DEL_MATCH_CODE_ENROLLMENT_ORIGINS", ORIGIN)
    monkeypatch.setenv("DEL_MATCH_CODE_ENROLLMENT_KEY", Fernet.generate_key().decode())

    def database():
        with Session(engine) as db:
            yield db

    monkeypatch.setattr("app.middleware.tenant_context.SessionLocal", lambda: Session(engine))
    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    try:
        yield TestClient(app), engine, revision
    finally:
        engine.dispose()


def headers(user=1, tenant=1, revision=None):
    token = admin_auth.create_admin_session({"user_id": user, "tenant_id": tenant})
    result = {"Cookie": "admin_session=" + token, "Origin": ORIGIN}
    if revision:
        result["If-Match"] = f'"{revision}"'
    return result


def test_save_replace_remove_and_isolation(lab, caplog):
    client, engine, revision = lab
    before = client.get(PATH, headers=headers()).json()
    assert before["saved"] is False
    saved = client.put(PATH, json={"code": CODE}, headers=headers(revision=before["revision"]))
    assert saved.status_code == 200
    assert saved.headers["Cache-Control"] == "no-store"
    assert saved.json()["saved"] is True
    assert CODE not in saved.text
    assert client.get(PATH, headers=headers()).json() == saved.json()
    assert client.get(PATH, headers=headers(2, 2)).json()["saved"] is False
    assert client.get(PATH + "?tenant_id=2", headers=headers()).status_code == 403
    with engine.connect() as conn:
        encrypted = conn.scalar(sa.select(codes.c.encrypted_code))
    assert encrypted and CODE not in encrypted
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        with pytest.raises(RuntimeError, match="Remove enrolled codes"):
            revision["downgrade"]()
    changed = client.put(PATH, json={"code": CODE + "-new"},
                         headers=headers(revision=saved.json()["revision"])).json()
    assert changed["saved"] and changed["revision"] != saved.json()["revision"]
    assert client.delete(PATH, headers=headers(revision=saved.json()["revision"])).status_code == 409
    removed = client.delete(PATH, headers=headers(revision=changed["revision"]))
    assert removed.json()["saved"] is False
    assert CODE not in removed.text and CODE not in caplog.text
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        assert conn.scalar(sa.select(codes.c.encrypted_code)) is None
        revision["downgrade"]()
        assert not sa.inspect(conn).has_table(codes.name)


def test_closed_and_fail_closed(lab, monkeypatch):
    client, engine, _ = lab
    before = client.get(PATH, headers=headers()).json()
    write = headers(revision=before["revision"])
    assert client.put(PATH, json={"code": CODE}).status_code == 401
    assert client.put(PATH, json={"code": CODE}, headers=headers(3, 1, before["revision"])).status_code == 403
    assert client.put(PATH, json={"code": CODE}, headers={**write, "Origin": "https://other.test"}).status_code == 403
    assert client.put(PATH, json={"code": CODE}, headers=headers()).status_code == 428
    bad = client.put(PATH, json={"code": {"raw": CODE}}, headers=write)
    assert bad.status_code == 422 and CODE not in bad.text
    for key in (None, "bad"):
        if key is None:
            monkeypatch.delenv("DEL_MATCH_CODE_ENROLLMENT_KEY")
        else:
            monkeypatch.setenv("DEL_MATCH_CODE_ENROLLMENT_KEY", key)
        assert client.put(PATH, json={"code": CODE}, headers=write).status_code == 503
    monkeypatch.setenv("DEL_MATCH_CODE_ENROLLMENT_TENANTS", "2")
    assert client.get(PATH, headers=headers()).status_code == 404
    assert client.put(PATH, json={"code": CODE}, headers=write).status_code == 404
    monkeypatch.delenv("DEL_MATCH_CODE_ENROLLMENT_ENABLED")
    assert client.put(PATH, json={"code": CODE}, headers=write).status_code == 404
    with engine.connect() as conn:
        assert conn.execute(sa.select(codes.c.tenant_id)).all() == []


def test_concurrent_first_write_and_replacement(lab):
    client, _, _ = lab
    for _ in range(2):
        current = client.get(PATH, headers=headers()).json()
        def save(index):
            return client.put(PATH, json={"code": f"{CODE}-{index}"},
                              headers=headers(revision=current["revision"])).status_code
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(save, (1, 2))) == [200, 409]


def test_global_uses_official_origin_for_new_active_tenants(lab, monkeypatch):
    client, engine, _ = lab
    monkeypatch.setenv("DEL_MATCH_CODE_ENROLLMENT_MODE", "global")
    monkeypatch.setenv("DEL_MATCH_CODE_ENROLLMENT_TENANTS", "1")
    monkeypatch.setenv("PLATFORM_BASE_DOMAINS", "fomizero.com.br")
    with engine.begin() as conn:
        conn.execute(Tenant.__table__.update().where(Tenant.id == 2).values(
            custom_domain="custom.example.test",
        ))
    one = {**headers(), "Origin": "https://one.fomizero.com.br"}
    two = {**headers(2, 2), "Origin": "https://two.fomizero.com.br"}
    for base in (one, two):
        initial = client.get(PATH, headers=base).json()
        assert initial["saved"] is False
        write = {**base, "If-Match": f'"{initial["revision"]}"'}
        for origin in ("https://custom.example.test", "http://two.fomizero.com.br",
                       "https://two.fomizero.com.br.evil.test", "null"):
            denied = client.put(PATH, json={"code": CODE}, headers={**write, "Origin": origin})
            assert denied.status_code == 403 and CODE not in denied.text
        other = two if base is one else one
        assert client.put(PATH, json={"code": CODE}, headers={
            **write, "Origin": other["Origin"], "Host": "two.fomizero.com.br",
            "X-Forwarded-Host": "two.fomizero.com.br",
        }).status_code == 403
        assert client.put(PATH, json={"code": CODE}, headers={
            key: value for key, value in write.items() if key != "Origin"
        }).status_code == 403
        saved = client.put(PATH, json={"code": CODE}, headers=write)
        assert saved.status_code == 200 and saved.json()["saved"]
        assert CODE not in saved.text
    assert client.get(PATH, headers=headers(3, 1)).status_code == 403
    assert client.get(PATH + "?tenant_id=2", headers=one).status_code == 403
    assert client.get("/api/admin/delmatch/availability", headers=two).json() == {
        "preview_enabled": False, "dispatch_enabled": False,
    }
    with engine.begin() as conn:
        conn.execute(Tenant.__table__.update().where(Tenant.id == 2).values(is_active=False))
    assert client.get(PATH, headers=two).status_code == 404
    monkeypatch.delenv("DEL_MATCH_CODE_ENROLLMENT_ENABLED")
    assert client.get(PATH, headers=one).status_code == 404
