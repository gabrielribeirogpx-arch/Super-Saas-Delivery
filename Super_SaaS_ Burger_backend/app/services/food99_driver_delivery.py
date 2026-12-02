import os
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.food99_driver_delivery import Food99DriverDelivery
from app.models.food99_test_order import Food99TestOrder
from app.models.tenant import Tenant

# iFood uses negative IDs backed by a signed 32-bit column. This range is
# disjoint and remains exact in clients that represent numbers as doubles.
DRIVER_ID_OFFSET = 2**32
_WORKFLOW = {"ready": "DRIVER_ASSIGNED", "out_for_delivery": "OUT_FOR_DELIVERY", "delivered": "DELIVERED"}


def _serialize(job, card):
    workflow = "READY_FOR_DELIVERY" if job.driver_id is None else _WORKFLOW[card["status"]]
    return {
        "id": -(DRIVER_ID_OFFSET + job.id),
        "source": "99food",
        "display_id": str(card.get("daily_order_number") or job.order_id),
        "daily_order_number": card.get("daily_order_number") or job.id,
        "status": workflow,
        "raw_status": workflow,
        "customer_name": "Pedido de teste 99Food",
        "address": card.get("delivery_address") or "",
        "notes": card.get("observacao"),
        "order_type": "delivery",
        "total_cents": card.get("total_cents") or 0,
        "destination_lat": card.get("destination_lat"),
        "destination_lng": card.get("destination_lng"),
        "created_at": card.get("created_at"),
    }


def driver_food99_state(db, driver):
    slug = os.getenv("FOOD99_TEST_TENANT_SLUG")
    if not slug or db.scalar(select(Tenant.slug).where(Tenant.id == driver.tenant_id)) != slug:
        return [], [], 0
    jobs = db.execute(select(Food99DriverDelivery, Food99TestOrder.card).join(
        Food99TestOrder,
        (Food99TestOrder.tenant_id == Food99DriverDelivery.tenant_id)
        & (Food99TestOrder.order_id == Food99DriverDelivery.order_id),
    ).where(
        Food99DriverDelivery.tenant_id == driver.tenant_id,
        ((Food99DriverDelivery.driver_id == driver.id) | (
            Food99DriverDelivery.driver_id.is_(None) & (Food99TestOrder.card["status"].as_string() == "ready")
        )),
        Food99TestOrder.card["delivery_type"].as_integer() == 2,
        Food99TestOrder.card["status"].as_string().in_(["ready", "out_for_delivery"]),
    ).order_by(Food99DriverDelivery.id)).all()
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    completed = db.scalar(select(func.count()).select_from(Food99DriverDelivery).where(
        Food99DriverDelivery.tenant_id == driver.tenant_id,
        Food99DriverDelivery.driver_id == driver.id,
        Food99DriverDelivery.completed_at >= today,
    ))
    available, assigned = [], []
    for job, card in jobs:
        (available if job.driver_id is None else assigned).append(_serialize(job, card))
    return available, assigned, int(completed or 0)


def _load(db, driver, delivery_id, *, lock=False, allow_available=False):
    job = db.scalar(select(Food99DriverDelivery).where(
        Food99DriverDelivery.id == -delivery_id - DRIVER_ID_OFFSET,
        Food99DriverDelivery.tenant_id == driver.tenant_id,
    ))
    if job is None:
        raise HTTPException(404, "Entrega não encontrada")
    order = db.get(Food99TestOrder, (driver.tenant_id, job.order_id), with_for_update=lock)
    if lock:
        db.refresh(job)
    card = order.card if order else None
    if not card or card.get("delivery_type") != 2 or card.get("status") not in _WORKFLOW:
        raise HTTPException(404, "Entrega não encontrada")
    available = allow_available and job.driver_id is None and card["status"] == "ready"
    if job.driver_id != driver.id and not available:
        raise HTTPException(404, "Entrega não encontrada")
    return job, card


def get_driver_food99_delivery(db, driver, delivery_id):
    job, card = _load(db, driver, delivery_id, allow_available=True)
    return _serialize(job, card)


def accept_food99_delivery(db, driver, delivery_id):
    job, card = _load(db, driver, delivery_id, lock=True, allow_available=True)
    if card["status"] != "ready":
        raise HTTPException(409, "A entrega já avançou")
    if job.driver_id is None:
        job.driver_id = driver.id
        db.commit()
    return {"ok": True, "order_id": delivery_id, "status": "DRIVER_ASSIGNED"}


def act_on_food99_delivery(db, driver, delivery_id, target, *, transition):
    job, _ = _load(db, driver, delivery_id, lock=True)
    result = transition(db, driver.tenant_id, job.order_id, target=target)
    return {"ok": True, "order_id": delivery_id, "status": _WORKFLOW[result["status"]]}


def record_food99_driver_location(db, driver, delivery_id, lat, lng):
    job, card = _load(db, driver, delivery_id, lock=True)
    if card["status"] != "out_for_delivery":
        raise HTTPException(409, "A entrega precisa estar em andamento")
    job.last_location = {"latitude": lat, "longitude": lng, "recorded_at": datetime.now(timezone.utc).isoformat()}
    db.commit()
    return {"success": True, "order_id": delivery_id}
