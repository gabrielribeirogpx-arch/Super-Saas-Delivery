import json
import os
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_role
from app.models.admin_user import AdminUser
from app.models.food99_driver_delivery import Food99DriverDelivery
from app.models.tenant import Tenant
from app.routers.admin_99entrega import QuoteRequest, structured_address
from app.routers.kds import _load_food99_order
from app.services.food99_orders import API_ROOT, Food99Error, fetch_order, request_entrega

router = APIRouter(prefix="/api/admin/99food/entrega", tags=["admin-99food-entrega"])
owner = require_role(["owner"])
ENTREGA_ROOT = "https://openapi.99food.com"


def _credentials(db, tenant_id):
    slug = os.getenv("FOOD99_TEST_TENANT_SLUG")
    values = tuple(os.getenv(f"FOOD99_TEST_{name}") for name in ("APP_ID", "APP_SECRET", "APP_SHOP_ID", "SHOP_ID"))
    if slug and all(values) and db.scalar(select(Tenant.slug).where(Tenant.id == tenant_id)) == slug:
        return values
    return None


@router.get("/availability")
def availability(user: AdminUser = Depends(owner), db: Session = Depends(get_db)):
    return {"enabled": _credentials(db, user.tenant_id) is not None}


@router.post("/activate")
def activate(user: AdminUser = Depends(owner), db: Session = Depends(get_db)):
    credentials = _credentials(db, user.tenant_id)
    if credentials is None:
        raise HTTPException(409, "Configure a integração 99Food desta loja.")
    app_id, secret, app_shop_id, _ = credentials
    try:
        with httpx.Client(base_url=ENTREGA_ROOT, timeout=8) as client, httpx.Client(base_url=API_ROOT, timeout=8) as auth:
            request_entrega(client, auth, app_id, secret, app_shop_id, "/v3/entrega/authorization/register")
    except Food99Error as exc:
        raise HTTPException(502, f"A 99Food não ativou a Entrega. {exc}") from None
    return {"enabled": True}


def _address(raw):
    if not isinstance(raw, dict):
        raise ValueError("Endereço incompleto")
    address = raw.get("structured_address", raw)
    if not isinstance(address, dict):
        raise ValueError("Endereço incompleto")
    return {"structured_address": structured_address({
        **address,
        "street": address.get("street") or address.get("poi_street"),
        "number": address.get("number") or address.get("house_number"),
        "cep": address.get("cep") or address.get("zip") or address.get("postal_code"),
    }, postal_key="cep")}


class Food99QuoteRequest(QuoteRequest):
    pickup_address: dict[str, str] | None = None
    dropoff_address: dict[str, str] | None = None


@router.post("/orders/{order_id}/quote")
def quote(
    order_id: str, options: Food99QuoteRequest, response: Response,
    user: AdminUser = Depends(owner), db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    credentials = _credentials(db, user.tenant_id)
    if credentials is None:
        raise HTTPException(409, "Configure a integração 99Food desta loja.")
    app_id, secret, app_shop_id, shop_id = credentials
    order = _load_food99_order(db, user.tenant_id, order_id)
    assigned = db.scalar(select(Food99DriverDelivery.id).where(
        Food99DriverDelivery.tenant_id == user.tenant_id, Food99DriverDelivery.order_id == order_id,
        Food99DriverDelivery.driver_id.is_not(None),
    ))
    if order.card.get("status") != "ready" or order.card.get("delivery_type") != 2 or assigned is not None:
        raise HTTPException(409, "A cotação exige uma entrega própria pronta e sem entregador atribuído.")
    try:
        with httpx.Client(base_url=ENTREGA_ROOT, timeout=8) as client, httpx.Client(base_url=API_ROOT, timeout=8) as auth:
            details = fetch_order(auth, app_id, secret, app_shop_id, shop_id, order_id)
            if details.get("delivery_type") != 2 or details.get("pay_type") != 1 or details.get("cancel_time") or details.get("complete_time"):
                raise HTTPException(409, "A 99Food exige um pedido ativo de entrega própria pago online.")
            try:
                pickup = _address(options.pickup_address or json.loads(os.getenv("FOOD99_TEST_ENTREGA_PICKUP", "null")) or details.get("shop"))
                dropoff = _address(options.dropoff_address or details.get("receive_address"))
            except ValueError:
                raise HTTPException(422, "A cotação exige logradouro, bairro, cidade, UF e CEP na coleta e no destino.") from None
            data = request_entrega(
                client, auth, app_id, secret, app_shop_id, "/v3/entrega/order/estimation",
                vehicle_type=options.vehicle_type, pickup_info=pickup, dropoff_info=dropoff,
            )
    except Food99Error as exc:
        raise HTTPException(502, f"Não foi possível cotar pela 99Food. {exc}") from None
    fee = data.get("fee")
    try:
        expires_at = datetime.fromtimestamp(data["expires_time"], timezone.utc)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        raise HTTPException(502, "A cotação da 99Food veio sem validade.") from None
    if (
        type(fee) is not int or fee < 0 or not data.get("id")
        or data.get("currency") not in {"R$", "BRL"} or expires_at <= datetime.now(timezone.utc)
    ):
        raise HTTPException(502, "A 99Food retornou uma cotação inválida ou vencida.")
    return {
        "price_cents": fee, "expires_at": expires_at,
        "distance_meters": data.get("delivery_distance"), "duration_minutes": data.get("delivery_duration"),
    }
