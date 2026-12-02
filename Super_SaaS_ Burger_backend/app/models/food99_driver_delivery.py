import sqlalchemy as sa

from app.core.database import Base


class Food99DriverDelivery(Base):
    __tablename__ = "food99_driver_deliveries"
    __table_args__ = (
        sa.ForeignKeyConstraint(["tenant_id", "order_id"], ["food99_test_orders.tenant_id", "food99_test_orders.order_id"]),
        sa.UniqueConstraint("tenant_id", "order_id"),
        sa.Index("ix_food99_driver_assignment", "tenant_id", "driver_id"),
    )

    id = sa.Column(sa.Integer, primary_key=True)
    tenant_id = sa.Column(sa.Integer, nullable=False)
    order_id = sa.Column(sa.String(19), nullable=False)
    driver_id = sa.Column(sa.Integer, sa.ForeignKey("admin_users.id"), nullable=False)
    last_location = sa.Column(sa.JSON, nullable=True)
    completed_at = sa.Column(sa.DateTime(timezone=True), nullable=True)
