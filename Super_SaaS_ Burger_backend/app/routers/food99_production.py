import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app.core.database import get_db
from app.models.food99_production import Food99ProductionBinding, Food99ProductionOrderReceipt
from app.models.tenant import Tenant

router = APIRouter()
MAX_BODY_BYTES = 1024 * 1024


def _id(value):
    if type(value) is int and value > 0 and value <= 2**63 - 1:
        return str(value)
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,18}", value) and int(value) <= 2**63 - 1:
        return value
    return None


def _shop_key(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and value.isprintable()


def _response(status, message):
    return JSONResponse(status_code=status, content={"errno": int(status != 200), "errmsg": message})


def _retain(db, app_id, event, data):
    event_type = event.get("type")
    if event_type == "shopBindStatus":
        # Any documented binding-change notification requires authoritative
        # re-verification. Even a notification of a bind cannot grant access.
        keys = data.get("appShopIDList")
        if (
            not isinstance(keys, list)
            or not keys
            or not all(_shop_key(key) for key in keys)
            or not isinstance(data.get("bindStatus"), str)
            or not data["bindStatus"]
        ):
            return _response(400, "invalid binding event")
        bindings = db.scalars(
            select(Food99ProductionBinding)
            .where(
                Food99ProductionBinding.app_id == app_id,
                Food99ProductionBinding.app_shop_id.in_(set(keys)),
            )
            .order_by(Food99ProductionBinding.app_shop_id)
            .with_for_update()
        ).all()
        for binding in bindings:
            if binding.suspended_at is None:
                binding.suspended_at = datetime.now(timezone.utc)
        db.commit()
        if len(bindings) != len(set(keys)):
            return _response(403, "binding unavailable")
        return _response(200, "ok")

    if event_type != "orderNew":
        return _response(422, "event unavailable")
    app_shop_id = event.get("app_shop_id")
    order_id = _id(data.get("order_id"))
    if not _shop_key(app_shop_id) or order_id is None:
        return _response(400, "invalid order event")
    binding = db.get(Food99ProductionBinding, (app_id, app_shop_id), with_for_update=True)
    if binding is None or binding.verified_at is None or binding.suspended_at is not None:
        return _response(403, "binding unavailable")
    tenant = db.get(Tenant, binding.tenant_id)
    if tenant is None or not tenant.is_active:
        return _response(403, "binding unavailable")
    if "shop_id" in data and _id(data["shop_id"]) != binding.shop_id:
        return _response(403, "binding unavailable")

    key = (app_id, app_shop_id, order_id)
    previous = db.get(Food99ProductionOrderReceipt, key)
    if previous is None:
        db.add(Food99ProductionOrderReceipt(
            app_id=app_id, app_shop_id=app_shop_id, order_id=order_id,
            shop_id=binding.shop_id, tenant_id=binding.tenant_id,
        ))
    elif (previous.shop_id, previous.tenant_id) != (binding.shop_id, binding.tenant_id):
        return _response(403, "binding unavailable")
    db.commit()
    return _response(200, "ok")


def _persist(db, app_id, event, data):
    try:
        return _retain(db, app_id, event, data)
    except SQLAlchemyError:
        db.rollback()
        return _response(503, "event not retained")


@router.post("/api/webhooks/99food/production", include_in_schema=False)
async def production_callback(request: Request, db: Session = Depends(get_db)):
    if os.getenv("FOOD99_PRODUCTION_INGRESS_ENABLED") != "1":
        return _response(404, "unavailable")
    app_id = _id(os.getenv("FOOD99_PRODUCTION_APP_ID"))
    secret = os.getenv("FOOD99_PRODUCTION_APP_SECRET")
    if not app_id or not secret:
        return _response(503, "unavailable")
    signatures = request.headers.getlist("didi-header-sign")
    if len(signatures) != 1 or not re.fullmatch(r"[0-9a-fA-F]{32}", signatures[0]):
        return _response(401, "invalid signature")

    raw = bytearray()
    try:
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_BODY_BYTES:
                return _response(413, "body too large")
            raw.extend(chunk)
    except ClientDisconnect:
        return _response(400, "incomplete body")

    expected = hashlib.md5(raw)
    expected.update(secret.encode())
    if not hmac.compare_digest(expected.hexdigest(), signatures[0].lower()):
        return _response(401, "invalid signature")
    try:
        event = json.loads(raw)
        data = event.get("data") if isinstance(event, dict) else None
        if isinstance(data, str):
            data = json.loads(data)
    except (ValueError, RecursionError):
        return _response(400, "invalid event")
    if not isinstance(data, dict) or type(event.get("timestamp")) is not int or event["timestamp"] <= 0:
        return _response(400, "invalid event")
    if _id(event.get("app_id")) != app_id:
        return _response(403, "binding unavailable")
    return await run_in_threadpool(_persist, db, app_id, event, data)
