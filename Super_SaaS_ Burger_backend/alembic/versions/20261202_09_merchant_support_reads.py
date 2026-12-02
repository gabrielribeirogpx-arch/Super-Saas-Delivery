"""Store the last support response read per merchant user and case."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_09_merchant_support_reads"
down_revision = "20261202_08_merchant_support"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "merchant_support_reads",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("admin_users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("case_id", sa.Integer(), sa.ForeignKey("platform_support_cases.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("last_event_id", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("merchant_support_reads")
