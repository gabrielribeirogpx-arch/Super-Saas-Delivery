"""Persist the immutable Del Match registration reference."""

from alembic import op
import sqlalchemy as sa

revision = "20261205_01_delmatch_reference"
down_revision = "20261204_03_delmatch_confirmation"
branch_labels = None
depends_on = None

TABLE = "native_dispatch_reservations"
INDEX = "uq_native_dispatch_delmatch_reference"


def upgrade():
    op.add_column(TABLE, sa.Column("delmatch_reference", sa.String(32)))
    op.create_index(INDEX, TABLE, ["delmatch_reference"], unique=True)


def downgrade():
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM native_dispatch_reservations WHERE delmatch_reference IS NOT NULL LIMIT 1"
    )).first():
        raise RuntimeError("Preserve as referências Del Match durante o rollback.")
    op.drop_index(INDEX, table_name=TABLE)
    op.drop_column(TABLE, "delmatch_reference")
