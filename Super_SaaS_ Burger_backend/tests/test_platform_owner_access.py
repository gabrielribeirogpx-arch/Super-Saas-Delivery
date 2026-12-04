import secrets
from hashlib import sha256
from types import SimpleNamespace

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core import config
from app.models.admin_audit_log import AdminAuditLog
from app.models.admin_login_attempt import AdminLoginAttempt
from app.models.admin_user import AdminUser
from app.models.platform_team import PlatformTeamMember
from app.models.tenant import Tenant
from app.routers import platform_owner_access, platform_team
from app.services import platform_owner_session, platform_passkeys
from app.services.admin_auth import ADMIN_SESSION_COOKIE, create_admin_session
from app.services.auth_service import AuthService
from app.services.passwords import hash_password

ORIGIN = platform_owner_session.PLATFORM_ORIGIN
HEADERS = {"Origin": ORIGIN, "X-Platform-Support": "1"}
SESSION = "/api/platform/owner-session"
MEMBERS = "/api/platform/team/members"


def test_owner_direct_login_uses_platform_permissions(tmp_path, monkeypatch):
    secret = secrets.token_urlsafe(32)
    monkeypatch.setattr(config, "ADMIN_SESSION_SECRET", secret)
    monkeypatch.setattr("app.services.admin_auth.ADMIN_SESSION_SECRET", secret)
    monkeypatch.setattr(platform_owner_access, "_login_budget",
                        platform_owner_access.InMemoryRateLimiterService())
    monkeypatch.setenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "22,39")
    monkeypatch.setenv("FOMIZERO_PLATFORM_OWNER_IDS", "39")
    monkeypatch.delenv("FOMIZERO_PLATFORM_OWNER_REQUIRE_DEDICATED_SESSION", raising=False)
    monkeypatch.delenv("FOMIZERO_PLATFORM_OWNER_ENROLLMENT_DIGEST", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path / 'platform.sqlite'}")
    for model in (Tenant, AdminUser, AdminLoginAttempt, AdminAuditLog, PlatformTeamMember):
        model.__table__.create(engine)
    password = "fixture-owner-password"
    stored_password = hash_password(password)
    with Session(engine) as db, db.begin():
        db.add(Tenant(id=1, slug="synthetic-store"))
        for user_id, prefix in ((39, "owner"), (22, "operator"), (40, "store-admin")):
            db.add(AdminUser(id=user_id, tenant_id=1, email=f"{prefix}@example.com",
                             name=prefix, role="admin", password_hash=stored_password))

    def session():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(platform_owner_access.router)
    app.include_router(platform_team.router)
    app.dependency_overrides[platform_owner_access.get_db] = session

    @app.get("/store-auth")
    def store_auth(request: Request):
        with Session(engine) as db:
            return {"id": AuthService.authenticate_admin_session(request, db).id}

    client = TestClient(app, base_url=ORIGIN)

    def login(email="owner@example.com", headers=HEADERS):
        return client.post(SESSION + "/login", headers=headers, json={"email": email, "password": password})

    assert login(headers={**HEADERS, "Origin": "https://store.example.com"}).status_code == 403
    assert login("operator@example.com").status_code == 401
    assert login("store-admin@example.com").status_code == 401
    assert client.get(MEMBERS).status_code == 401

    issued = login()
    assert issued.status_code == 204, issued.text
    cookie = issued.headers["set-cookie"]
    assert cookie.startswith(f"{platform_owner_session.COOKIE}=")
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=strict" in cookie
    assert "Domain=" not in cookie
    assert client.get(MEMBERS).status_code == 200
    assert client.get("/store-auth").status_code == 401

    with Session(engine) as db:
        assert db.scalar(select(AdminAuditLog.user_id).where(AdminAuditLog.action == "platform_owner_login")) == 39

    assert client.post(SESSION + "/logout", headers=HEADERS).status_code == 204
    assert client.get(MEMBERS).status_code == 401
    assert login().status_code == 204
    with Session(engine) as db, db.begin():
        db.get(AdminUser, 39).credential_version += 1
    assert client.get(MEMBERS).status_code == 401

    legacy = TestClient(app, base_url=ORIGIN, cookies={
        ADMIN_SESSION_COOKIE: create_admin_session({"user_id": 39, "tenant_id": 1, "credential_version": 1}),
    })
    assert legacy.get(MEMBERS).status_code == 200

    monkeypatch.setenv("FOMIZERO_PLATFORM_OWNER_REQUIRE_DEDICATED_SESSION", "1")
    assert legacy.get(MEMBERS).status_code == 401
    assert legacy.get("/store-auth").status_code == 200
    assert login().status_code == 204
    assert client.get(MEMBERS).status_code == 200


    enrollment = secrets.token_urlsafe(32)
    monkeypatch.setenv("FOMIZERO_PLATFORM_OWNER_ENROLLMENT_DIGEST", sha256(enrollment.encode()).hexdigest())
    assert client.get(MEMBERS).status_code == 401
    assert login().json() == {"enrollment_required": True}

    def login_with_code(code):
        return client.post(SESSION + "/login", headers=HEADERS, json={
            "email": "owner@example.com", "password": password, "code": code,
        })

    def complete(step):
        return client.post(SESSION + "/passkey", headers=HEADERS,
                           json={"attempt": step["attempt"], "credential": {}})

    assert login_with_code("incorrect").status_code == 401
    credential_ids = iter([b"first-passkey", b"replacement-passkey"])
    monkeypatch.setattr(platform_passkeys, "verify_registration_response", lambda **_: SimpleNamespace(
        credential_id=next(credential_ids), credential_public_key=b"test-public-key", sign_count=0,
    ))
    step = login_with_code(enrollment).json()
    assert step["ceremony"] == "register"
    assert client.get(MEMBERS).status_code == 401
    issued = complete(step)
    assert issued.status_code == 200
    recovery = issued.json()["recovery_code"]
    assert issued.headers["cache-control"] == "private, no-store"
    assert complete(step).status_code == 401
    assert client.get(MEMBERS).status_code == 200

    monkeypatch.delenv("FOMIZERO_PLATFORM_OWNER_ENROLLMENT_DIGEST")
    monkeypatch.delenv("FOMIZERO_PLATFORM_OWNER_REQUIRE_DEDICATED_SESSION")
    assert legacy.get(MEMBERS).status_code == 401
    assert login_with_code(enrollment).status_code == 401
    assert client.post(SESSION + "/logout", headers=HEADERS).status_code == 204
    step = login().json()
    assert step["ceremony"] == "authenticate"
    assert client.get(MEMBERS).status_code == 401
    monkeypatch.setattr(platform_passkeys, "verify_authentication_response", lambda **_: SimpleNamespace(
        credential_id=b"first-passkey", new_sign_count=1,
    ))
    assert complete(step).status_code == 204
    def revoke_missing():
        return client.post(MEMBERS + "/123/revoke", headers=HEADERS)

    # A login passkey does not grant a sensitive-action confirmation.
    assert revoke_missing().json()["detail"]["code"] == "platform_passkey_confirmation_required"
    request = client.post(SESSION + "/confirm", headers=HEADERS)
    assert request.status_code == 200, request.text
    step = request.json()
    no_session = TestClient(app, base_url=ORIGIN)
    assert no_session.post(SESSION + "/passkey", headers=HEADERS,
                           json={"attempt": step["attempt"], "credential": {}}).status_code == 401
    assert complete(step).status_code == 204
    assert complete(step).status_code == 401
    assert revoke_missing().status_code == 404

    with monkeypatch.context() as expired:
        expired.setattr(platform_owner_session, "CONFIRMATION_MAX_AGE_SECONDS", -1)
        assert revoke_missing().status_code == 403

    assert complete(login().json()).status_code == 204
    assert revoke_missing().status_code == 403
    old_session = TestClient(app, base_url=ORIGIN, cookies=dict(client.cookies))

    replacement = complete(login_with_code(recovery).json())
    assert replacement.status_code == 200
    assert replacement.json()["recovery_code"] != recovery
    assert login_with_code(recovery).status_code == 401
    assert old_session.get(MEMBERS).status_code == 401
    assert client.get(MEMBERS).status_code == 200
    assert legacy.get("/store-auth").status_code == 200


def test_owner_origin_is_explicit_for_staging(monkeypatch):
    import pytest
    from fastapi import HTTPException

    def request(origin):
        return Request({"type": "http", "headers": [(b"origin", origin.encode())]})

    staging_origin = platform_owner_session.STAGING_PLATFORM_ORIGIN
    monkeypatch.delenv("FOMIZERO_PLATFORM_OWNER_ORIGIN", raising=False)
    with pytest.raises(HTTPException):
        platform_owner_session.require_platform_origin(request(staging_origin))
    monkeypatch.setenv("FOMIZERO_PLATFORM_OWNER_ORIGIN", staging_origin)
    platform_owner_session.require_platform_origin(request(staging_origin))
    for origin in (ORIGIN, "https://loja.staging.fomizero.com.br"):
        with pytest.raises(HTTPException):
            platform_owner_session.require_platform_origin(request(origin))
