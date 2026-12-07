from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Request, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc
from datetime import date, datetime, timezone
import uuid
import asyncio
import json
import logging
from typing import Any, Dict, List, Optional

from app.services.native_dispatch_reservation import NativeDispatchReservation, reserve_dispatch
from app.core.database import get_db
from app.models.order import Order
from app.models.order_item import OrderItem as OrderItemModel
from app.models.tenant import Tenant
from app.services.printing import auto_print_if_possible, get_print_settings
from app.services.orders import create_order_items, get_next_daily_order_number
from app.services.finance import maybe_create_payment_for_order
from app.services.order_outbox import enqueue_order_created, enqueue_order_status_changed
from app.services.delivery_service import sync_driver_status_by_active_orders
from app.services.loyalty import award_points_for_completed_order
from app.services.geocoding_service import geocode_address
from app.services.public_tracking import ensure_order_tracking_token, tracking_token_fingerprint
from app.deps import get_request_tenant_id, require_admin_tenant_access, require_admin_user
from app.models.admin_user import AdminUser

router = APIRouter(prefix="/api", tags=["orders"])
logger = logging.getLogger(__name__)

READY_STATUSES = {"READY", "PRONTO"}
OUT_FOR_DELIVERY_STATUSES = {"OUT_FOR_DELIVERY", "SAIU", "SAIU_PARA_ENTREGA"}
DELIVERED_STATUSES = {"DELIVERED", "ENTREGUE"}


def _resolve_order_type(order_type: Optional[str], tipo_entrega: Optional[str]) -> str:
    if order_type:
        normalized = order_type.strip().lower()
        if normalized in {"delivery", "pickup", "table"}:
            return normalized

    tipo = (tipo_entrega or "").strip().upper()
    if tipo in {"RETIRADA", "PICKUP"}:
        return "pickup"
    if tipo in {"MESA", "TABLE"}:
        return "table"
    return "delivery"


def _safe_json_load(value: Any):
    if value is None:
        return None
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return value
        try:
            return json.loads(s)
        except Exception:
            return value
    return value


def _order_to_dict(o: Order) -> Dict[str, Any]:
    customer_name = getattr(o, "customer_name", None) or getattr(o, "cliente_nome", None)
    customer_phone = getattr(o, "customer_phone", None) or getattr(o, "cliente_telefone", None)

    delivery_address = {
        "street": o.street,
        "number": o.number,
        "neighborhood": o.neighborhood,
        "complement": o.complement,
    }

    return {
        "id": o.id,
        "daily_order_number": getattr(o, "daily_order_number", None),
        "tenant_id": o.tenant_id,
        "cliente_nome": o.cliente_nome,
        "cliente_telefone": o.cliente_telefone,
        "customer_name": customer_name,
        "customer_phone": customer_phone,
        "itens": _safe_json_load(o.itens),
        "items_json": _safe_json_load(o.items_json),
        "endereco": o.endereco,
        "observacao": o.observacao,
        "tipo_entrega": o.tipo_entrega,
        "order_type": o.order_type,
        "street": o.street,
        "number": o.number,
        "complement": o.complement,
        "neighborhood": o.neighborhood,
        "city": o.city,
        "reference": o.reference,
        "delivery_address": delivery_address,
        "table_number": o.table_number,
        "command_number": o.command_number,
        "change_for": float(o.change_for) if o.change_for is not None else None,
        "channel": o.channel,
        "forma_pagamento": o.forma_pagamento,
        "valor_total": o.valor_total,
        "total_cents": o.total_cents,
        "coupon_id": o.coupon_id,
        "discount_amount": float(o.discount_amount) if o.discount_amount is not None else None,
        "status": o.status,
        "ready_at": o.ready_at.isoformat() if o.ready_at else None,
        "start_delivery_at": o.start_delivery_at.isoformat() if o.start_delivery_at else None,
        "created_at": o.created_at.isoformat() if o.created_at else None,
        "delivery_lat": float(getattr(o, "delivery_lat", None)) if getattr(o, "delivery_lat", None) is not None else None,
        "delivery_lng": float(getattr(o, "delivery_lng", None)) if getattr(o, "delivery_lng", None) is not None else None,
        "tracking_token": getattr(o, "tracking_token", None),
    }


