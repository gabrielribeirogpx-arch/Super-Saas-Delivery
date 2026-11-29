from datetime import datetime, timezone
from math import isfinite
import re
from urllib.parse import urlparse
from uuid import UUID, NAMESPACE_URL, uuid5

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_role
from app.models.admin_user import AdminUser
from app.models.ifood_event import IFoodEvent
from app.models.order import Order
from app.routers.admin_ifood_orders import _order_access, _shipping_rejection
from app.services.ifood_events import IFOOD_API

router = APIRouter(prefix="/api/admin/ifood-on-demand", tags=["admin-ifood-on-demand"])
owner = require_role(["owner"])
DELIVERY_EVENTS = {
    "ASSIGN_DRIVER": "assigned",
    "GOING_TO_ORIGIN": "assigned",
    "ARRIVED_AT_ORIGIN": "at_store",
    "COLLECTED": "in_route",
    "DISPATCHED": "in_route",
    "GOING_TO_DESTINATION": "in_route",
    "ARRIVED_AT_DESTINATION": "in_route",
    "DELIVERED": "delivered",
    "CONCLUDED": "concluded",
    "CANCELLED": "cancelled",
    "DELIVERY_CANCELLATION_REQUEST_ACCEPTED": "cancelled",
}


class OnDemandContractRequest(BaseModel):
    quote_id: UUID


def _order(db: Session, user: AdminUser, order_id: int, *, lock: bool = False):
    query = select(Order).where(Order.id == order_id, Order.tenant_id == user.tenant_id)
    order = db.scalar(query.with_for_update() if lock else query)
    if order is None:
        raise HTTPException(404, "Pedido não encontrado.")
    return order


def _access(db: Session, user: AdminUser):
    access = _order_access(db, user.tenant_id)
    if access is None or not access[0] or not access[1]:
        raise HTTPException(409, "Conecte uma loja iFood com o On-Demand habilitado.")
    return access[0], access[1]


def _eligibility(order: Order):
    if (
        order.order_type != "delivery" or order.status.upper() not in {"READY", "PRONTO", "READY_FOR_DELIVERY"}
        or order.assigned_delivery_user_id or order.start_delivery_at or order.ifood_on_demand
    ):
        raise HTTPException(409, "A contratação exige um pedido de entrega pronto e sem entregador atribuído.")


def _address(order: Order):
    raw = order.delivery_address_json or {}
    coordinates = raw.get("coordinates") or {}
    lat = order.destination_lat if order.destination_lat is not None else coordinates.get("lat")
    lng = order.destination_lng if order.destination_lng is not None else coordinates.get("lng")
    if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)) or not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise HTTPException(422, "O endereço do pedido precisa de uma localização válida no mapa.")
    address = {
        "postalCode": re.sub(r"\D", "", str(raw.get("zip") or raw.get("cep") or "")),
        "streetNumber": str(raw.get("number") or order.number or "").strip(),
        "streetName": str(raw.get("street") or order.street or "").strip(),
        "neighborhood": str(raw.get("neighborhood") or order.neighborhood or "").strip(),
        "city": str(raw.get("city") or order.city or "").strip(),
        "state": str(raw.get("state") or "").strip().upper(),
        "country": "BR",
    }
    if (
        not all(address.values()) or len(address["postalCode"]) != 8 or not re.fullmatch(r"[A-Z]{2}", address["state"])
        or not 2 <= len(address["city"]) <= 50
        or any(len(address[key]) > 50 for key in ("streetName", "streetNumber", "neighborhood"))
    ):
        raise HTTPException(422, "Confira o CEP, logradouro, número, bairro, cidade e UF do pedido.")
    return {
        **address, "coordinates": {"latitude": lat, "longitude": lng},
        "complement": str(raw.get("complement") or order.complement or "")[:50],
        "reference": str(raw.get("reference") or order.reference or "")[:70],
    }


def _contract_payload(order: Order, quote_id: str):
    total = order.total_cents or order.valor_total
    paid = sum(payment.amount_cents for payment in order.payments if payment.tenant_id == order.tenant_id and payment.status == "paid")
    if total <= 0 or paid < total:
        raise HTTPException(422, "O On-Demand neste painel exige um pedido integralmente pago no Fomizero.")
    phone = re.sub(r"\D", "", order.customer_phone or order.cliente_telefone or "")
    if len(phone) in {12, 13} and phone.startswith("55"):
        phone = phone[2:]
    name = (order.customer_name or order.cliente_nome or "").strip()
    if not name or len(phone) not in {10, 11}:
        raise HTTPException(422, "Informe o nome e um telefone brasileiro com DDD para a entrega.")
    items = []
    for line in order.order_items:
        price = line.unit_price_cents * line.quantity
        if line.quantity <= 0 or price < 0 or line.subtotal_cents < price:
            raise HTTPException(422, "Confira as quantidades e valores dos itens do pedido.")
        items.append({
            "id": str(uuid5(NAMESPACE_URL, f"fomizero:{order.tenant_id}:order-item:{line.id}")),
            "name": line.name[:50], "quantity": line.quantity, "unitPrice": line.unit_price_cents / 100,
            "price": price / 100, "optionsPrice": (line.subtotal_cents - price) / 100,
            "totalPrice": line.subtotal_cents / 100,
        })
    if not items:
        raise HTTPException(422, "A entrega exige um pedido com itens registrados.")
    return {
        "displayId": str(order.daily_order_number or order.id)[-4:],
        "customer": {"name": name[:50], "phone": {
            "countryCode": "55", "areaCode": phone[:2], "number": phone[2:], "type": "CUSTOMER",
        }},
        "delivery": {"merchantFee": float(order.delivery_fee), "quoteId": quote_id, "deliveryAddress": _address(order)},
        "items": items,
    }


