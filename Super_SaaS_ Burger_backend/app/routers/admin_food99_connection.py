"""Read-only owner handoff to an authorization page supplied by operations."""
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_role
from app.models.food99_production import Food99ProductionBinding
from app.routers.food99_production import _id, _shop_key
from app.services.authorization_service import AuthorizationService

router = APIRouter(prefix="/api/admin/99food/connection", tags=["admin-99food"])


def approved_url(app_id: str) -> str | None:
    # For an opaque URL the authenticated issuance record is the provenance.
    if os.getenv("FOOD99_CONNECTION_PILOT_AUTHORIZATION_APP_ID") != app_id:
        return None
    value = os.getenv("FOOD99_CONNECTION_PILOT_AUTHORIZATION_URL", "")
    if not value.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in value) or "\\" in value or "#" in value:
        return None
    try:
        expires = datetime.fromisoformat(os.getenv("FOOD99_CONNECTION_PILOT_AUTHORIZATION_EXPIRES_AT", ""))
        now = datetime.now(timezone.utc)
        if expires.utcoffset() != timedelta(0) or not now < expires <= now + timedelta(days=7):
            return None
        parts = urlsplit(value)
        if (
            parts.scheme != "https"
            or parts.netloc != "merchant.99app.com"
            or parts.path != "/pt-BR/manager/app-authorize"
        ):
            return None
        query = parse_qs(parts.query, keep_blank_values=True, max_num_fields=32)
        if "app_id" in query and query["app_id"] != [app_id]:
            return None
        return value
    except ValueError:
        return None


@router.get("")
def connection(
    response: Response,
    user=Depends(require_role(["owner"])),
    db: Session = Depends(get_db),
):
    if AuthorizationService.normalize_role(user.role) != "owner":
        raise HTTPException(403, "Somente o proprietário pode acompanhar a autorização.")

    response.headers["Cache-Control"] = "no-store"
    unavailable = {"status": "unavailable"}
    if (
        os.getenv("FOOD99_CONNECTION_PILOT_ENABLED") != "1"
        or os.getenv("FOOD99_CONNECTION_PILOT_TENANT") != str(user.tenant_id)
    ):
        return unavailable

    app_id = _id(os.getenv("FOOD99_PRODUCTION_APP_ID"))
    app_shop_id = os.getenv("FOOD99_CONNECTION_PILOT_APP_SHOP")
    raw_shop_id = os.getenv("FOOD99_CONNECTION_PILOT_SHOP")
    shop_id = _id(raw_shop_id)
    if (
        not app_id
        or ((raw_shop_id is None) != (app_shop_id is None))
        or (raw_shop_id is not None and not shop_id)
        or (app_shop_id is not None and not _shop_key(app_shop_id))
    ):
        return unavailable

    model = Food99ProductionBinding
    candidates = [model.tenant_id == user.tenant_id]
    if app_shop_id is not None:
        candidates.append(model.app_shop_id == app_shop_id)
    if shop_id is not None:
        candidates.append(model.shop_id == shop_id)
    bindings = db.execute(
        select(model.tenant_id, model.app_shop_id, model.shop_id, model.verified_at, model.suspended_at)
        .where(model.app_id == app_id, or_(*candidates))
    ).all()
    if bindings:
        if len(bindings) != 1 or bindings[0][:3] != (user.tenant_id, app_shop_id, shop_id):
            return unavailable
        binding = bindings[0]
        if binding.suspended_at is not None:
            return {"status": "suspended"}
        if binding.verified_at is not None:
            return {"status": "verified"}

    if shop_id is not None:
        return {"status": "verifying"}
    return {"status": "pending", "authorization_url": approved_url(app_id)}
