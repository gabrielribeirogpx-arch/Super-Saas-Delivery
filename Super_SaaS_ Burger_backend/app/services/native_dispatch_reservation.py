"""Durable dispatch ownership for explicitly enrolled staging stores."""

import os

import sqlalchemy as sa
from fastapi import HTTPException

from app.core import config
from app.core.database import Base


class NativeDispatchReservation(Base):
    __tablename__ = "native_dispatch_reservations"
    __table_args__ = (
        sa.ForeignKeyConstraint(["order_id", "tenant_id"], ["orders.id", "orders.tenant_id"]),
        sa.CheckConstraint("provider IN ('own', 'ifood', '99entrega', 'delmatch')",
                           name="ck_native_dispatch_provider"),
        sa.CheckConstraint("delmatch_outcome IN ('unknown', 'rejected', 'accepted')",
                           name="ck_native_dispatch_delmatch_outcome"),
        sa.Index("uq_native_dispatch_delmatch_reference", "delmatch_reference", unique=True),
    )

    tenant_id = sa.Column(sa.Integer, primary_key=True)
    order_id = sa.Column(sa.Integer, primary_key=True)
    provider = sa.Column(sa.String(16), nullable=False)
    delmatch_confirmed = sa.Column(sa.Boolean, nullable=False, server_default=sa.false())
    delmatch_reference = sa.Column(sa.String(32))
    delmatch_outcome = sa.Column(sa.String(8))
    delmatch_observed_at = sa.Column(sa.DateTime(timezone=True))
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def pilot_enabled(tenant_id):
    return (
        config.IS_STAGE
        and not config.IS_PROD
        and os.getenv("RAILWAY_ENVIRONMENT_NAME", "").strip().lower() in {"", "stage", "staging", "homolog"}
        and str(tenant_id) in {
            entry.strip() for entry in os.getenv("NATIVE_DISPATCH_RESERVATION_TENANTS", "").split(",")
        }
    )


def native_delivery(order):
    return (order.order_type == "delivery"
            and (order.channel or "").strip().lower() in {"", "own_store", "public_menu", "pdv"})


def reserve_dispatch(db, order, provider):
    """Caller holds the tenant-scoped order row lock until its commit."""
    reservation = db.get(NativeDispatchReservation, (order.tenant_id, order.id))
    if reservation is not None:
        if provider == "own" and reservation.provider == "own":
            return reservation
        raise HTTPException(409, "Este pedido já tem um despacho reservado.")
    if not pilot_enabled(order.tenant_id) or not native_delivery(order):
        return None
    reservation = NativeDispatchReservation(
        tenant_id=order.tenant_id, order_id=order.id, provider=provider,
    )
    db.add(reservation)
    return reservation
