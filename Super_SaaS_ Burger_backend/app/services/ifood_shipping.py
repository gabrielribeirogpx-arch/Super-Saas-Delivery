from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.ifood_event import IFoodEvent
from app.models.ifood_order import IFoodOrder
from app.models.order import Order

SHIPPING_EVENTS = {
    "REQUEST_DRIVER", "REQUEST_DRIVER_SUCCESS", "REQUEST_DRIVER_FAILED",
    "DELIVERY_CANCELLATION_REQUEST_ACCEPTED", "ASSIGN_DRIVER",
}


def shipping_event():
    return select(IFoodEvent.code).where(
        IFoodEvent.tenant_id == IFoodOrder.tenant_id,
        IFoodEvent.merchant_id == IFoodOrder.merchant_id,
        IFoodEvent.order_id == IFoodOrder.order_id,
        IFoodEvent.occurred_at >= IFoodOrder.shipping_requested_at,
        IFoodEvent.code.in_(SHIPPING_EVENTS),
    ).order_by(IFoodEvent.occurred_at.desc(), IFoodEvent.event_id.desc()).limit(1).correlate(IFoodOrder).scalar_subquery()


def shipping_active():
    event = func.coalesce(shipping_event(), "REQUEST_DRIVER")
    return IFoodOrder.shipping_requested_at.is_not(None) & event.not_in(
        {"REQUEST_DRIVER_FAILED", "DELIVERY_CANCELLATION_REQUEST_ACCEPTED"},
    )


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
    "CANCELLATION_REQUESTED": "cancellation_pending",
    "CANCELLATION_REQUEST_FAILED": "cancellation_failed",
    "CANCELLED": "cancelled",
    "DELIVERY_CANCELLATION_REQUEST_ACCEPTED": "cancelled",
}



def shipping_tracking_url(raw):
    if isinstance(raw, str):
        try:
            parsed = urlparse(raw)
        except ValueError:
            return None
        if parsed.scheme == "https" and parsed.netloc == "meupedido.ifood.com.br":
            return raw
    return None


def latest_on_demand_event(db: Session, order: Order, codes):
    shipment = order.ifood_on_demand or {}
    if not shipment.get("id"):
        return None
    return db.scalar(select(IFoodEvent).where(
        IFoodEvent.tenant_id == order.tenant_id,
        IFoodEvent.merchant_id == shipment["merchant"],
        IFoodEvent.order_id == shipment["id"],
        IFoodEvent.code.in_(codes),
    ).order_by(IFoodEvent.occurred_at.desc(), IFoodEvent.event_id.desc()).limit(1))
