"""Sessions scoped to the Central de Operações owner workspace."""

import os

from fastapi import HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.core import config
from app.models.admin_user import AdminUser

PLATFORM_ORIGIN = "https://operacoes.fomizero.com.br"
STAGING_PLATFORM_ORIGIN = "https://operacoes.staging.fomizero.com.br"
COOKIE = "__Host-fomizero_platform_owner"
MAX_AGE_SECONDS = 3600
COOKIE_OPTIONS = {"path": "/", "secure": True, "httponly": True, "samesite": "strict"}


def owner_ids() -> set[str]:
    owners = {value.strip() for value in os.getenv("FOMIZERO_PLATFORM_OWNER_IDS", "").split(",")}
    operators = {value.strip() for value in os.getenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "").split(",")}
    return (owners & operators) - {""}


def dedicated_session_required(user_id: int) -> bool:
    return (
        os.getenv("FOMIZERO_PLATFORM_OWNER_REQUIRE_DEDICATED_SESSION") == "1"
        and str(user_id) in owner_ids()
    )


def require_platform_origin(request: Request) -> None:
    allowed_origin = (
        STAGING_PLATFORM_ORIGIN
        if os.getenv("FOMIZERO_PLATFORM_OWNER_ORIGIN") == STAGING_PLATFORM_ORIGIN
        else PLATFORM_ORIGIN
    )
    if request.headers.get("origin") != allowed_origin:
        raise HTTPException(403, "Use o endereço oficial da Central de Operações.")


def _serializer():
    if not config.ADMIN_SESSION_SECRET:
        raise HTTPException(503, "Acesso temporariamente indisponível.")
    return URLSafeTimedSerializer(config.ADMIN_SESSION_SECRET, salt="platform-owner-session-v1")


def set_session(response: Response, user: AdminUser) -> None:
    token = _serializer().dumps({"user_id": user.id, "credential_version": user.credential_version or 0})
    response.set_cookie(COOKIE, token, max_age=MAX_AGE_SECONDS, **COOKIE_OPTIONS)
    response.headers["Cache-Control"] = "private, no-store"


def clear_session(response: Response) -> None:
    response.delete_cookie(COOKIE, **COOKIE_OPTIONS)
    response.headers["Cache-Control"] = "private, no-store"


def authenticate(request: Request, db: Session, token: str) -> AdminUser:
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        require_platform_origin(request)
    expired = HTTPException(401, "Sessão da Central encerrada. Entre novamente.")
    try:
        payload = _serializer().loads(token, max_age=MAX_AGE_SECONDS)
    except BadSignature:
        raise expired from None
    user_id = payload["user_id"]
    if str(user_id) not in owner_ids():
        raise expired
    user = db.get(AdminUser, user_id)
    if (user is None or not user.active or user.role.lower() not in {"admin", "owner"}
            or payload["credential_version"] != (user.credential_version or 0)):
        raise expired
    return user
