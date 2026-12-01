"""Persist sandbox orders for the kitchen display."""

import sqlalchemy as sa
from alembic import op

revision = "20261201_03_food99_test_orders"
down_revision = "20261201_02_food99_callbacks"
branch_labels = None
depends_on = None


def upgrade():
    if not op.get_context().as_sql and sa.inspect(op.get_bind()).has_table("food99_test_orders"):
        return
    op.create_table(
        "food99_test_orders",
        sa.Column("tenant_id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.String(19), primary_key=True),
        sa.Column("card", sa.JSON(), nullable=True),
    )


def downgrade():
    op.drop_table("food99_test_orders")
