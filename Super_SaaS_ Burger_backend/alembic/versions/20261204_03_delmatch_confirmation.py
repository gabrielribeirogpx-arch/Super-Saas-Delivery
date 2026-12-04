"""Persist the Del Match confirmation displayed on native deliveries."""

from alembic import op
import sqlalchemy as sa

revision = "20261204_03_delmatch_confirmation"
down_revision = "20261204_02_native_dispatch"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("native_dispatch_reservations",
                  sa.Column("delmatch_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("native_dispatch_reservations", "delmatch_confirmed")
