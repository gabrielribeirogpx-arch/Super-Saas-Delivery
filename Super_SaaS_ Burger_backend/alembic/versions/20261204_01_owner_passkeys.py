"""Add passkey state for owners of the Central de Operações."""

from alembic import op
import sqlalchemy as sa

revision = "20261204_01_owner_passkeys"
down_revision = "20261203_01_platform_passkeys"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("admin_users", sa.Column("platform_passkey_id", sa.LargeBinary()))
    op.add_column("admin_users", sa.Column("platform_passkey_public_key", sa.LargeBinary()))
    op.add_column("admin_users", sa.Column("platform_passkey_sign_count", sa.BigInteger()))
    op.add_column("admin_users", sa.Column("platform_passkey_pending", sa.JSON()))
    op.add_column("admin_users", sa.Column("platform_passkey_attempt", sa.String(43)))
    op.add_column("admin_users", sa.Column("platform_passkey_recovery_digest", sa.String(64)))
    op.add_column("admin_users", sa.Column("platform_passkey_version", sa.Integer(), nullable=False, server_default="0"))
    op.create_index("uq_admin_users_platform_passkey_attempt", "admin_users", ["platform_passkey_attempt"], unique=True)


def downgrade():
    op.drop_index("uq_admin_users_platform_passkey_attempt", table_name="admin_users")
    for field in ("version", "recovery_digest", "attempt", "pending", "sign_count", "public_key", "id"):
        op.drop_column("admin_users", f"platform_passkey_{field}")
