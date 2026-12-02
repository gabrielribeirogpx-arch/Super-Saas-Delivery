import hashlib
import hmac
import json
import logging
import os
import re
from datetime import datetime, timezone

import httpx

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app.core.database import get_db
from app.models.food99_callback import Food99Callback
from app.models.food99_callback_failure import Food99CallbackFailure
from app.models.food99_test_order import Food99TestOrder
from app.models.tenant import Tenant
from app.services.food99_orders import API_ROOT, MAX_ID, Food99Error, fetch_order, kitchen_card, platform_delivery_status

router = APIRouter()
MAX_BODY_BYTES = 1024 * 1024
MAX_INT64 = MAX_ID
ORDER_EVENTS = {"orderNew", "orderCancel", "orderFinish", "deliveryStatus"}
logger = logging.getLogger(__name__)


def _error(status_code: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"errno": 1, "errmsg": message})


def _record(db: Session, receipt: Food99Callback) -> bool:
    digest = receipt.body_digest
    db.add(receipt)
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        if db.get(Food99Callback, digest) is None:
            raise
        return False


def _order_id(data):
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except (ValueError, RecursionError):
            return None
    value = data.get("order_id") if isinstance(data, dict) else None
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,18}", value):
        value = int(value)
    return str(value) if type(value) is int and 0 < value <= MAX_INT64 else None


def process_test_callback(db, receipt, data, secret):
    if db.get(Food99Callback, receipt.body_digest) is not None:
        return "already_processed"

    result = "already_processed"

    shop = os.getenv("FOOD99_TEST_APP_SHOP_ID")
    shop_id = os.getenv("FOOD99_TEST_SHOP_ID")
    tenant_slug = os.getenv("FOOD99_TEST_TENANT_SLUG")
    if shop and receipt.app_shop_id == shop and receipt.event_type in ORDER_EVENTS:
        if not shop_id or not tenant_slug:
            raise Food99Error("Test store mapping is incomplete")
        tenant_id = db.scalar(select(Tenant.id).where(Tenant.slug == tenant_slug))
        if tenant_id is None:
            raise Food99Error("Test store tenant not found")

        order_id = _order_id(data)
        if order_id is None:
            raise Food99Error("Missing or invalid order_id")
        terminal = receipt.event_type in {"orderCancel", "orderFinish"}
        existing = db.get(Food99TestOrder, (tenant_id, order_id), with_for_update=receipt.event_type != "orderNew")
        if receipt.event_type == "deliveryStatus":
            if (
                existing is not None and existing.card
                and existing.card.get("status") in {"pending", "preparing", "ready", "out_for_delivery"}
                and existing.card.get("delivery_type") != 2
            ):
                with httpx.Client(base_url=API_ROOT, timeout=1.2) as client:
                    order = fetch_order(client, receipt.app_id, secret, shop, shop_id, order_id)
                platform_status = platform_delivery_status(order)
                if platform_status:
                    existing.card = {
                        **existing.card, "status": "out_for_delivery", "delivery_type": 1,
                        "platform_delivery_status": max(platform_status, existing.card.get("platform_delivery_status") or 0),
                    }
        elif terminal or existing is None:
            card = None
            if not terminal:
                with httpx.Client(base_url=API_ROOT, timeout=1.2) as client:
                    order = fetch_order(client, receipt.app_id, secret, shop, shop_id, order_id)
                card = kitchen_card(order, order_id, datetime.now(timezone.utc))

            if receipt.event_type == "orderFinish" and existing is not None and existing.card is not None:
                card = {**existing.card, "status": "delivered", "delivery_address": None, "destination_lat": None, "destination_lng": None}

            insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
            statement = insert(Food99TestOrder).values(
                tenant_id=tenant_id, order_id=order_id, card=card,
            )
            if terminal:
                statement = statement.on_conflict_do_update(
                    index_elements=["tenant_id", "order_id"], set_={"card": card},
                )
            else:
                statement = statement.on_conflict_do_nothing()
            inserted = db.execute(statement)
            if receipt.event_type == "orderNew" and inserted.rowcount == 1:
                result = "recovered" if card is not None else "order_closed"

    if not _record(db, receipt):
        return "already_processed"
    return result


