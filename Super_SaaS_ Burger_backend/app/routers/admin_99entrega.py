import json
import os
import re
from datetime import datetime, timezone
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.services.native_dispatch_reservation import reserve_dispatch
from app.core.database import get_db
from app.deps import require_role
from app.models.admin_user import AdminUser
from app.routers.admin_ifood_on_demand import _eligibility, _order
from app.services.order_outbox import enqueue_order_status_changed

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


class ProviderRejected(HTTPException):
    """The provider returned a recognized error envelope."""


def _provider_post(client, path, payload, *, token=None, query=None):
    try:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = (
            client.get(path, params=query, headers=headers)
            if query is not None else client.post(path, json=payload, headers=headers)
        )
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Não foi possível consultar a 99Entrega. Tente novamente.") from None
    if not isinstance(result, dict) or result.get("errno") != 0 or not isinstance(result.get("data"), dict):
        errno = result.get("errno") if isinstance(result, dict) else None
        reference = f" Código 99Entrega: {errno}." if type(errno) is int and errno else ""
        # Duplicate references can correspond to an existing or in-flight booking.
        # Keep the reservation so the operator can recover through order detail.
        error = ProviderRejected if type(errno) is int and errno and errno not in {6102, 6105} else HTTPException
        raise error(502, f"A 99Entrega não confirmou a operação.{reference}")
    return result["data"]


def _destination_address(order):
    raw = order.delivery_address_json or {}
    destination = {key: raw.get(key) or getattr(order, key, None) for key in (
        "street", "number", "complement", "neighborhood", "city", "state", "cep", "zip",
    )}
    try:
        return structured_address(destination)
    except ValueError:
        raise HTTPException(422, "Confira o CEP, logradouro, bairro, cidade e UF do pedido.") from None


def _token(client, connection):
    auth = _provider_post(client, "/oauth/v1/token", {
        "grant_type": "client_credentials", "scope": "entrega.order",
        "client_id": connection.client_id, "client_secret": connection.client_secret,
    })
    token = auth.get("access_token")
    if not isinstance(token, str) or not token.strip():
        raise HTTPException(502, "A 99Entrega não retornou um token válido.")
    return token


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
    order = _order(db, user, order_id, lock=True)
    _eligibility(order)
    dropoff = _destination_address(order)
    with httpx.Client(base_url=API_ROOT, timeout=8) as client:
        token = _token(client, connection)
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
    order.entrega99_quote = {
        "id": estimate_id, "price_cents": fee, "expires_at": expires_at.isoformat(),
        "pickup": pickup, "dropoff": dropoff, "vehicle_type": options.vehicle_type,
        "client_id": connection.client_id,
    }
    db.commit()
    return {"quote_id": estimate_id, "price_cents": fee, "expires_at": expires_at, "distance_meters": data.get("delivery_distance")}


class ContractRequest(BaseModel):
    quote_id: str
    package_weight: Literal["1kg", "5kg", "10kg"]


def _contact(name, phone, note):
    phone = re.sub(r"\D", "", phone or "")
    if len(phone) in (12, 13) and phone.startswith("55"):
        phone = phone[2:]
    name = (name or "").strip()
    if not name or len(phone) not in (10, 11):
        raise HTTPException(422, "Confira o nome e o telefone com DDD da loja e do cliente.")
    return {"name": name, "phone": phone, "note": (note or "")[:127]}


