"""Add notes for platform support by store."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_04_platform_support"
down_revision = "20261202_03_entrega99_native"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "platform_support_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("operator_id", sa.Integer(), nullable=False),
        sa.Column("operator_name", sa.String(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_platform_support_notes_store_id", "platform_support_notes", ["tenant_id", "id"])


def downgrade():
    op.drop_index("ix_platform_support_notes_store_id", table_name="platform_support_notes")
    op.drop_table("platform_support_notes")
