import sqlalchemy as sa

from app.core.database import Base


class Food99ProductionBinding(Base):
    """Explicit production mapping. Callbacks may suspend, but never grant access."""

    __tablename__ = "food99_production_bindings"
    __table_args__ = (sa.UniqueConstraint("app_id", "shop_id"),)

    app_id = sa.Column(sa.String(19), primary_key=True)
    app_shop_id = sa.Column(sa.String(128), primary_key=True)
    shop_id = sa.Column(sa.String(19), nullable=False)
    tenant_id = sa.Column(sa.ForeignKey("tenants.id"), nullable=False)
    suspended_at = sa.Column(sa.DateTime(timezone=True))
    verified_at = sa.Column(sa.DateTime(timezone=True))


class Food99ProductionOrderReceipt(Base):
    __tablename__ = "food99_production_order_receipts"
    __table_args__ = (
        sa.CheckConstraint("confirmation_state IN ('pending', 'accepted')", name="ck_food99_confirmation_state"),
        sa.ForeignKeyConstraint(
            ["app_id", "app_shop_id"],
            ["food99_production_bindings.app_id", "food99_production_bindings.app_shop_id"],
        ),
    )

    app_id = sa.Column(sa.String(19), primary_key=True)
    app_shop_id = sa.Column(sa.String(128), primary_key=True)
    order_id = sa.Column(sa.String(19), primary_key=True)
    shop_id = sa.Column(sa.String(19), nullable=False)
    tenant_id = sa.Column(sa.ForeignKey("tenants.id"), nullable=False)
    received_at = sa.Column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    confirmation_state = sa.Column(sa.String(16))
