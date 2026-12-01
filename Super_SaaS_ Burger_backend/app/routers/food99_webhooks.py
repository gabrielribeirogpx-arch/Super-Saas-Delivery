import hashlib
import hmac
import json
import os
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app.core.database import get_db
from app.models.food99_callback import Food99Callback

router = APIRouter()
MAX_BODY_BYTES = 1024 * 1024
MAX_INT64 = 2**63 - 1


def _error(status_code: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"errno": 1, "errmsg": message})


def _record(db: Session, receipt: Food99Callback) -> None:
    digest = receipt.body_digest
    db.add(receipt)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.get(Food99Callback, digest) is None:
            raise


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

    await run_in_threadpool(_record, db, Food99Callback(
        body_digest=hashlib.sha256(raw).hexdigest(),
        app_id=str(received_app_id),
        app_shop_id=shop,
        event_type=event_type,
        event_timestamp=timestamp,
    ))
    return {"errno": 0, "errmsg": "ok"}
