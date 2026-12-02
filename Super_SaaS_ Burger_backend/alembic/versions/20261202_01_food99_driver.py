"""Assign 99Food test deliveries to store drivers."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_01_food99_driver"
down_revision = "20261201_03_food99_test_orders"
branch_labels = None
depends_on = None


def upgrade():
    if not op.get_context().as_sql and sa.inspect(op.get_bind()).has_table("food99_driver_deliveries"):
        return
    op.create_table(
        "food99_driver_deliveries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("tenant_id", sa.Integer, nullable=False),
        sa.Column("order_id", sa.String(19), nullable=False),
        sa.Column("driver_id", sa.Integer, sa.ForeignKey("admin_users.id"), nullable=False),
        sa.Column("last_location", sa.JSON),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["tenant_id", "order_id"], ["food99_test_orders.tenant_id", "food99_test_orders.order_id"]),
        sa.UniqueConstraint("tenant_id", "order_id"),
    )
    op.create_index("ix_food99_driver_assignment", "food99_driver_deliveries", ["tenant_id", "driver_id"])


def downgrade():
    op.drop_table("food99_driver_deliveries")
