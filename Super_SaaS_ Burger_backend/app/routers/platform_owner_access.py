"""Direct sign-in for existing platform owners."""

from functools import lru_cache
from hashlib import sha256
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rate_limiter import InMemoryRateLimiterService
from app.models.admin_user import AdminUser
from app.services import platform_owner_session as owner_session, platform_passkeys
from app.services.admin_audit import log_admin_action
from app.services.admin_login_attempts import check_login_lock, clear_login_attempts, register_failed_login
from app.services.passwords import hash_password, verify_password

router = APIRouter(prefix="/api/platform/owner-session", tags=["platform-owner-access"])
Action = Annotated[Literal["1"], Header(alias="X-Platform-Support")]
_login_budget = InMemoryRateLimiterService(limit=60, window_seconds=60)


class OwnerLogin(BaseModel):
    email: EmailStr
    password: SecretStr
    code: Annotated[SecretStr, Field(max_length=128)] | None = None


class OwnerPasskey(BaseModel):
    attempt: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]
    credential: dict


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(32))


@router.post("/login", response_model=None)
def login(payload: OwnerLogin, action: Action, request: Request, response: Response, db: Session = Depends(get_db)):
    owner_session.require_platform_origin(request)
    decision = _login_budget.check(tenant_id="platform-owners", endpoint="login")
    if not decision.allowed:
        raise HTTPException(429, "Muitas tentativas. Aguarde e tente novamente.",
                            headers={"Retry-After": str(decision.retry_after_seconds)})

    email = str(payload.email).lower()
    password = payload.password.get_secret_value()
    invalid = HTTPException(401, "E-mail ou senha inválidos.")
    if not 0 < len(password.encode()) <= 72:
        raise invalid
    ids = [int(value) for value in owner_session.owner_ids() if value.isascii() and value.isdecimal()]
    matches = db.scalars(select(AdminUser).where(
        AdminUser.id.in_(ids), AdminUser.active.is_(True), func.lower(AdminUser.email) == email,
    ).limit(2).with_for_update()).all()
    user = matches[0] if len(matches) == 1 and matches[0].role.lower() in {"admin", "owner"} else None
    if user is not None and check_login_lock(db, user.tenant_id, email)[0]:
        raise invalid

    if not verify_password(password, user.password_hash if user is not None else _dummy_hash()) or user is None:
        if user is not None:
            register_failed_login(db, user.tenant_id, email)
            db.commit()
        raise invalid

    enrollment = owner_session.enrollment_digest()
    if user.passkey_id is not None or enrollment:
        recover = user.passkey_id is not None and payload.code is not None
        register = user.passkey_id is None or recover
        if register:
            if payload.code is None:
                return {"enrollment_required": True}
            code = payload.code.get_secret_value()
            expected = user.passkey_recovery_digest if recover else enrollment
            if not expected or not secrets.compare_digest(sha256(code.encode()).hexdigest(), expected):
                register_failed_login(db, user.tenant_id, email)
                db.commit()
                raise invalid
        result = platform_passkeys.begin(user, request.headers.get("origin"), register=register,
                                         expected_origin=owner_session.platform_origin(), identity="owner")
        user.passkey_pending = {
            **user.passkey_pending, "credential_version": user.credential_version,
            "passkey_version": user.passkey_version, "recover": recover,
            "enrollment_digest": enrollment if register and not recover else None,
        }
        db.commit()
        response.headers["Cache-Control"] = "private, no-store"
        return result

    response.status_code = 204
    finish_login(db, response, user)


def finish_login(db: Session, response: Response, user: AdminUser):
    clear_login_attempts(db, user.tenant_id, user.email.lower())
    log_admin_action(db, tenant_id=user.tenant_id, user_id=user.id,
                     action="platform_owner_login", entity_type="admin_user", entity_id=user.id)
    db.commit()
    owner_session.set_session(response, user)


@router.post("/confirm")
def begin_confirmation(action: Action, request: Request, response: Response, db: Session = Depends(get_db)):
    decision = _login_budget.check(tenant_id="platform-owners", endpoint="confirmation")
    if not decision.allowed:
        raise HTTPException(429, "Muitas tentativas. Aguarde e tente novamente.",
                            headers={"Retry-After": str(decision.retry_after_seconds)})
    user = owner_session.authenticate(request, db, request.cookies.get(owner_session.COOKIE, ""), lock=True)
    if user.passkey_id is None:
        raise HTTPException(403, "Cadastre uma passkey para confirmar esta ação.")
    result = platform_passkeys.begin(user, request.headers.get("origin"), register=False,
                                     expected_origin=owner_session.platform_origin(), identity="owner")
    user.passkey_pending = {
        **user.passkey_pending, "credential_version": user.credential_version,
        "passkey_version": user.passkey_version, "recover": False,
        "session_binding": owner_session.session_binding(request),
    }
    db.commit()
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.post("/passkey", response_model=None)
def complete_passkey(payload: OwnerPasskey, action: Action, request: Request,
                     response: Response, db: Session = Depends(get_db)):
    owner_session.require_platform_origin(request)
    decision = _login_budget.check(tenant_id="platform-owners", endpoint="passkey")
    if not decision.allowed:
        raise HTTPException(429, "Muitas tentativas. Aguarde e tente novamente.",
                            headers={"Retry-After": str(decision.retry_after_seconds)})
    user = db.scalar(select(AdminUser).where(AdminUser.passkey_attempt == payload.attempt).with_for_update())
    pending = user.passkey_pending if user else None
    if (not pending or str(user.id) not in owner_session.owner_ids() or not user.active
            or user.role.lower() not in {"admin", "owner"}
            or pending.get("credential_version") != user.credential_version
            or pending.get("passkey_version") != user.passkey_version
            or (pending["register"] and not pending["recover"]
                and pending.get("enrollment_digest") != owner_session.enrollment_digest())):
        raise HTTPException(401, "Solicitação expirada. Entre novamente.")
    binding = pending.get("session_binding")
    if binding is not None:
        session_user = owner_session.authenticate(request, db, request.cookies.get(owner_session.COOKIE, ""))
        if session_user.id != user.id or not secrets.compare_digest(binding, owner_session.session_binding(request)):
            raise HTTPException(401, "Solicitação expirada. Confirme novamente.")
    if pending["recover"]:
        # Replace the credential only when the new registration verifies and commits.
        user.passkey_id = None
    platform_passkeys.verify(user, payload.attempt, payload.credential, request.headers.get("origin"),
                             expected_origin=owner_session.platform_origin())
    user.passkey_attempt = None
    if binding is not None:
        log_admin_action(db, tenant_id=user.tenant_id, user_id=user.id,
                         action="platform_owner_passkey_confirmed", entity_type="admin_user", entity_id=user.id)
        db.commit()
        owner_session.set_confirmation(request, response)
        response.status_code = 204
        return
    if pending["register"]:
        recovery_code = secrets.token_urlsafe(32)
        user.passkey_recovery_digest = sha256(recovery_code.encode()).hexdigest()
        user.passkey_version += 1
        log_admin_action(db, tenant_id=user.tenant_id, user_id=user.id,
                         action="platform_owner_passkey_recovered" if pending["recover"] else "platform_owner_passkey_registered",
                         entity_type="admin_user", entity_id=user.id)
        finish_login(db, response, user)
        return {"recovery_code": recovery_code}
    response.status_code = 204
    finish_login(db, response, user)


@router.post("/logout", status_code=204)
def logout(action: Action, request: Request, response: Response):
    owner_session.require_platform_origin(request)
    owner_session.clear_session(response)
