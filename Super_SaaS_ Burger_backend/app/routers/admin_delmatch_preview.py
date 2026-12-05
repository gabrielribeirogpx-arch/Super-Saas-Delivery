"""Authorized Del Match preview and manual staging registration."""

from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StrictBool
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.deps import require_role
from app.models.admin_user import AdminUser
from app.models.order import Order
from app.services.delmatch_registration import register_order, registration_token
from app.services.manual_delivery_preview import delmatch_preview_available, prepare_delivery_preview

router = APIRouter(prefix="/api/admin/delmatch", tags=["admin-delmatch"])
owner = require_role(["owner"])


@router.get("/availability")
def availability(response: Response, user: AdminUser = Depends(owner)):
    response.headers["Cache-Control"] = "no-store"
    return {
        "preview_enabled": delmatch_preview_available(user),
        "dispatch_enabled": registration_token(user) is not None,
    }


@router.get("/orders/{order_id}/preview")
def preview(order_id: int, response: Response, user: AdminUser = Depends(owner),
            db: Session = Depends(get_db)):
    if not delmatch_preview_available(user):
        raise HTTPException(404, "Prévia Del Match indisponível para esta loja.")
    order = db.scalar(sa.select(Order).where(Order.id == order_id, Order.tenant_id == user.tenant_id))
    if order is None:
        raise HTTPException(404, "Pedido não encontrado.")
    prepare_delivery_preview(db, order, None)
    response.headers["Cache-Control"] = "no-store"
    return {"order_id": order.id, "preview_valid": True, "dispatch_enabled": False}


class RegistrationConfirmation(BaseModel):
    confirmed: StrictBool


class RegistrationResult(BaseModel):
    state: Literal["pending", "requested"]
    reference: str | None


@router.post("/orders/{order_id}/submit", response_model=RegistrationResult)
def submit(order_id: int, confirmation: RegistrationConfirmation, response: Response,
           user: AdminUser = Depends(owner), db: Session = Depends(get_db)):
    token = registration_token(user)
    if token is None:
        raise HTTPException(404, "Envio Del Match indisponível para esta loja.")
    if confirmation.confirmed is not True:
        raise HTTPException(422, "Confirme o envio manual.")
    order = db.scalar(sa.select(Order).where(
        Order.id == order_id, Order.tenant_id == user.tenant_id,
    ).with_for_update())
    if order is None:
        raise HTTPException(404, "Pedido não encontrado.")
    response.headers["Cache-Control"] = "no-store"
    return register_order(db, order, token)
