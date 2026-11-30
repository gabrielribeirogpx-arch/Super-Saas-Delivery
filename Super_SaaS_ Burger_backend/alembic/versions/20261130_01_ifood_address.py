"""Store proposed addresses from iFood Shipping events."""

import sqlalchemy as sa
from alembic import op

revision = "20261130_01_ifood_address"
down_revision = "20261129_02_ifood_on_demand"
branch_labels = None
depends_on = None


def upgrade():
    if "proposed_address" not in {column["name"] for column in sa.inspect(op.get_bind()).get_columns("ifood_events")}:
        op.add_column("ifood_events", sa.Column("proposed_address", sa.Text()))


def downgrade():
    op.drop_column("ifood_events", "proposed_address")
