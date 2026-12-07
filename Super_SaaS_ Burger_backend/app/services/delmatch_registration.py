"""Single-attempt registration using the documented Del Match staging contract."""

from contextlib import closing
from datetime import datetime, timezone
from enum import Enum
import logging
import http.client
import json
import os
import ssl
from uuid import uuid4

from fastapi import HTTPException
import sqlalchemy as sa
from sqlalchemy.exc import SQLAlchemyError

from app.services.manual_delivery_preview import delmatch_staging_token, prepare_delivery_preview
from app.services.native_dispatch_reservation import (
    NativeDispatchReservation, pilot_enabled, reserve_dispatch,
)

HOST = "homl.delmatchapp.com"
PATH = "/api/deliveries/default/"
MAX_RESPONSE = 16384


class RegistrationOutcome(str, Enum):
    UNKNOWN = "unknown"
    REJECTED = "rejected"
    ACCEPTED = "accepted"


def registration_token(user):
    if (os.getenv("DEL_MATCH_SEND_ENABLED") != "1"
            or os.getenv("DEL_MATCH_SEND_ENVIRONMENT") != "staging"
            or os.getenv("DEL_MATCH_SEND_TENANT_ID") != str(user.tenant_id)
            or not pilot_enabled(user.tenant_id)):
        return None
    return delmatch_staging_token(user)


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError()
    return fields


def post_registration(payload):
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_default_certs()
        with closing(http.client.HTTPSConnection(HOST, 443, timeout=8, context=context)) as client:
            client.set_debuglevel(0)
            client.request("POST", PATH, body=json.dumps(payload).encode(), headers={
                "Accept": "application/json", "Content-Type": "application/json", "Connection": "close",
            })
            response = client.getresponse()
            if response.status != 200 or response.headers.get_content_type() != "application/json":
                return RegistrationOutcome.UNKNOWN
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                return RegistrationOutcome.UNKNOWN
            fields = json.loads(raw, object_pairs_hook=_unique_fields)
            if isinstance(fields, dict):
                if fields.get("success") is True:
                    return RegistrationOutcome.ACCEPTED
                if fields.get("success") is False:
                    return RegistrationOutcome.REJECTED
            return RegistrationOutcome.UNKNOWN
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        return RegistrationOutcome.UNKNOWN


def register_order(db, order, token):
    key = (order.tenant_id, order.id)
    existing = db.get(NativeDispatchReservation, key)
    if existing is not None and existing.provider == "delmatch":
        return {
            "state": "requested" if existing.delmatch_confirmed else "pending",
            "reference": existing.delmatch_reference,
        }
    payload = prepare_delivery_preview(db, order, None)
    reservation = reserve_dispatch(db, order, "delmatch")
    if reservation is None:
        raise HTTPException(409, "Guarda de despacho indisponível.")
    reference = uuid4().hex
    reservation.delmatch_reference = reference
    reservation.delmatch_outcome = RegistrationOutcome.UNKNOWN.value
    db.commit()

    # The committed reservation is also the state after interruption.
    outcome = post_registration({
        **payload, "merchant": {"restaurantId": token}, "shortReference": reference,
    })
    try:
        saved = db.scalar(sa.update(NativeDispatchReservation).where(
            NativeDispatchReservation.tenant_id == key[0],
            NativeDispatchReservation.order_id == key[1],
            NativeDispatchReservation.provider == "delmatch",
            NativeDispatchReservation.delmatch_reference == reference,
            NativeDispatchReservation.delmatch_observed_at.is_(None),
        ).values(
            delmatch_confirmed=outcome is RegistrationOutcome.ACCEPTED,
            delmatch_outcome=outcome.value,
            delmatch_observed_at=datetime.now(timezone.utc),
        ).returning(NativeDispatchReservation.delmatch_outcome))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logging.getLogger(__name__).warning("Del Match: falha ao gravar classificação do envio")
        saved = None
    return {"state": "requested" if saved == RegistrationOutcome.ACCEPTED else "pending",
            "reference": reference}
