"""Add platform support cases and their audit history."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_05_support_cases"
down_revision = "20261202_04_platform_support"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "platform_support_cases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("order_reference", sa.String(64)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("assignee_id", sa.Integer()),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_support_cases_store_id", "platform_support_cases", ["tenant_id", "id"])
    op.create_index("ix_support_cases_status_id", "platform_support_cases", ["status", "id"])
    op.create_table(
        "platform_support_case_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("case_id", sa.Integer(), sa.ForeignKey("platform_support_cases.id"), nullable=False),
        sa.Column("operator_id", sa.Integer(), nullable=False),
        sa.Column("operator_name", sa.String(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("assignee_id", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_support_case_events_case_id", "platform_support_case_events", ["case_id", "id"])


def downgrade():
    op.drop_table("platform_support_case_events")
    op.drop_table("platform_support_cases")
