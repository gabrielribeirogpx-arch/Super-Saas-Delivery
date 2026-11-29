from sqlalchemy import func, select

from app.models.ifood_event import IFoodEvent
from app.models.ifood_order import IFoodOrder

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
