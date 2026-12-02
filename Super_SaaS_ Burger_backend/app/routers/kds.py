from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal

import httpx
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.production import normalize_production_area
from app.deps import get_request_tenant_id, get_current_admin_user_ui, require_admin_tenant_access, require_admin_user
from app.models.admin_user import AdminUser
from app.models.food99_driver_delivery import Food99DriverDelivery
from app.models.food99_test_order import Food99TestOrder
from app.models.menu_item import MenuItem
from app.models.modifier_group import ModifierGroup
from app.models.modifier_option import ModifierOption
from app.models.order import Order
from app.models.order_item import OrderItem
from app.models.tenant import Tenant
from app.services.admin_audit import log_admin_action
from app.services.food99_orders import API_ROOT, MAX_ID, Food99Error, cancel_order, confirm_order, deliver_order, delivery_details, fetch_order, ready_order
from app.services.order_outbox import enqueue_order_status_changed

router = APIRouter(tags=["kds"])

KDS_VISIBLE_STATUSES = {"pending", "preparing", "recebido", "em_preparo", "preparo", "pronto", "ready"}

def _normalize_area(area: str) -> str:
    try:
        return normalize_production_area(area)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _parse_ready_areas(value: str | None) -> List[str]:
    if not value:
        return []
    try:
        data = json.loads(value)
        if isinstance(data, list):
            return [str(item).strip().upper() for item in data if str(item).strip()]
    except Exception:
        return []
    return []


def _dump_ready_areas(areas: List[str]) -> str:
    normalized = []
    seen = set()
    for area in areas:
        area = str(area).strip().upper()
        if not area or area in seen:
            continue
        normalized.append(area)
        seen.add(area)
    return json.dumps(normalized, ensure_ascii=False)


def _parse_item_modifiers(raw_modifiers: Any) -> List[Dict[str, Any]]:
    if not raw_modifiers:
        return []
    if isinstance(raw_modifiers, list):
        data = raw_modifiers
    else:
        try:
            data = json.loads(raw_modifiers)
        except Exception:
            return []
    if not isinstance(data, list):
        return []
    return [entry for entry in data if isinstance(entry, dict)]


def _resolve_order_item(
    item: OrderItem,
    product_name_by_id: Dict[int, str],
    modifier_group_by_id: Dict[int, str],
    modifier_option_by_id: Dict[int, str],
) -> Dict[str, Any]:
    raw_modifiers = _parse_item_modifiers((item.modifiers or []) or item.modifiers_json)
    modifiers: List[Dict[str, str]] = []
    for modifier in raw_modifiers:
        group_id = modifier.get("group_id")
        option_id = modifier.get("option_id")
        group_name = str(
            modifier_group_by_id.get(group_id)
            or modifier.get("group_name", "")
            or ""
        ).strip()
        option_name = str(
            modifier_option_by_id.get(option_id)
            or modifier.get("option_name", modifier.get("name", ""))
            or ""
        ).strip()
        if not option_name:
            continue
        modifiers.append(
            {
                "group_name": group_name,
                "option_name": option_name,
            }
        )

    item_name = str(product_name_by_id.get(item.menu_item_id) or item.name or "").strip()
    return {
        "id": item.id,
        "item_name": item_name,
        "quantity": item.quantity,
        **({"note": item.note} if item.note else {}),
        "modifiers": modifiers,
        "production_area": item.production_area,
    }


def _normalize_status(status: str | None) -> str:
    value = (status or "").strip().lower()
    if value in {"recebido", "pending"}:
        return "pending"
    if value in {"em_preparo", "preparo", "preparing"}:
        return "preparing"
    return (status or "").strip()


