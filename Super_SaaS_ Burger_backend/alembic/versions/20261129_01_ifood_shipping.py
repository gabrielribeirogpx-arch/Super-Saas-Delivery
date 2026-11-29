"""Track requests for iFood partner couriers."""

import sqlalchemy as sa
from alembic import op

revision = "20261129_01_ifood_shipping"
down_revision = "20261128_06_ifood_imported_at"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ifood_orders", sa.Column("shipping_requested_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("ifood_orders", "shipping_requested_at")