def _delivery_orders_to_dict(db: Session, orders: List[Order], tenant_id: int) -> List[Dict[str, Any]]:
    driver_ids = {
        int(order.assigned_delivery_user_id)
        for order in orders
        if order.assigned_delivery_user_id is not None
    }
    driver_names = dict(
        db.query(AdminUser.id, AdminUser.name)
        .filter(AdminUser.tenant_id == tenant_id, AdminUser.id.in_(driver_ids))
        .all()
    ) if driver_ids else {}

    return [
        {
            **_order_to_dict(order),
            "assigned_delivery_user_id": order.assigned_delivery_user_id,
            "assigned_delivery_user_name": driver_names.get(order.assigned_delivery_user_id),
            "ifood_on_demand": bool(getattr(order, "ifood_on_demand", None)),
            "entrega99_delivery": (getattr(order, "entrega99_delivery", None) or {}).get("status"),
        }
        for order in orders
    ]


def _order_item_to_dict(item: OrderItemModel) -> Dict[str, Any]:
    return {
        "id": item.id,
        "tenant_id": item.tenant_id,
        "order_id": item.order_id,
        "menu_item_id": item.menu_item_id,
        "name": item.name,
        "quantity": item.quantity,
        "unit_price_cents": item.unit_price_cents,
        "total_price_cents": item.subtotal_cents,
        "subtotal_cents": item.subtotal_cents,
        "modifiers": item.modifiers or [],
        "production_area": item.production_area,
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }


