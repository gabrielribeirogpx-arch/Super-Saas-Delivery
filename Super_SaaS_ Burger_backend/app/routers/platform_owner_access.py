"""Direct sign-in for existing platform owners."""

from functools import lru_cache
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rate_limiter import InMemoryRateLimiterService
from app.models.admin_user import AdminUser
from app.services import platform_owner_session as owner_session
from app.services.admin_audit import log_admin_action
from app.services.admin_login_attempts import check_login_lock, clear_login_attempts, register_failed_login
from app.services.passwords import hash_password, verify_password

router = APIRouter(prefix="/api/platform/owner-session", tags=["platform-owner-access"])
Action = Annotated[Literal["1"], Header(alias="X-Platform-Support")]
_login_budget = InMemoryRateLimiterService(limit=60, window_seconds=60)


class OwnerLogin(BaseModel):
    email: EmailStr
    password: SecretStr


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(32))


@router.post("/login", status_code=204)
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

    owner_session.set_session(response, user)
    clear_login_attempts(db, user.tenant_id, email)
    log_admin_action(db, tenant_id=user.tenant_id, user_id=user.id,
                     action="platform_owner_login", entity_type="admin_user", entity_id=user.id)
    db.commit()


@router.post("/logout", status_code=204)
def logout(action: Action, request: Request, response: Response):
    owner_session.require_platform_origin(request)
    owner_session.clear_session(response)