@router.get("/api/kds/orders")
def list_kds_orders(
    request: Request,
    tenant_id: int = Depends(get_request_tenant_id),
    area: str = Query("COZINHA"),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    area = _normalize_area(area)

    orders = (
        db.query(Order)
        .filter(
            Order.tenant_id == tenant_id,
            func.lower(Order.status).in_(KDS_VISIBLE_STATUSES),
            select(OrderItem.id).where(
                OrderItem.order_id == Order.id,
                OrderItem.tenant_id == Order.tenant_id,
                OrderItem.production_area == area,
            ).exists(),
        )
        .order_by(Order.created_at.asc(), Order.id.asc())
        .all()
    )

    test_cards = []
    if area == "COZINHA":
        test_cards = list(db.scalars(select(Food99TestOrder.card).where(
            Food99TestOrder.tenant_id == tenant_id,
            Food99TestOrder.card.is_not(None),
            Food99TestOrder.card["status"].as_string().in_(["pending", "preparing", "ready"]),
        )).all())
    if not orders:
        return test_cards

    order_ids = [order.id for order in orders]
    items = (
        db.query(OrderItem)
        .filter(
            OrderItem.tenant_id == tenant_id,
            OrderItem.order_id.in_(order_ids),
            OrderItem.production_area == area,
        )
        .order_by(OrderItem.id.asc())
        .all()
    )

    items_by_order: Dict[int, List[OrderItem]] = {}
    menu_item_ids: set[int] = set()
    modifier_group_ids: set[int] = set()
    modifier_option_ids: set[int] = set()
    for item in items:
        items_by_order.setdefault(item.order_id, []).append(item)
        if item.menu_item_id:
            menu_item_ids.add(item.menu_item_id)
        for modifier in _parse_item_modifiers((item.modifiers or []) or item.modifiers_json):
            group_id = modifier.get("group_id")
            option_id = modifier.get("option_id")
            if isinstance(group_id, int):
                modifier_group_ids.add(group_id)
            if isinstance(option_id, int):
                modifier_option_ids.add(option_id)

    product_name_by_id: Dict[int, str] = {}
    if menu_item_ids:
        product_name_by_id = {
            row.id: row.name
            for row in db.query(MenuItem.id, MenuItem.name)
            .filter(MenuItem.tenant_id == tenant_id, MenuItem.id.in_(menu_item_ids))
            .all()
        }

    modifier_group_by_id: Dict[int, str] = {}
    if modifier_group_ids:
        modifier_group_by_id = {
            row.id: row.name
            for row in db.query(ModifierGroup.id, ModifierGroup.name)
            .filter(ModifierGroup.tenant_id == tenant_id, ModifierGroup.id.in_(modifier_group_ids))
            .all()
        }

    modifier_option_by_id: Dict[int, str] = {}
    if modifier_option_ids:
        modifier_option_by_id = {
            row.id: row.name
            for row in db.query(ModifierOption.id, ModifierOption.name)
            .filter(ModifierOption.id.in_(modifier_option_ids))
            .all()
        }

    response = []
    for order in orders:
        ready_areas = _parse_ready_areas(order.production_ready_areas_json)
        resolved_items = [
            _resolve_order_item(
                item,
                product_name_by_id=product_name_by_id,
                modifier_group_by_id=modifier_group_by_id,
                modifier_option_by_id=modifier_option_by_id,
            )
            for item in items_by_order.get(order.id, [])
        ]
        response.append(
            {
                "id": order.id,
                "daily_order_number": order.daily_order_number,
                "tenant_id": order.tenant_id,
                "total": round(float((order.total_cents or order.valor_total or 0) / 100), 2),
                "total_cents": int(order.total_cents or order.valor_total or 0),
                "status": _normalize_status(order.status),
                "created_at": order.created_at.isoformat() if order.created_at else None,
                "cliente_nome": order.cliente_nome,
                "cliente_telefone": order.cliente_telefone,
                "tipo_entrega": order.tipo_entrega,
                "order_type": order.order_type,
                "payment_method": order.payment_method or order.forma_pagamento,
                "payment_change_for": (
                    order.payment_change_for if order.payment_change_for is not None else order.change_for
                ),
                "street": order.street,
                "number": order.number,
                "complement": order.complement,
                "neighborhood": order.neighborhood,
                "city": order.city,
                "reference": order.reference,
                "address": {
                    "street": order.street,
                    "number": order.number,
                    "neighborhood": order.neighborhood,
                    "city": order.city,
                    "reference": order.reference,
                },
                "observacao": order.observacao,
                "resolved_items": resolved_items,
                "itens": [
                    {
                        "id": item["id"],
                        "name": item["item_name"],
                        "quantity": item["quantity"],
                        **({"note": item["note"]} if item.get("note") else {}),
                        "modifiers": [
                            {
                                "name": modifier["option_name"],
                                "group_name": modifier["group_name"],
                                "option_name": modifier["option_name"],
                            }
                            for modifier in item["modifiers"]
                        ],
                        "production_area": item["production_area"],
                    }
                    for item in resolved_items
                ],
                "ready_areas": ready_areas,
            }
        )

    return response + test_cards


@router.post("/api/kds/99food/orders/{order_id}/accept")
def accept_food99_kds_order(
    request: Request,
    order_id: str,
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    return _advance_food99_order(request, order_id, tenant_id, db, user, target="preparing")


@router.post("/api/kds/99food/orders/{order_id}/ready")
def ready_food99_kds_order(
    request: Request,
    order_id: str,
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    return _advance_food99_order(request, order_id, tenant_id, db, user, target="ready")


@router.get("/api/delivery/99food/orders")
def list_food99_delivery_orders(
    request: Request,
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    rows = db.execute(select(Food99TestOrder.card, AdminUser.name).outerjoin(
        Food99DriverDelivery,
        (Food99DriverDelivery.tenant_id == Food99TestOrder.tenant_id)
        & (Food99DriverDelivery.order_id == Food99TestOrder.order_id),
    ).outerjoin(AdminUser, AdminUser.id == Food99DriverDelivery.driver_id).where(
        Food99TestOrder.tenant_id == tenant_id,
        Food99TestOrder.card["status"].as_string().in_(["ready", "out_for_delivery", "delivered"]),
    ))
    return [{
        **{key: card.get(key) for key in (
            "food99_order_id", "daily_order_number", "status", "delivery_type", "delivery_address", "created_at",
        )},
        "driver_name": driver_name,
    } for card, driver_name in rows]


class Food99DriverAssignment(BaseModel):
    driver_id: int


@router.patch("/api/delivery/99food/orders/{order_id}/driver")
def assign_food99_driver(
    request: Request,
    order_id: str,
    assignment: Food99DriverAssignment,
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    if user.role.lower() not in {"admin", "owner", "operator", "cashier"}:
        raise HTTPException(403, "Sem permissão para atribuir entregas")
    order = _load_food99_order(db, tenant_id, order_id)
    if order.card.get("delivery_type") != 2 or order.card.get("status") not in {"ready", "out_for_delivery"}:
        raise HTTPException(409, "A atribuição exige uma entrega própria ativa")
    driver = db.scalar(select(AdminUser).where(
        AdminUser.id == assignment.driver_id, AdminUser.tenant_id == tenant_id,
        func.upper(AdminUser.role) == "DELIVERY", AdminUser.active.is_(True),
    ))
    if driver is None:
        raise HTTPException(404, "Entregador indisponível")
    job = db.scalar(select(Food99DriverDelivery).where(
        Food99DriverDelivery.tenant_id == tenant_id, Food99DriverDelivery.order_id == order_id,
    ))
    if job is None:
        db.add(Food99DriverDelivery(tenant_id=tenant_id, order_id=order_id, driver_id=driver.id))
    else:
        if job.driver_id != driver.id:
            job.driver_id = driver.id
            job.last_location = None
    db.commit()
    return {"driver_name": driver.name}


@router.post("/api/delivery/99food/orders/{order_id}/{action}")
def update_food99_delivery_order(
    request: Request,
    order_id: str,
    action: Literal["check", "dispatch", "delivered"],
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    target = {"check": "delivery_check", "dispatch": "out_for_delivery", "delivered": "delivered"}[action]
    return _advance_food99_order(request, order_id, tenant_id, db, user, target=target)


class Food99Cancellation(BaseModel):
    reason_id: Literal[1010, 1020, 1030, 1040, 1050, 1060, 1080]


@router.post("/api/kds/99food/orders/{order_id}/cancel")
def cancel_food99_kds_order(
    request: Request,
    order_id: str,
    cancellation: Food99Cancellation,
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    return _advance_food99_order(
        request, order_id, tenant_id, db, user, target="cancelled", reason_id=cancellation.reason_id,
    )


def _advance_food99_order(request, order_id, tenant_id, db, user, *, target, reason_id=None):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    return transition_food99_order(db, tenant_id, order_id, target=target, reason_id=reason_id)


def _load_food99_order(db, tenant_id, order_id):
    if not re.fullmatch(r"[1-9][0-9]{0,18}", order_id) or int(order_id) > MAX_ID:
        raise HTTPException(404, "Pedido 99Food não encontrado")

    test_tenant_slug = os.getenv("FOOD99_TEST_TENANT_SLUG")
    tenant = db.get(Tenant, tenant_id)
    if not test_tenant_slug or tenant is None or tenant.slug != test_tenant_slug:
        raise HTTPException(404, "Pedido 99Food não encontrado")

    test_order = db.scalar(select(Food99TestOrder).where(
        Food99TestOrder.tenant_id == tenant_id,
        Food99TestOrder.order_id == order_id,
    ).with_for_update())
    if test_order is None or test_order.card is None:
        raise HTTPException(404, "Pedido 99Food indisponível")
    return test_order


def transition_food99_order(db, tenant_id, order_id, *, target, reason_id=None):
    test_order = _load_food99_order(db, tenant_id, order_id)
    current = test_order.card["status"]
    if current == target or (current in {"ready", "out_for_delivery", "delivered"} and target == "preparing"):
        return {"status": current}
    if current == "cancelled" or (target == "cancelled" and current not in {"pending", "preparing", "ready"}):
        raise HTTPException(409, "O pedido está fora da etapa de cancelamento no KDS")
    if target in {"delivery_check", "out_for_delivery"} and current != "ready":
        raise HTTPException(409, "Marque o pedido como pronto antes de iniciar a entrega")
    if target == "delivered" and current != "out_for_delivery":
        raise HTTPException(409, "Registre a saída antes de confirmar a entrega")
    if target == "ready" and current in {"out_for_delivery", "delivered"}:
        return {"status": current}
    if target == "ready" and current != "preparing":
        raise HTTPException(409, "Aceite o pedido 99Food antes de marcar como pronto")

    app_id = os.getenv("FOOD99_TEST_APP_ID")
    secret = os.getenv("FOOD99_TEST_APP_SECRET")
    app_shop_id = os.getenv("FOOD99_TEST_APP_SHOP_ID")
    shop_id = os.getenv("FOOD99_TEST_SHOP_ID")
    if not all((app_id, secret, app_shop_id, shop_id)):
        raise HTTPException(503, "A loja de teste da 99Food ainda precisa ser configurada")

    try:
        with httpx.Client(base_url=API_ROOT, timeout=4) as client:
            details = fetch_order(client, app_id, secret, app_shop_id, shop_id, order_id)
            if details.get("cancel_time") or details.get("complete_time"):
                if details.get("cancel_time"):
                    test_order.card = None
                else:
                    test_order.card = {
                        **test_order.card, **delivery_details(details), "status": "delivered", "delivery_address": None, "destination_lat": None, "destination_lng": None,
                    }
                db.commit()
                if target == "cancelled" and details.get("cancel_time"):
                    return {"status": "cancelled"}
                if target == "delivered" and not details.get("cancel_time"):
                    return {"status": "delivered"}
                raise HTTPException(409, "O pedido já foi encerrado na 99Food")
            if target == "delivery_check" and details.get("delivery_type") not in (1, 2):
                raise Food99Error("A 99Food ainda não informou quem fará a entrega")
            if target in {"out_for_delivery", "delivered"} and details.get("delivery_type") != 2:
                raise HTTPException(409, "Esta ação é exclusiva para entrega própria da loja")
            if target == "cancelled":
                cancel_order(client, app_id, secret, app_shop_id, order_id, reason_id)
            elif target == "delivered":
                deliver_order(client, app_id, secret, app_shop_id, order_id)
            elif target == "ready":
                ready_order(client, app_id, secret, app_shop_id, order_id)
            elif target == "preparing" and not details.get("shop_confirm_time"):
                confirm_order(client, app_id, secret, app_shop_id, order_id)
    except Food99Error as exc:
        action = {
            "cancelled": "cancelar o pedido",
            "ready": "marcar o pedido como pronto",
            "preparing": "aceitar o pedido",
            "delivery_check": "consultar a modalidade",
            "out_for_delivery": "registrar a saída",
            "delivered": "confirmar a entrega",
        }[target]
        raise HTTPException(502, f"Não foi possível {action}. {exc}") from None

    status = current if target == "delivery_check" else target
    test_order.card = {**test_order.card, **delivery_details(details), "status": status}
    if target in {"cancelled", "delivered"}:
        test_order.card = {**test_order.card, "delivery_address": None, "destination_lat": None, "destination_lng": None}
    if target == "delivered":
        assignment = db.scalar(select(Food99DriverDelivery).where(
            Food99DriverDelivery.tenant_id == tenant_id, Food99DriverDelivery.order_id == order_id,
        ))
        if assignment is not None:
            assignment.completed_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": status}


@router.post("/api/kds/orders/{order_id}/start")
def start_kds_order(
    request: Request,
    order_id: int,
    tenant_id: int = Depends(get_request_tenant_id),
    area: str = Query("COZINHA"),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    area = _normalize_area(area)

    order = db.query(Order).filter(Order.id == order_id, Order.tenant_id == tenant_id).with_for_update().first()
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")

    has_area_items = (
        db.query(OrderItem.id)
        .filter(
            OrderItem.order_id == order_id,
            OrderItem.tenant_id == tenant_id,
            OrderItem.production_area == area,
        )
        .first()
    )
    if not has_area_items:
        raise HTTPException(status_code=400, detail="Pedido não possui itens desta área")

    current_status = _normalize_status(order.status)
    if current_status in {"PRONTO", "ENTREGUE", "SAIU", "SAIU_PARA_ENTREGA"}:
        raise HTTPException(status_code=409, detail="Pedido já finalizado")

    if current_status == "pending":
        order.status = "preparing"

    db.add(order)
    log_admin_action(
        db,
        tenant_id=tenant_id,
        user_id=user.id,
        action="kds.start",
        entity_type="order",
        entity_id=order_id,
        meta={"area": area, "from_status": current_status, "to_status": order.status},
    )
    enqueue_order_status_changed(db, order, current_status)
    db.commit()
    db.refresh(order)


    return {"ok": True, "status": _normalize_status(order.status)}


@router.post("/api/kds/orders/{order_id}/ready")
def ready_kds_order(
    request: Request,
    order_id: int,
    tenant_id: int = Depends(get_request_tenant_id),
    area: str = Query("COZINHA"),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    area = _normalize_area(area)

    order = db.query(Order).filter(Order.id == order_id, Order.tenant_id == tenant_id).with_for_update().first()
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")

    has_area_items = (
        db.query(OrderItem.id)
        .filter(
            OrderItem.order_id == order_id,
            OrderItem.tenant_id == tenant_id,
            OrderItem.production_area == area,
        )
        .first()
    )
    if not has_area_items:
        raise HTTPException(status_code=400, detail="Pedido não possui itens desta área")

    current_status = _normalize_status(order.status)
    if current_status in {"ENTREGUE", "SAIU", "SAIU_PARA_ENTREGA"}:
        raise HTTPException(status_code=409, detail="Pedido já saiu da cozinha")

    ready_areas = _parse_ready_areas(order.production_ready_areas_json)
    if area not in ready_areas:
        ready_areas.append(area)

    required_areas = (
        db.query(OrderItem.production_area)
        .filter(OrderItem.order_id == order_id, OrderItem.tenant_id == tenant_id)
        .distinct()
        .all()
    )
    required_set = {row.production_area for row in required_areas if row.production_area}

    all_ready = required_set.issubset(set(ready_areas)) if required_set else False

    if all_ready:
        order.status = "PRONTO"
        if not order.ready_at:
            order.ready_at = datetime.now(timezone.utc)
    elif current_status == "pending":
        order.status = "preparing"

    order.production_ready_areas_json = _dump_ready_areas(ready_areas)

    db.add(order)
    log_admin_action(
        db,
        tenant_id=tenant_id,
        user_id=user.id,
        action="kds.ready",
        entity_type="order",
        entity_id=order_id,
        meta={
            "area": area,
            "from_status": current_status,
            "to_status": order.status,
            "ready_areas": ready_areas,
            "required_areas": sorted(required_set),
        },
    )
    enqueue_order_status_changed(db, order, current_status)
    db.commit()
    db.refresh(order)


    return {
        "ok": True,
        "status": _normalize_status(order.status),
        "ready_areas": ready_areas,
        "required_areas": sorted(required_set),
    }


@router.get("/kds/{tenant_id}", response_class=HTMLResponse)
def kds_page(
    tenant_id: int,
    area: str = Query("COZINHA"),
    _user: AdminUser = Depends(get_current_admin_user_ui),
):
    area = _normalize_area(area)
    html = f"""
<!doctype html>
<html lang=\"pt-br\">
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width,initial-scale=1\" />
  <title>KDS • {area} (Tenant {tenant_id})</title>
  <style>
    :root {{
      --bg: #0b0f14;
      --panel: #111827;
      --card: #1f2937;
      --text: #f8fafc;
      --muted: #94a3b8;
      --border: rgba(148,163,184,0.2);
      --accent: #f97316;
      --ok: #22c55e;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: "Inter", system-ui, -apple-system, sans-serif;
    }}
    header {{
      padding: 18px 22px;
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}
    .title {{
      display: flex;
      flex-direction: column;
      gap: 4px;
    }}
    .title h1 {{
      margin: 0;
      font-size: 22px;
      letter-spacing: .4px;
    }}
    .title span {{
      color: var(--muted);
      font-size: 13px;
    }}
    .pill {{
      padding: 6px 12px;
      border-radius: 999px;
      background: rgba(148,163,184,0.12);
      border: 1px solid var(--border);
      font-size: 12px;
      color: var(--muted);
    }}
    main {{
      padding: 18px;
    }}
    .board {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 16px;
      min-height: calc(100vh - 120px);
    }}
    .column {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 14px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .column h2 {{
      margin: 0;
      font-size: 16px;
      letter-spacing: .5px;
      color: var(--muted);
      display: flex;
      justify-content: space-between;
      align-items: center;
    }}
    .count {{
      background: rgba(148,163,184,0.1);
      border: 1px solid var(--border);
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 12px;
      color: var(--muted);
    }}
    .card {{
      background: var(--card);
      border-radius: 16px;
      padding: 16px;
      border: 1px solid rgba(255,255,255,0.05);
      box-shadow: 0 10px 24px rgba(0,0,0,0.35);
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}
    .card strong {{
      font-size: 18px;
    }}
    .meta {{
      display: flex;
      justify-content: space-between;
      color: var(--muted);
      font-size: 12px;
    }}
    .items {{
      font-size: 15px;
      line-height: 1.4;
      white-space: pre-wrap;
    }}
    .obs {{
      background: rgba(248,113,113,0.15);
      border: 1px solid rgba(248,113,113,0.3);
      padding: 8px 10px;
      border-radius: 12px;
      font-size: 13px;
    }}
    .actions {{
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }}
    button {{
      border: none;
      border-radius: 12px;
      padding: 10px 14px;
      font-size: 14px;
      cursor: pointer;
      background: rgba(148,163,184,0.16);
      color: var(--text);
    }}
    button.primary {{
      background: rgba(249,115,22,0.25);
      border: 1px solid rgba(249,115,22,0.45);
    }}
    button.ok {{
      background: rgba(34,197,94,0.25);
      border: 1px solid rgba(34,197,94,0.45);
    }}
    @media (max-width: 920px) {{
      .board {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
<header>
  <div class=\"title\">
    <h1>KDS • {area}</h1>
    <span>Tenant {tenant_id} • Atualização automática a cada 5s</span>
  </div>
  <div class=\"pill\" id=\"status-pill\">Sincronizando…</div>
</header>

<main>
  <div class=\"board\">
    <section class=\"column\">
      <h2>Recebidos <span class=\"count\" id=\"count-recebido\">0</span></h2>
      <div id=\"list-recebido\"></div>
    </section>
    <section class=\"column\">
      <h2>Em preparo <span class=\"count\" id=\"count-preparo\">0</span></h2>
      <div id=\"list-preparo\"></div>
    </section>
  </div>
</main>

<script>
const TENANT_ID = {tenant_id};
const AREA = "{area}";

function formatTime(iso) {{
  if (!iso) return "";
  try {{
    const d = new Date(iso);
    return d.toLocaleTimeString([], {{hour: '2-digit', minute: '2-digit'}});
  }} catch (e) {{
    return "";
  }}
}}

function escapeText(value) {{
  const node = document.createElement("span");
  node.textContent = value;
  return node.innerHTML;
}}

function formatItems(items) {{
  if (!items || !items.length) return "";
  return items.map(item => {{
    const mods = (item.modifiers || []).map(m => m.name).filter(Boolean);
    const suffix = mods.length ? ` (${mods.join(', ')})` : "";
    const note = (item.note || "").trim();
    return `${{item.quantity}}x ${{item.name}}${{suffix}}${{note ? "\\n  Obs. do item: " + note : ""}}`;
  }}).join("\\n");
}}

function renderCard(order, mode) {{
  const itemsText = formatItems(order.itens);
  const observacao = (order.observacao || "").trim();
  const showObs = observacao && observacao.toLowerCase() !== "sem observações" && observacao.toLowerCase() !== "sem observacoes";
  return `
    <div class=\"card\">
      <div class=\"meta\">
        <span><strong>#${{order.id}}</strong> • ${{formatTime(order.created_at)}} • ${{order.tipo_entrega || ''}}</span>
        <span>${{order.cliente_nome || 'Cliente'}}${{order.cliente_telefone ? ` • ${{order.cliente_telefone}}` : ''}}</span>
      </div>
      <div class=\"items\">${{escapeText(itemsText || 'Sem itens na área')}} </div>
      ${{showObs ? `<div class=\"obs\">⚠ ${{escapeText(observacao)}}</div>` : ''}}
      <div class=\"actions\">
        ${{mode === 'recebido' ? `<button class=\"primary\" onclick=\"startOrder(${{order.id}})\">Iniciar</button>` : ''}}
        <button class=\"ok\" onclick=\"readyOrder(${{order.id}})\">Pronto</button>
      </div>
    </div>
  `;
}}

function setStatus(text) {{
  const pill = document.getElementById('status-pill');
  pill.textContent = text;
}}

async function loadOrders() {{
  try {{
    const res = await fetch(`/api/kds/orders?tenant_id=${{TENANT_ID}}&area=${{AREA}}`);
    if (!res.ok) {{
      setStatus('Erro ao carregar pedidos');
      return;
    }}
    const data = await res.json();
    const recebido = data.filter(o => o.status === 'pending');
    const preparo = data.filter(o => o.status === 'preparing');

    document.getElementById('list-recebido').innerHTML = recebido.map(o => renderCard(o, 'recebido')).join('');
    document.getElementById('list-preparo').innerHTML = preparo.map(o => renderCard(o, 'preparo')).join('');

    document.getElementById('count-recebido').textContent = recebido.length;
    document.getElementById('count-preparo').textContent = preparo.length;

    setStatus(`Atualizado • ${{new Date().toLocaleTimeString([], {{hour: '2-digit', minute: '2-digit'}})}}`);
  }} catch (e) {{
    setStatus('Sem conexão');
  }}
}}

async function startOrder(orderId) {{
  try {{
    const res = await fetch(`/api/kds/orders/${{orderId}}/start?tenant_id=${{TENANT_ID}}&area=${{AREA}}`, {{ method: 'POST' }});
    if (!res.ok) {{
      const text = await res.text();
      alert(text || 'Erro ao iniciar');
    }}
  }} catch (e) {{
    alert('Falha na rede ao iniciar');
  }}
  await loadOrders();
}}

async function readyOrder(orderId) {{
  try {{
    const res = await fetch(`/api/kds/orders/${{orderId}}/ready?tenant_id=${{TENANT_ID}}&area=${{AREA}}`, {{ method: 'POST' }});
    if (!res.ok) {{
      const text = await res.text();
      alert(text || 'Erro ao finalizar');
    }}
  }} catch (e) {{
    alert('Falha na rede ao finalizar');
  }}
  await loadOrders();
}}

loadOrders();
setInterval(loadOrders, 5000);
</script>
</body>
</html>
"""
    return HTMLResponse(html)


@router.get("/painel/{tenant_id}", response_class=HTMLResponse)
def kds_legacy_page(tenant_id: int, area: str = Query("COZINHA")):
    html = (
        f"<html><head><meta http-equiv=\"refresh\" content=\"0; url=/kds/{tenant_id}?area={area}\" /></head>"
        "<body>Redirecionando…</body></html>"
    )
    return HTMLResponse(html)