@router.get("/orders/{tenant_id}/search")
def search_order_history(
    request: Request, tenant_id: int,
    page: int = Query(1, ge=1, le=1000000), page_size: int = Query(8, ge=1, le=100),
    order_number: str = Query("", max_length=80), customer: str = Query("", max_length=120),
    status: str = Query("", max_length=50), payment: str = Query("", max_length=80),
    delivery: str = Query("", max_length=50), created_on: date | None = None,
    db: Session = Depends(get_db), user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    from app.services.order_history import history_page
    rows, total = history_page(db, tenant_id, page=page, page_size=page_size,
        order_number=order_number, customer=customer, status=status, payment=payment,
        delivery=delivery, created_on=created_on)
    return {"items": [_order_to_dict(row) for row in rows], "total": total,
            "page": page, "page_size": page_size}


@router.get("/orders/{tenant_id}/overview")
def get_order_history_overview(
    request: Request, tenant_id: int, today: date,
    utc_offset_minutes: int = Query(0, ge=-840, le=840),
    db: Session = Depends(get_db), user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    from app.services.order_history import history_overview
    return history_overview(db, tenant_id, today=today, utc_offset_minutes=utc_offset_minutes)


@router.get("/orders/{tenant_id}")
def list_orders(
    request: Request,
    tenant_id: int,
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    orders = (
        db.query(Order)
        .filter(Order.tenant_id == tenant_id)
        .order_by(desc(Order.created_at))
        .all()
    )
    return [_order_to_dict(o) for o in orders]


class OrderItem(BaseModel):
    menu_item_id: Optional[int] = None
    nome: str
    qtd: int = Field(..., ge=1)
    preco: float = Field(..., ge=0)
    modifiers: Optional[List[Dict[str, Any]]] = None


class OrderCreate(BaseModel):
    cliente_nome: str
    cliente_telefone: str
    itens: List[OrderItem]
    endereco: str
    observacao: Optional[str] = None
    tipo_entrega: str
    order_type: Optional[str] = None
    forma_pagamento: str
    street: Optional[str] = None
    number: Optional[str] = None
    complement: Optional[str] = None
    neighborhood: Optional[str] = None
    city: Optional[str] = None
    reference: Optional[str] = None
    table_number: Optional[str] = None
    command_number: Optional[str] = None
    change_for: Optional[float] = Field(default=None, ge=0)
    channel: Optional[str] = None
    valor_total: float = Field(..., ge=0)


@router.post("/orders/{tenant_id}")
def create_order(
    tenant_id: int,
    payload: OrderCreate,
    db: Session = Depends(get_db),
    request: Request = None,
):
    if request is not None and getattr(request.state, "tenant_id", None) == tenant_id:
        request.state.service_health = ("pdv", tenant_id)

    # salva itens como JSON no banco (Order.itens é Text)
    items_structured = []
    total_cents = 0
    for item in payload.itens:
        unit_price_cents = int(round(item.preco * 100))
        modifiers = item.modifiers or []
        modifiers_total_cents = 0
        normalized_modifiers: List[Dict[str, Any]] = []
        for modifier in modifiers:
            name = str(modifier.get("name", "") or "").strip()
            price_cents = int(modifier.get("price_cents", 0) or 0)
            if name:
                normalized_modifiers.append(
                    {
                        "name": name,
                        "price_cents": price_cents,
                    }
                )
                modifiers_total_cents += price_cents

        unit_with_modifiers = unit_price_cents + modifiers_total_cents
        subtotal_cents = unit_with_modifiers * item.qtd
        total_cents += subtotal_cents
        items_structured.append(
            {
                "menu_item_id": item.menu_item_id,
                "name": item.nome,
                "quantity": item.qtd,
                "unit_price_cents": unit_price_cents,
                "modifiers": normalized_modifiers,
                "modifiers_total_cents": modifiers_total_cents,
                "subtotal_cents": subtotal_cents,
            }
        )

    itens_json = json.dumps(items_structured, ensure_ascii=False)
    itens_text_parts = []
    for item in payload.itens:
        suffix = ""
        if item.modifiers:
            names = [str(m.get("name", "") or "").strip() for m in item.modifiers if m.get("name")]
            if names:
                suffix = f" ({', '.join(names)})"
        itens_text_parts.append(f"{item.qtd}x {item.nome}{suffix}")
    itens_text = ", ".join(itens_text_parts)

    lat, lng = asyncio.run(geocode_address(payload.endereco))
    resolved_order_type = _resolve_order_type(payload.order_type, payload.tipo_entrega)
    order = Order(
        tenant_id=tenant_id,
        daily_order_number=get_next_daily_order_number(db, tenant_id),
        cliente_nome=payload.cliente_nome,
        cliente_telefone=payload.cliente_telefone,
        itens=itens_text,
        items_json=itens_json,
        endereco=payload.endereco,
        customer_lat=lat,
        customer_lng=lng,
        delivery_lat=lat,
        delivery_lng=lng,
        observacao=payload.observacao,
        tipo_entrega=payload.tipo_entrega,
        order_type=resolved_order_type,
        street=(payload.street or None),
        number=(payload.number or None),
        complement=(payload.complement or None),
        neighborhood=(payload.neighborhood or None),
        city=(payload.city or None),
        reference=(payload.reference or None),
        table_number=(payload.table_number or None),
        command_number=(payload.command_number or None),
        change_for=payload.change_for,
        channel=(payload.channel or None),
        forma_pagamento=payload.forma_pagamento,
        valor_total=total_cents,
        total_cents=total_cents,
        status="RECEBIDO",
    )
    try:
        if not order.tracking_token:
            order.tracking_token = str(uuid.uuid4())
        ensure_order_tracking_token(db, order)
        logger.info("order_tracking_created token_fingerprint=%s", tracking_token_fingerprint(order.tracking_token))
        db.add(order)
        db.flush()
        if items_structured:
            create_order_items(db, tenant_id=tenant_id, order_id=order.id, items_structured=items_structured)
        maybe_create_payment_for_order(db, order, payload.forma_pagamento)
        enqueue_order_created(db, order)
        db.commit()
        db.refresh(order)

    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Erro ao criar pedido") from exc

    try:
        print_settings = get_print_settings(tenant_id)
        tenant = db.get(Tenant, tenant_id)
        auto_print_if_possible(
            order, tenant_id, config=print_settings,
            paper_width_mm=tenant.ticket_paper_width_mm if tenant else 80,
        )
    except Exception as exc:
        print("ERRO AO GERAR/IMPRIMIR ETIQUETA:", str(exc))

    return _order_to_dict(order)


@router.get("/orders/{order_id}/items")
def list_order_items(
    request: Request,
    order_id: int,
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    order = db.query(Order).filter(Order.id == order_id, Order.tenant_id == tenant_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    items = (
        db.query(OrderItemModel)
        .filter(OrderItemModel.order_id == order_id, OrderItemModel.tenant_id == order.tenant_id)
        .order_by(OrderItemModel.id.asc())
        .all()
    )
    return [_order_item_to_dict(item) for item in items]


class StatusUpdate(BaseModel):
    status: str


@router.patch("/orders/{order_id}/status")
def update_status(
    request: Request,
    order_id: int,
    body: StatusUpdate,
    background_tasks: BackgroundTasks,
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    new_status = body.status.upper()

    order = db.query(Order).filter(Order.id == order_id, Order.tenant_id == tenant_id).with_for_update().first()
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")

    if getattr(order, "entrega99_delivery", None) and new_status != order.status:
        raise HTTPException(409, "A entrega deste pedido é atualizada pela 99Entrega.")
    if getattr(order, "ifood_on_demand", None) and new_status != order.status:
        raise HTTPException(409, "Acompanhe a entrega deste pedido pelo iFood.")

    previous_status = order.status
    if order.status == new_status:
        return {"ok": True}

    if new_status in READY_STATUSES and not getattr(order, "ready_at", None):
        order.ready_at = datetime.now(timezone.utc)
    if new_status in OUT_FOR_DELIVERY_STATUSES:
        reserve_dispatch(db, order, "own")
        if not getattr(order, "start_delivery_at", None):
            order.start_delivery_at = datetime.now(timezone.utc)

    delivery_user_id = getattr(order, "assigned_delivery_user_id", None)
    order.status = new_status

    if delivery_user_id and new_status not in OUT_FOR_DELIVERY_STATUSES:
        sync_driver_status_by_active_orders(
            db,
            tenant_id=tenant_id,
            delivery_user_id=int(delivery_user_id),
        )

    if new_status in DELIVERED_STATUSES:
        award_points_for_completed_order(db, order)

    enqueue_order_status_changed(db, order, previous_status)
    db.commit()
    db.refresh(order)

    return {"ok": True, "status": new_status}


@router.get("/orders/{tenant_id}/delivery")
def list_delivery_orders(
    request: Request,
    tenant_id: int,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    if status:
        statuses = [s.strip().upper() for s in status.split(",") if s.strip()]
    else:
        statuses = ["PRONTO", "SAIU_PARA_ENTREGA"]

    if "SAIU_PARA_ENTREGA" in statuses and "SAIU" not in statuses:
        statuses.append("SAIU")

    query = db.query(Order).filter(Order.tenant_id == tenant_id)
    if statuses:
        query = query.filter(Order.status.in_(statuses))

    orders = query.order_by(desc(Order.created_at)).all()
    return _delivery_orders_to_dict(db, orders, tenant_id)


@router.get("/delivery/orders")
def list_delivery_orders_admin(
    request: Request,
    status: Optional[str] = None,
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)

    if status:
        statuses = [s.strip().upper() for s in status.split(",") if s.strip()]
    else:
        statuses = sorted(READY_STATUSES | {"OUT_FOR_DELIVERY"})

    expanded_statuses: List[str] = []
    for current in statuses:
        if current == "READY":
            expanded_statuses.extend(sorted(READY_STATUSES))
            continue
        if current == "OUT_FOR_DELIVERY":
            expanded_statuses.extend(sorted(OUT_FOR_DELIVERY_STATUSES))
            continue
        if current == "DELIVERED":
            expanded_statuses.extend(sorted(DELIVERED_STATUSES))
            continue
        expanded_statuses.append(current)

    normalized_statuses = sorted(set(expanded_statuses))
    query = db.query(Order).filter(Order.tenant_id == tenant_id)
    if normalized_statuses:
        query = query.filter(Order.status.in_(normalized_statuses))

    orders = query.order_by(desc(Order.created_at)).all()
    result = _delivery_orders_to_dict(db, orders, tenant_id)
    if result:
        show_reference = user.active and (user.role or "").strip().lower() == "owner"
        reservations = db.query(
            NativeDispatchReservation.order_id, NativeDispatchReservation.delmatch_confirmed,
            NativeDispatchReservation.delmatch_reference,
        ).filter(
            NativeDispatchReservation.tenant_id == tenant_id,
            NativeDispatchReservation.provider == "delmatch",
            NativeDispatchReservation.order_id.in_([row["id"] for row in result]),
        ).all()
        states = {order_id: ("requested" if confirmed else "pending", reference)
                  for order_id, confirmed, reference in reservations}
        for row in result:
            if row["id"] in states:
                row["dispatch_reserved"] = True
                if show_reference:
                    row["delmatch_dispatch"], row["delmatch_reference"] = states[row["id"]]
    return result


def _get_order_for_tenant(db: Session, order_id: int, tenant_id: int) -> Order:
    order = db.query(Order).filter(Order.id == order_id, Order.tenant_id == tenant_id).with_for_update().first()
    if not order:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    return order


@router.patch("/orders/{order_id}/start-delivery")
def start_delivery_order(
    request: Request,
    order_id: int,
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    order = db.query(Order).filter(Order.id == order_id, Order.tenant_id == tenant_id).with_for_update().first()
    if not order:
        raise HTTPException(404, "Pedido não encontrado")

    if getattr(order, "entrega99_delivery", None):
        raise HTTPException(409, "A entrega deste pedido foi encaminhada à 99Entrega.")

    if getattr(order, "ifood_on_demand", None):
        raise HTTPException(409, "A entrega deste pedido foi encaminhada ao iFood.")

    current_status = (order.status or "").upper()
    if current_status in DELIVERED_STATUSES:
        raise HTTPException(status_code=409, detail="Pedido já foi entregue")
    if current_status in OUT_FOR_DELIVERY_STATUSES:
        return {"ok": True, "status": "OUT_FOR_DELIVERY"}
    if current_status not in READY_STATUSES:
        raise HTTPException(status_code=409, detail="Pedido ainda não está pronto para entrega")

    reserve_dispatch(db, order, "own")
    previous_status = order.status
    if not getattr(order, "start_delivery_at", None):
        order.start_delivery_at = datetime.now(timezone.utc)
    order.status = "OUT_FOR_DELIVERY"
    enqueue_order_status_changed(db, order, previous_status)
    db.commit()
    db.refresh(order)

    return {"ok": True, "status": order.status}


@router.patch("/orders/{order_id}/complete-delivery")
def complete_delivery_order(
    request: Request,
    order_id: int,
    tenant_id: int = Depends(get_request_tenant_id),
    db: Session = Depends(get_db),
    user: AdminUser = Depends(require_admin_user),
):
    require_admin_tenant_access(request=request, tenant_id=tenant_id, user=user)
    order = _get_order_for_tenant(db=db, order_id=order_id, tenant_id=tenant_id)

    if getattr(order, "entrega99_delivery", None):
        raise HTTPException(409, "A entrega deste pedido é atualizada pela 99Entrega.")

    current_status = (order.status or "").upper()
    if current_status in DELIVERED_STATUSES:
        return {"ok": True, "status": "DELIVERED"}
    if current_status not in OUT_FOR_DELIVERY_STATUSES:
        raise HTTPException(status_code=409, detail="Pedido ainda não saiu para entrega")

    previous_status = order.status
    order.status = "DELIVERED"
    enqueue_order_status_changed(db, order, previous_status)
    db.commit()
    db.refresh(order)

    return {"ok": True, "status": order.status}
