"""Persist quotes and contracts for native orders sent to iFood On-Demand."""

import sqlalchemy as sa
from alembic import op

revision = "20261129_02_ifood_on_demand"
down_revision = "20261129_01_ifood_shipping"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("orders", sa.Column("ifood_on_demand_quote", sa.JSON()))
    op.add_column("orders", sa.Column("ifood_on_demand", sa.JSON()))


def downgrade():
    op.drop_column("orders", "ifood_on_demand")
    op.drop_column("orders", "ifood_on_demand_quote")