@router.post("/orders/{order_id}/contract")
def contract(
    order_id: int, options: ContractRequest,
    user: AdminUser = Depends(owner), db: Session = Depends(get_db),
):
    configured = _connection(user.tenant_id)
    if configured is None:
        raise HTTPException(409, "Configure a 99Entrega para esta loja.")
    connection, pickup = configured
    order = _order(db, user, order_id, lock=True)
    if order.entrega99_delivery:
        return {"status": order.entrega99_delivery["status"]}

    _eligibility(order)
    estimate = order.entrega99_quote
    if (
        not estimate or estimate["id"] != options.quote_id or estimate["client_id"] != connection.client_id
        or datetime.fromisoformat(estimate["expires_at"]) <= datetime.now(timezone.utc)
        or estimate["pickup"] != pickup or estimate["dropoff"] != _destination_address(order)
    ):
        raise HTTPException(409, "Consulte uma nova cotação para este pedido.")

    total = order.total_cents or order.valor_total
    paid = sum(p.amount_cents for p in order.payments if p.tenant_id == user.tenant_id and p.status == "paid")
    if total <= 0 or paid < total:
        raise HTTPException(422, "Confirme o pagamento integral do pedido antes de contratar a entrega.")

    sender = _contact(connection.pickup.get("name"), connection.pickup.get("phone"), connection.pickup.get("note"))
    recipient = _contact(order.customer_name or order.cliente_nome, order.customer_phone or order.cliente_telefone, order.reference)
    reference = f"fomizero-{user.tenant_id}-{order.id}"
    payload = {
        "external_order_id": reference, "vehicle_type": estimate["vehicle_type"],
        "estimate_id": estimate["id"],
        "pickup_info": {"structured_address": estimate["pickup"], **sender},
        "dropoff_info": {"structured_address": estimate["dropoff"], **recipient},
        "package_info": {"package_type": "food", "package_weight": options.package_weight},
        "need_pickup_code": False, "need_dropoff_code": True, "return_type": 1,
    }

    reservation = reserve_dispatch(db, order, "99entrega")
    with httpx.Client(base_url=API_ROOT, timeout=8) as client:
        token = _token(client, connection) if reservation is None else None
        order.entrega99_delivery = {
            "external_order_id": reference, "status": "pending",
            "price_cents": estimate["price_cents"], "client_id": connection.client_id,
        }
        db.commit()
        # For pilot orders, reserve durably even before authenticating with the provider.
        order = _order(db, user, order_id, lock=True)
        if reservation is not None:
            try:
                token = _token(client, connection)
            except HTTPException:
                order.entrega99_delivery = None
                db.delete(reservation)
                db.commit()
                raise
        try:
            result = _provider_post(client, "/entrega/v1/order/create", payload, token=token)
        except ProviderRejected:
            if reservation is None:
                order.entrega99_delivery = None
            db.commit()
            raise
        except HTTPException:
            return {"status": "pending"}

        remote_id = result.get("order_id")
        if isinstance(remote_id, str) and remote_id and result.get("external_order_id") == reference:
            order.entrega99_delivery = {**order.entrega99_delivery, "id": remote_id, "status": "finding"}
            order.entrega99_quote = None
            db.commit()
    return {"status": order.entrega99_delivery["status"]}


@router.post("/orders/{order_id}/refresh")
def refresh(order_id: int, user: AdminUser = Depends(owner), db: Session = Depends(get_db)):
    order = _order(db, user, order_id, lock=True)
    booking = order.entrega99_delivery
    configured = _connection(user.tenant_id)
    if not booking or configured is None or booking["client_id"] != configured[0].client_id:
        raise HTTPException(409, "A entrega ou a conexão da loja está indisponível.")
    with httpx.Client(base_url=API_ROOT, timeout=8) as client:
        token = _token(client, configured[0])
        result = _provider_post(client, "/entrega/v1/order/detail", None, token=token,
                                query={"external_order_id": booking["external_order_id"]})
    status = result.get("status")
    if (
        result.get("external_order_id") != booking["external_order_id"]
        or status not in ("finding", "waiting", "delivering", "completed", "canceled", "closed")
    ):
        raise HTTPException(502, "A 99Entrega retornou um status inválido.")
    order.entrega99_delivery = {**booking, "status": status}
    order.entrega99_quote = None
    previous = order.status
    if status in ("delivering", "completed"):
        order.start_delivery_at = order.start_delivery_at or datetime.now(timezone.utc)
        order.status = "DELIVERED" if status == "completed" or order.status == "DELIVERED" else "OUT_FOR_DELIVERY"
    if order.status != previous:
        enqueue_order_status_changed(db, order, previous)
    db.commit()
    return {"status": status}