def _process_with_diagnostics(db, receipt, data, secret):
    try:
        process_test_callback(db, receipt, data, secret)
    except Exception as exc:
        db.rollback()
        try:
            _record_failure(db, receipt, data, exc)
        except Exception:
            db.rollback()
            logger.warning("Could not record 99Food callback failure")
        raise


def _record_failure(db, receipt, data, error):
    slug = os.getenv("FOOD99_TEST_TENANT_SLUG")
    if (
        not slug
        or receipt.app_shop_id != os.getenv("FOOD99_TEST_APP_SHOP_ID")
        or receipt.event_type not in ORDER_EVENTS
    ):
        return
    tenant_id = db.scalar(select(Tenant.id).where(Tenant.slug == slug))
    if tenant_id is None:
        return

    reason = "processing_failed"
    if isinstance(error, Food99Error):
        reason = {
            "Test store mapping is incomplete": "configuration_incomplete",
            "Missing or invalid order_id": "invalid_order_id",
        }.get(str(error), "order_lookup_failed")

    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    statement = insert(Food99CallbackFailure).values(
        body_digest=receipt.body_digest, tenant_id=tenant_id, app_id=receipt.app_id,
        app_shop_id=receipt.app_shop_id, event_type=receipt.event_type,
        event_timestamp=receipt.event_timestamp, order_id=_order_id(data),
        reason=reason, failed_at=datetime.now(timezone.utc),
    )
    db.execute(statement.on_conflict_do_update(
        index_elements=[Food99CallbackFailure.body_digest],
        set_={"reason": statement.excluded.reason, "failed_at": statement.excluded.failed_at},
        where=Food99CallbackFailure.tenant_id == tenant_id,
    ))
    db.commit()


@router.post("/api/webhooks/99food/test")
async def receive_food99_test_callback(request: Request, db: Session = Depends(get_db)):
    secret = os.getenv("FOOD99_TEST_APP_SECRET", "")
    app_id = os.getenv("FOOD99_TEST_APP_ID", "")
    if not secret or not app_id:
        return _error(503, "Webhook is not configured")

    signature = request.headers.get("didi-header-sign", "")
    if not re.fullmatch("[a-fA-F0-9]{32}", signature):
        return _error(401, "Invalid signature")
    raw = bytearray()
    try:
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_BODY_BYTES:
                return _error(413, "Payload too large")
            raw.extend(chunk)
    except ClientDisconnect:
        return _error(400, "Incomplete callback")

    digest = hashlib.md5(raw + secret.encode()).hexdigest()
    if not hmac.compare_digest(digest, signature.lower()):
        return _error(401, "Invalid signature")
    try:
        event = json.loads(raw)
    except (ValueError, RecursionError):
        return _error(400, "Invalid callback JSON")

    if not isinstance(event, dict):
        return _error(400, "Invalid callback")
    received_app_id = event.get("app_id")
    if type(received_app_id) is not int or not 0 < received_app_id <= MAX_INT64 or str(received_app_id) != app_id:
        return _error(403, "Invalid app_id")
    shop = event.get("app_shop_id")
    event_type = event.get("type")
    timestamp = event.get("timestamp")
    if (
        not isinstance(shop, str) or not 0 < len(shop) <= 128
        or not isinstance(event_type, str) or not 0 < len(event_type) <= 80
        or type(timestamp) is not int or not 0 <= timestamp <= MAX_INT64
        or not isinstance(event.get("data"), (dict, list, str))
    ):
        return _error(400, "Invalid callback fields")

    receipt = Food99Callback(
        body_digest=hashlib.sha256(raw).hexdigest(),
        app_id=str(received_app_id),
        app_shop_id=shop,
        event_type=event_type,
        event_timestamp=timestamp,
    )
    try:
        await run_in_threadpool(_process_with_diagnostics, db, receipt, event["data"], secret)
    except Food99Error as exc:
        return _error(503, str(exc))
    return {"errno": 0, "errmsg": "ok"}
