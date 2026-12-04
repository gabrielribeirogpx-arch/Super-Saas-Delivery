"""Sessions scoped to the Central de Operações owner workspace."""

from hashlib import sha256
import os
import secrets

from fastapi import HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.core import config
from app.models.admin_user import AdminUser

PLATFORM_ORIGIN = "https://operacoes.fomizero.com.br"
STAGING_PLATFORM_ORIGIN = "https://operacoes.staging.fomizero.com.br"
COOKIE = "__Host-fomizero_platform_owner"
MAX_AGE_SECONDS = 3600
CONFIRMATION_COOKIE = "__Host-fomizero_platform_confirmation"
CONFIRMATION_MAX_AGE_SECONDS = 300
COOKIE_OPTIONS = {"path": "/", "secure": True, "httponly": True, "samesite": "strict"}


def owner_ids() -> set[str]:
    owners = {value.strip() for value in os.getenv("FOMIZERO_PLATFORM_OWNER_IDS", "").split(",")}
    operators = {value.strip() for value in os.getenv("FOMIZERO_PLATFORM_OPERATOR_IDS", "").split(",")}
    return (owners & operators) - {""}


def enrollment_digest() -> str:
    return os.getenv("FOMIZERO_PLATFORM_OWNER_ENROLLMENT_DIGEST", "").strip()


def dedicated_session_required(user: AdminUser) -> bool:
    return (
        str(user.id) in owner_ids()
        and (user.passkey_id is not None or bool(enrollment_digest())
             or os.getenv("FOMIZERO_PLATFORM_OWNER_REQUIRE_DEDICATED_SESSION") == "1")
    )


def platform_origin() -> str:
    return (
        STAGING_PLATFORM_ORIGIN
        if os.getenv("FOMIZERO_PLATFORM_OWNER_ORIGIN") == STAGING_PLATFORM_ORIGIN
        else PLATFORM_ORIGIN
    )


def require_platform_origin(request: Request) -> None:
    if request.headers.get("origin") != platform_origin():
        raise HTTPException(403, "Use o endereço oficial da Central de Operações.")


def _serializer():
    if not config.ADMIN_SESSION_SECRET:
        raise HTTPException(503, "Acesso temporariamente indisponível.")
    return URLSafeTimedSerializer(config.ADMIN_SESSION_SECRET, salt="platform-owner-session-v1")


def set_session(response: Response, user: AdminUser) -> None:
    token = _serializer().dumps({
        "user_id": user.id, "credential_version": user.credential_version or 0,
        "passkey_version": user.passkey_version or 0,
        "sid": secrets.token_urlsafe(24),
    })
    response.set_cookie(COOKIE, token, max_age=MAX_AGE_SECONDS, **COOKIE_OPTIONS)
    response.headers["Cache-Control"] = "private, no-store"


def clear_session(response: Response) -> None:
    response.delete_cookie(COOKIE, **COOKIE_OPTIONS)
    response.delete_cookie(CONFIRMATION_COOKIE, **COOKIE_OPTIONS)
    response.headers["Cache-Control"] = "private, no-store"


def session_binding(request: Request) -> str:
    return sha256(request.cookies.get(COOKIE, "").encode()).hexdigest()


def _confirmation_serializer():
    if not config.ADMIN_SESSION_SECRET:
        raise HTTPException(503, "Acesso temporariamente indisponível.")
    return URLSafeTimedSerializer(config.ADMIN_SESSION_SECRET, salt="platform-owner-confirmation-v1")


def set_confirmation(request: Request, response: Response) -> None:
    token = _confirmation_serializer().dumps(session_binding(request))
    response.set_cookie(CONFIRMATION_COOKIE, token, max_age=CONFIRMATION_MAX_AGE_SECONDS, **COOKIE_OPTIONS)
    response.headers["Cache-Control"] = "private, no-store"


def require_recent_confirmation(request: Request, user: AdminUser) -> None:
    if user.passkey_id is None:
        return
    require_platform_origin(request)
    try:
        binding = _confirmation_serializer().loads(
            request.cookies.get(CONFIRMATION_COOKIE, ""), max_age=CONFIRMATION_MAX_AGE_SECONDS,
        )
    except BadSignature:
        binding = ""
    if not secrets.compare_digest(binding, session_binding(request)):
        raise HTTPException(403, detail={
            "code": "platform_passkey_confirmation_required",
            "message": "Confirme sua passkey para continuar.",
        })


def authenticate(request: Request, db: Session, token: str, *, lock: bool = False) -> AdminUser:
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
    user = db.get(AdminUser, user_id, with_for_update=lock, populate_existing=lock)
    if (user is None or not user.active or user.role.lower() not in {"admin", "owner"}
            or payload["credential_version"] != (user.credential_version or 0)
            or payload.get("passkey_version", 0) != (user.passkey_version or 0)
            or (user.passkey_id is None and enrollment_digest())):
        raise expired
    return user
