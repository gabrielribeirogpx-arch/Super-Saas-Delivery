"""Read-only owner handoff to an authorization page supplied by operations."""
import os
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_role
from app.models.food99_production import Food99ProductionBinding
from app.routers.food99_production import _id, _shop_key
from app.services.authorization_service import AuthorizationService

router = APIRouter(prefix="/api/admin/99food/connection", tags=["admin-99food"])


def approved_url(value: str) -> str | None:
    if not value.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in value) or "\\" in value or "#" in value:
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        if (
            parts.scheme == "https"
            and parts.netloc == host
            and host.endswith((".99food.com", ".99app.com"))
            and parts.path.startswith("/")
        ):
            return value
    except ValueError:
        pass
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
    app_shop_id = os.getenv("FOOD99_CONNECTION_PILOT_APP_SHOP", "")
    shop_id = _id(os.getenv("FOOD99_CONNECTION_PILOT_SHOP"))
    if not app_id or not shop_id or not _shop_key(app_shop_id):
        return unavailable

    model = Food99ProductionBinding
    bindings = db.execute(
        select(model.tenant_id, model.app_shop_id, model.shop_id, model.verified_at, model.suspended_at)
        .where(model.app_id == app_id, or_(model.app_shop_id == app_shop_id, model.shop_id == shop_id))
    ).all()
    if bindings:
        if len(bindings) != 1 or bindings[0][:3] != (user.tenant_id, app_shop_id, shop_id):
            return unavailable
        binding = bindings[0]
        if binding.suspended_at is not None:
            return {"status": "suspended"}
        if binding.verified_at is not None:
            return {"status": "verified"}

    url = approved_url(os.getenv("FOOD99_CONNECTION_PILOT_AUTHORIZATION_URL", ""))
    return {"status": "pending", "authorization_url": url}
