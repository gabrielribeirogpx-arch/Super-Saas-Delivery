"""Add passkey state for owners of the Central de Operações."""

from alembic import op
import sqlalchemy as sa

revision = "20261204_01_owner_passkeys"
down_revision = "20261203_01_platform_passkeys"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("admin_users")}
    columns = (
        sa.Column("platform_passkey_id", sa.LargeBinary()),
        sa.Column("platform_passkey_public_key", sa.LargeBinary()),
        sa.Column("platform_passkey_sign_count", sa.BigInteger()),
        sa.Column("platform_passkey_pending", sa.JSON()),
        sa.Column("platform_passkey_attempt", sa.String(43)),
        sa.Column("platform_passkey_recovery_digest", sa.String(64)),
        sa.Column("platform_passkey_version", sa.Integer(), nullable=False, server_default="0"),
    )
    for column in columns:
        if column.name not in existing:
            op.add_column("admin_users", column)
    index_name = "uq_admin_users_platform_passkey_attempt"
    indexes = {index["name"]: index for index in inspector.get_indexes("admin_users")}
    if index_name not in indexes:
        op.create_index(index_name, "admin_users", ["platform_passkey_attempt"], unique=True)
    elif not indexes[index_name]["unique"] or indexes[index_name]["column_names"] != ["platform_passkey_attempt"]:
        raise RuntimeError(f"Incompatible index {index_name} on admin_users")


def downgrade():
    op.drop_index("uq_admin_users_platform_passkey_attempt", table_name="admin_users")
    for field in ("version", "recovery_digest", "attempt", "pending", "sign_count", "public_key", "id"):
        op.drop_column("admin_users", f"platform_passkey_{field}")
