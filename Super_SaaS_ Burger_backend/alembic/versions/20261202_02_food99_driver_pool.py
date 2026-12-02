"""Publish ready self-delivery orders to the driver queue."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_02_food99_driver_pool"
down_revision = "20261202_01_food99_driver"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("food99_driver_deliveries") as batch:
        batch.alter_column("driver_id", existing_type=sa.Integer(), nullable=True)

    orders = sa.table("food99_test_orders", sa.column("tenant_id"), sa.column("order_id"), sa.column("card", sa.JSON()))
    jobs = sa.table("food99_driver_deliveries", sa.column("tenant_id"), sa.column("order_id"))
    op.execute(jobs.insert().from_select(["tenant_id", "order_id"], sa.select(
        orders.c.tenant_id, orders.c.order_id,
    ).where(
        orders.c.card["status"].as_string() == "ready",
        orders.c.card["delivery_type"].as_integer() == 2,
        ~sa.select(jobs.c.order_id).where(
            jobs.c.tenant_id == orders.c.tenant_id, jobs.c.order_id == orders.c.order_id,
        ).exists(),
    )))


def downgrade():
    op.execute(sa.text("DELETE FROM food99_driver_deliveries WHERE driver_id IS NULL"))
    with op.batch_alter_table("food99_driver_deliveries") as batch:
        batch.alter_column("driver_id", existing_type=sa.Integer(), nullable=False)
