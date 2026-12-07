"""Separate production-only 99Food storefront mappings and inbound order receipts."""

from alembic import op
import sqlalchemy as sa

revision = "20261205_01_food99_ingress"
down_revision = "20261204_01_owner_passkeys"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "food99_production_bindings",
        sa.Column("app_id", sa.String(19), primary_key=True),
        sa.Column("app_shop_id", sa.String(128), primary_key=True),
        sa.Column("shop_id", sa.String(19), nullable=False),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("suspended_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("app_id", "shop_id"),
    )
    op.create_table(
        "food99_production_order_receipts",
        sa.Column("app_id", sa.String(19), primary_key=True),
        sa.Column("app_shop_id", sa.String(128), primary_key=True),
        sa.Column("order_id", sa.String(19), primary_key=True),
        sa.Column("shop_id", sa.String(19), nullable=False),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["app_id", "app_shop_id"],
            ["food99_production_bindings.app_id", "food99_production_bindings.app_shop_id"],
        ),
    )


def downgrade():
    op.drop_table("food99_production_order_receipts")
    op.drop_table("food99_production_bindings")
