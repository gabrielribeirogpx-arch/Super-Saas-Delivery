"""Add a shared reservation for pilot native delivery orders."""

from alembic import op
import sqlalchemy as sa

revision = "20261204_02_native_dispatch"
down_revision = "20261204_01_owner_passkeys"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "native_dispatch_reservations",
        sa.Column("tenant_id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["order_id", "tenant_id"], ["orders.id", "orders.tenant_id"]),
        sa.CheckConstraint("provider IN ('own', 'ifood', '99entrega', 'delmatch')",
                           name="ck_native_dispatch_provider"),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM native_dispatch_reservations LIMIT 1")):
        raise RuntimeError("Preserve dispatch reservations before downgrading.")
    op.drop_table("native_dispatch_reservations")
