"""Separate production marketplace controls within the KDS."""

import os
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, StrictBool
from sqlalchemy import and_, select

from app.core.database import SessionLocal
from app.deps import get_request_tenant_id, require_admin_tenant_access, require_role
from app.models.food99_production import Food99ProductionBinding, Food99ProductionOrderReceipt
from app.models.tenant import Tenant
from app.routers.food99_production import _id
from app.services.food99_production import Food99Unavailable, ProductionFood99
from app.services.food99_production_transport import ProductionTransport

def no_store(response: Response):
    response.headers.update(NO_STORE)


router = APIRouter(
    prefix="/api/kds/99food-production", include_in_schema=False, dependencies=[Depends(no_store)],
)
require_operator = require_role(["owner", "admin", "operator"])
receipt = Food99ProductionOrderReceipt
binding = Food99ProductionBinding
NO_STORE = {"Cache-Control": "no-store"}


def production_sessions():
    return SessionLocal


def _service(request, tenant_id, user, sessions):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    app_id = _id(os.getenv("FOOD99_PRODUCTION_APP_ID"))
    secret = os.getenv("FOOD99_PRODUCTION_APP_SECRET")
    if not (
        os.getenv("FOOD99_PRODUCTION_KDS_ENABLED") == "1"
        and os.getenv("FOOD99_PRODUCTION_INGRESS_ENABLED") == "1"
        and app_id and secret
    ):
        raise HTTPException(404)
    return ProductionFood99(sessions, ProductionTransport(secret), app_id, tenant_id)


def _orders(service):
    return select(receipt).join(binding, and_(
        receipt.app_id == binding.app_id,
        receipt.app_shop_id == binding.app_shop_id,
        receipt.tenant_id == binding.tenant_id,
        receipt.shop_id == binding.shop_id,
    )).join(Tenant, Tenant.id == binding.tenant_id).where(
        receipt.app_id == service.app_id, receipt.tenant_id == service.tenant_id,
        Tenant.is_active.is_(True), binding.suspended_at.is_(None), binding.verified_at.is_not(None),
    )


def _shop(service, order_id):
    if _id(order_id) is None:
        raise HTTPException(404)
    with service.sessions() as db:
        rows = db.scalars(_orders(service).where(receipt.order_id == order_id).limit(2)).all()
        if len(rows) != 1:
            raise HTTPException(404)
        return rows[0].app_shop_id


def _summary(state, order):
    price = order.get("price")
    index = order.get("order_index")
    mode = order.get("delivery_type")
    if not isinstance(price, dict) or type(index) is not int or index < 1 or type(mode) is not int:
        raise Food99Unavailable()
    if mode not in (0, 1, 2):
        raise Food99Unavailable()
    values = {}
    for key in ("real_pay_price", "items_discount", "delivery_discount", "coupon_discount", "shop_paid_money"):
        if key == "shop_paid_money" and order.get("pay_type") != 2:
            continue
        value = price.get(key)
        if value is None and key != "real_pay_price":
            continue
        if type(value) is not int or value < 0:
            raise Food99Unavailable()
        values[key] = value
    items = order.get("order_items")
    if not isinstance(items, list) or not items or any(
        not isinstance(item, dict) or not isinstance(item.get("name"), str)
        or type(item.get("amount")) is not int or item["amount"] < 1 for item in items
    ):
        raise Food99Unavailable()
    return {
        "items": [{"name": item["name"], "quantity": item["amount"]} for item in items],
        "state": state, "order_id": str(order["order_id"]), "order_index": index,
        "delivery_type": mode, "amounts": values,
    }


def _review(service, order_id):
    try:
        return _summary(*service.review(_shop(service, order_id), order_id))
    except Food99Unavailable:
        raise HTTPException(409, "Pedido 99Food indisponível") from None


@router.get("/orders")
def list_production_orders(request: Request, tenant_id=Depends(get_request_tenant_id),
                           user=Depends(require_operator), sessions=Depends(production_sessions)):
    service = _service(request, tenant_id, user, sessions)
    with sessions() as db:
        rows = db.scalars(_orders(service).order_by(receipt.received_at.desc()).limit(20)).all()
        return {"orders": list(dict.fromkeys(row.order_id for row in rows))}


@router.get("/orders/{order_id}")
def detail(request: Request, order_id: str, tenant_id=Depends(get_request_tenant_id),
           user=Depends(require_operator), sessions=Depends(production_sessions)):
    return _review(_service(request, tenant_id, user, sessions), order_id)


class ManualAcceptance(BaseModel):
    confirm: StrictBool


@router.post("/orders/{order_id}/accept")
def accept(request: Request, order_id: str, action: ManualAcceptance, tenant_id=Depends(get_request_tenant_id),
           user=Depends(require_operator), sessions=Depends(production_sessions)):
    service = _service(request, tenant_id, user, sessions)
    if request.headers.get("content-type", "").partition(";")[0].lower() != "application/json" or not action.confirm:
        raise HTTPException(400, "Confirmação manual obrigatória")
    shop = _shop(service, order_id)
    if _review(service, order_id)["state"] != "ready":
        raise HTTPException(409, "Pedido 99Food indisponível para aceite")
    try:
        return {"state": service.manual_accept(shop, order_id, actor_id=user.id)}
    except Food99Unavailable:
        raise HTTPException(409, "Pedido 99Food indisponível para aceite") from None


@router.get("/orders/{order_id}/receipt", response_class=HTMLResponse)
def receipt_preview(request: Request, order_id: str, tenant_id=Depends(get_request_tenant_id),
                    user=Depends(require_operator), sessions=Depends(production_sessions)):
    item = _review(_service(request, tenant_id, user, sessions), order_id)
    if item["state"] != "accepted":
        raise HTTPException(409, "Aceite ainda não confirmado")
    mode = {0: "Retirada", 1: "Entrega pela 99Food", 2: "Entrega pela loja"}[item["delivery_type"]]
    labels = {
        "real_pay_price": "Total pago pelo cliente", "items_discount": "Desconto nos itens",
        "delivery_discount": "Desconto na entrega", "coupon_discount": "Cupons",
        "shop_paid_money": "Valor a receber do entregador",
    }
    values = "".join(
        f"<li>{labels[key]}: {cents // 100},{cents % 100:02}</li>"
        for key, cents in item["amounts"].items()
    )
    lines = "".join(f'<li>{line["quantity"]} × {escape(line["name"])}</li>' for line in item["items"])
    return HTMLResponse(
        f'<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Comprovante 99Food</title>'
        f'<h1>Comprovante 99Food</h1><p>Pedido 99Food: {escape(item["order_id"])}</p>'
        f'<p>Número de conferência: {item["order_index"]}</p><p>{mode}</p><ul>{lines}</ul><ul>{values}</ul></html>',
        headers={**NO_STORE, "Content-Security-Policy": "default-src 'none'"},
    )
