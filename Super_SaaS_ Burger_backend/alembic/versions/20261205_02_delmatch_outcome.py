"""Record sanitized Del Match observations without changing historical reservations."""

from alembic import op
import sqlalchemy as sa

revision = "20261205_02_delmatch_outcome"
down_revision = "20261205_01_delmatch_reference"
branch_labels = None
depends_on = None

TABLE = "native_dispatch_reservations"
CHECK = "ck_native_dispatch_delmatch_outcome"


def upgrade():
    with op.batch_alter_table(TABLE) as batch:
        batch.add_column(sa.Column("delmatch_outcome", sa.String(8)))
        batch.add_column(sa.Column("delmatch_observed_at", sa.DateTime(timezone=True)))
        batch.create_check_constraint(CHECK, "delmatch_outcome IN ('unknown', 'rejected', 'accepted')")


def downgrade():
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM native_dispatch_reservations WHERE delmatch_outcome IS NOT NULL LIMIT 1"
    )).first():
        raise RuntimeError("Preserve as evidências Del Match durante o rollback.")
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_constraint(CHECK, type_="check")
        batch.drop_column("delmatch_observed_at")
        batch.drop_column("delmatch_outcome")