@router.post("/{order_id}/quote")
def on_demand_quote(
    order_id: int, response: Response, user: AdminUser = Depends(owner), db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    token, merchant = _access(db, user)
    order = _order(db, user, order_id, lock=True)
    _eligibility(order)
    address = _contract_payload(order, "")["delivery"]["deliveryAddress"]
    try:
        result = httpx.get(
            f"{IFOOD_API}/shipping/v1.0/merchants/{merchant}/deliveryAvailabilities",
            params=address["coordinates"], headers={"Authorization": f"Bearer {token}"}, timeout=8,
        )
        result.raise_for_status()
        raw = result.json()
        expiry = datetime.fromisoformat(raw["expirationAt"])
        quote = {
            "quote_id": str(UUID(raw["id"])), "expires_at": expiry.isoformat(),
            "price": float(raw["quote"]["netValue"]),
            "minimum_seconds": int(raw["deliveryTime"]["min"]), "maximum_seconds": int(raw["deliveryTime"]["max"]),
        }
        if expiry.utcoffset() is None or not isfinite(quote["price"]):
            raise ValueError("Invalid delivery quote")
    except httpx.HTTPStatusError as exc:
        raise _shipping_rejection(exc.response.status_code) from None
    except (httpx.RequestError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(502, "Não foi possível obter uma cotação do iFood.") from None
    order.ifood_on_demand_quote = {**quote, "merchant": merchant, "address": address}
    db.commit()
    return quote


def _tracking_url(raw):
    if isinstance(raw, str):
        parsed = urlparse(raw)
        if parsed.scheme == "https" and parsed.netloc == "meupedido.ifood.com.br":
            return raw
    return None


@router.post("/{order_id}/request", status_code=202)
def on_demand_request(
    order_id: int, payload: OnDemandContractRequest, user: AdminUser = Depends(owner), db: Session = Depends(get_db),
):
    token, merchant = _access(db, user)
    order = _order(db, user, order_id, lock=True)
    _eligibility(order)
    quote_id = str(payload.quote_id)
    body = _contract_payload(order, quote_id)
    quote = order.ifood_on_demand_quote
    if (
        not quote or quote["quote_id"] != quote_id or quote["merchant"] != merchant
        or datetime.fromisoformat(quote["expires_at"]) <= datetime.now(timezone.utc)
        or quote["address"] != body["delivery"]["deliveryAddress"]
    ):
        raise HTTPException(409, "Consulte uma nova cotação para este pedido.")
    order.ifood_on_demand = {"merchant": merchant, "status": "pending", "price": quote["price"]}
    order.ifood_on_demand_quote = None
    db.commit()
    rejection = None
    try:
        result = httpx.post(
            f"{IFOOD_API}/shipping/v1.0/merchants/{merchant}/orders",
            headers={"Authorization": f"Bearer {token}"}, json=body, timeout=8,
        )
        if result.is_success:
            raw = result.json()
            order.ifood_on_demand = {
                **order.ifood_on_demand, "status": "requested", "id": str(UUID(raw["id"])),
                "tracking_url": _tracking_url(raw.get("trackingUrl")),
            }
        elif 400 <= result.status_code < 500 and result.status_code != 409:
            rejection = _shipping_rejection(result.status_code)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        rejection = HTTPException(502, "Não foi possível conectar ao serviço de entregas do iFood.")
    except (httpx.RequestError, ValueError, KeyError, AttributeError, TypeError):
        pass
    if rejection:
        order.ifood_on_demand = None
        db.commit()
        raise rejection
    db.commit()
    return {"status": order.ifood_on_demand["status"]}


@router.get("/{order_id}")
def on_demand_status(
    order_id: int, response: Response, user: AdminUser = Depends(owner), db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    order = _order(db, user, order_id)
    shipment = order.ifood_on_demand
    if not shipment:
        return {"shipment": None}
    remote_id = shipment.get("id")
    code = None
    if remote_id:
        code = db.scalar(select(IFoodEvent.code).where(
            IFoodEvent.tenant_id == user.tenant_id, IFoodEvent.merchant_id == shipment["merchant"],
            IFoodEvent.order_id == remote_id, IFoodEvent.code.in_(DELIVERY_EVENTS),
        ).order_by(IFoodEvent.occurred_at.desc(), IFoodEvent.event_id.desc()).limit(1))
    return {"shipment": {
        "status": DELIVERY_EVENTS.get(code, shipment["status"]), "tracking_url": shipment.get("tracking_url"),
    }}
