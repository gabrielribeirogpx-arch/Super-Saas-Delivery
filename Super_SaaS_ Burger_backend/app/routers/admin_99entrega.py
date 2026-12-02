import json
import os
import re
from datetime import datetime, timezone
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_role
from app.models.admin_user import AdminUser
from app.routers.admin_ifood_on_demand import _eligibility, _order

router = APIRouter(prefix="/api/admin/99entrega", tags=["admin-99entrega"])
owner = require_role(["owner"])
API_ROOT = "https://entrega-api.99app.com"


class Connection(BaseModel):
    client_id: str
    client_secret: str
    pickup: dict[str, str]


class QuoteRequest(BaseModel):
    vehicle_type: Literal["entrega_moto", "entrega_car"] = "entrega_moto"


def structured_address(raw, *, postal_key="CEP"):
    address = {key: str(raw.get(key) or "").strip() for key in (
        "street", "number", "complement", "neighborhood", "city", "state",
    )}
    address["state"] = address["state"].upper()
    cep = re.sub(r"[^0-9]", "", str(raw.get("cep") or raw.get("zip") or ""))
    if (
        len(cep) != 8 or not re.fullmatch("[A-Z]{2}", address["state"])
        or not all(address[key] for key in ("street", "neighborhood", "city"))
    ):
        raise ValueError("Endereço incompleto")
    return {
        **{key: value for key, value in address.items() if value},
        postal_key: f"{cep[:5]}-{cep[5:]}",
        "country": "BRASIL",
    }


def _connection(tenant_id):
    try:
        settings = json.loads(os.getenv("FOOD99_ENTREGA_CONNECTIONS", "{}"))
        raw = settings.get(str(tenant_id)) if isinstance(settings, dict) else None
        connection = Connection.model_validate(raw)
        if not connection.client_id.strip() or not connection.client_secret.strip():
            return None
        return connection, structured_address(connection.pickup)
    except (ValueError, ValidationError):
        return None


@router.get("/availability")
def availability(user: AdminUser = Depends(owner)):
    return {"enabled": _connection(user.tenant_id) is not None}


def _provider_post(client, path, payload, *, token=None):
    try:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = client.post(path, json=payload, headers=headers)
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Não foi possível consultar a 99Entrega. Tente novamente.") from None
    if not isinstance(result, dict) or result.get("errno") != 0 or not isinstance(result.get("data"), dict):
        errno = result.get("errno") if isinstance(result, dict) else None
        reference = f" Código 99Entrega: {errno}." if type(errno) is int and errno else ""
        raise HTTPException(502, f"A 99Entrega não retornou uma cotação válida.{reference}")
    return result["data"]


@router.post("/orders/{order_id}/quote")
def quote(
    order_id: int, options: QuoteRequest, response: Response,
    user: AdminUser = Depends(owner), db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    configured = _connection(user.tenant_id)
    if configured is None:
        raise HTTPException(409, "Configure a 99Entrega para esta loja.")
    connection, pickup = configured
    order = _order(db, user, order_id)
    _eligibility(order)
    raw = order.delivery_address_json or {}
    destination = {key: raw.get(key) or getattr(order, key, None) for key in (
        "street", "number", "complement", "neighborhood", "city", "state", "cep", "zip",
    )}
    try:
        dropoff = structured_address(destination)
    except ValueError:
        raise HTTPException(422, "Confira o CEP, logradouro, bairro, cidade e UF do pedido.") from None

    with httpx.Client(base_url=API_ROOT, timeout=8) as client:
        auth = _provider_post(client, "/oauth/v1/token", {
            "grant_type": "client_credentials", "scope": "entrega.order",
            "client_id": connection.client_id, "client_secret": connection.client_secret,
        })
        token = auth.get("access_token")
        if not isinstance(token, str) or not token.strip():
            raise HTTPException(502, "A 99Entrega não retornou um token válido.")
        data = _provider_post(client, "/entrega/v1/order/estimate", {
            "vehicle_type": options.vehicle_type,
            "external_order_id": f"fomizero-{user.tenant_id}-{order.id}",
            "pickup_info": {"structured_address": pickup},
            "dropoff_info": {"structured_address": dropoff},
            "return_type": 1,
        }, token=token)

    fee, estimate_id = data.get("fee"), data.get("id")
    try:
        expires_at = datetime.fromtimestamp(int(data["expires_time"]), timezone.utc)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        raise HTTPException(502, "A cotação da 99Entrega veio sem validade.") from None
    if (
        type(fee) is not int or fee < 0 or not isinstance(estimate_id, str) or not estimate_id
        or data.get("currency") != "BRL" or expires_at <= datetime.now(timezone.utc)
    ):
        raise HTTPException(502, "A 99Entrega retornou uma cotação inválida ou vencida.")
    return {"price_cents": fee, "expires_at": expires_at, "distance_meters": data.get("delivery_distance")}
