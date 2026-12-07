"""Validate an existing internal order using its current store data."""

import json
import os

import sqlalchemy as sa
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from app.core import config

from app.models.finance import OrderPayment


def prepare_delivery_preview(db, order, minutes):
    channel = (order.channel or "").strip().lower()
    if (order.order_type != "delivery" or channel not in {"", "own_store", "public_menu", "pdv"}
            or order.status.upper() not in {"READY", "PRONTO", "READY_FOR_DELIVERY"}
            or order.assigned_delivery_user_id is not None or order.start_delivery_at is not None
            or order.ifood_on_demand is not None or order.entrega99_delivery is not None):
        raise HTTPException(409, "Use um pedido interno pronto para entrega e sem despacho existente.")
    paid = db.scalar(sa.select(sa.func.coalesce(sa.func.sum(OrderPayment.amount_cents), 0)).where(
        OrderPayment.order_id == order.id, OrderPayment.tenant_id == order.tenant_id,
        OrderPayment.status == "paid",
    ))
    total = order.total_cents or order.valor_total
    if total <= 0 or paid < total:
        raise HTTPException(422, "Confirme o pagamento integral antes do cadastro.")

    raw = order.delivery_address_json or {}
    if not isinstance(raw, dict):
        raise HTTPException(422, "Revise o endereço estruturado do pedido.")
    fields = {
        "streetName": (raw.get("street") or order.street, "logradouro"),
        "streetNumber": (raw.get("number") or order.number, "número"),
        "neighborhood": (raw.get("neighborhood") or order.neighborhood, "bairro"),
        "city": (raw.get("city") or order.city, "cidade"),
        "state": (raw.get("state"), "UF"),
        "name": (order.customer_name or order.cliente_nome, "nome"),
        "phone": (order.customer_phone or order.cliente_telefone, "telefone"),
    }
    missing = [label for value, label in fields.values() if not isinstance(value, str) or not value.strip()]
    if missing:
        raise HTTPException(422, "Preencha no pedido: " + ", ".join(missing) + ".")
    if minutes is not None and (type(minutes) is not int or not 1 <= minutes <= 180):
        raise HTTPException(422, "Minutos deve ser um inteiro entre 1 e 180.")

    values = {key: value.strip() for key, (value, _) in fields.items()}
    customer = {key: values.pop(key) for key in ("name", "phone")}
    for key, value in {"postalCode": raw.get("cep") or raw.get("zip"),
                       "complement": raw.get("complement") or order.complement,
                       "reference": raw.get("reference") or order.reference}.items():
        if isinstance(value, str) and value.strip():
            values[key] = value.strip()
    return {"deliveryAddress": values, "customer": customer, "type": "DELIVERY",
            **({"minutes": minutes} if minutes is not None else {})}


def delmatch_staging_token(user):
    railway_env = os.getenv("RAILWAY_ENVIRONMENT_NAME", "").strip().lower()
    if (not config.IS_STAGE or config.IS_PROD
            or railway_env not in {"", "stage", "staging", "homolog"}
            or os.getenv("DEL_MATCH_PREVIEW_ENABLED") != "1"
            or user.role.strip().lower() != "owner" or not user.active):
        return None
    try:
        encrypted = json.loads(os.getenv("DEL_MATCH_STAGING_CONNECTIONS", "{}"))
        if not isinstance(encrypted, dict):
            return None
        entry = encrypted.get(str(user.tenant_id))
        if not isinstance(entry, str):
            return None
        # The original key name is accepted only inside the staging gate above.
        key = os.getenv("DEL_MATCH_STAGING_CONNECTION_KEY")
        if key is None:
            key = os.environ["DEL_MATCH_CONNECTION_KEY"]
        cipher = Fernet(key.encode())
        connection = json.loads(cipher.decrypt(entry.encode()))
        if (
            isinstance(connection, dict)
            and connection.get("tenant_id") == user.tenant_id
            and connection.get("environment") == "staging"
            and isinstance(connection.get("restaurant_token"), str)
            and bool(connection["restaurant_token"].strip())
        ):
            return connection["restaurant_token"]
    except (ValueError, KeyError, InvalidToken):
        return None


def delmatch_preview_available(user):
    return delmatch_staging_token(user) is not None
