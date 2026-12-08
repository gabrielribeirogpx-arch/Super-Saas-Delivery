"""Add a write-only staging area for pending Del Match codes."""

from alembic import op
import sqlalchemy as sa

revision = "20261208_01_delmatch_enroll"
down_revision = "20261207_01_dm_food99_merge"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "delmatch_enrollment_codes",
        sa.Column("tenant_id", sa.Integer, sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("encrypted_code", sa.Text),
        sa.Column("revision", sa.String(32), nullable=False),
    )


def downgrade():
    if op.get_bind().scalar(sa.text(
        "SELECT 1 FROM delmatch_enrollment_codes WHERE encrypted_code IS NOT NULL LIMIT 1"
    )):
        raise RuntimeError("Remove enrolled codes explicitly before downgrading.")
    op.drop_table("delmatch_enrollment_codes")
