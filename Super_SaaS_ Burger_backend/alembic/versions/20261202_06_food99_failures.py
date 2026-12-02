"""Add diagnostics for failed 99Food test callbacks."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_06_food99_failures"
down_revision = "20261202_05_support_cases"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "food99_callback_failures",
        sa.Column("body_digest", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("app_id", sa.String(19), nullable=False),
        sa.Column("app_shop_id", sa.String(128), nullable=False),
        sa.Column("event_type", sa.String(80), nullable=False),
        sa.Column("event_timestamp", sa.BigInteger(), nullable=False),
        sa.Column("order_id", sa.String(19)),
        sa.Column("reason", sa.String(40), nullable=False),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_food99_callback_failures_store_time", "food99_callback_failures",
        ["tenant_id", "failed_at", "body_digest"],
    )


def downgrade():
    op.drop_table("food99_callback_failures")
