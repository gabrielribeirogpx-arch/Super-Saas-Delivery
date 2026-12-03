"""Add passkey credentials and pending challenges for platform operators."""
from alembic import op
import sqlalchemy as sa

revision = "20261203_01_platform_passkeys"
down_revision = "20261202_11_platform_password"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("platform_team_members", sa.Column("passkey_required", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("platform_team_members", sa.Column("passkey_id", sa.LargeBinary()))
    op.add_column("platform_team_members", sa.Column("passkey_public_key", sa.LargeBinary()))
    op.add_column("platform_team_members", sa.Column("passkey_sign_count", sa.BigInteger()))
    op.add_column("platform_team_members", sa.Column("passkey_pending", sa.JSON()))
    op.add_column("platform_team_members", sa.Column("passkey_attempt", sa.String(43)))
    op.create_index("uq_platform_team_passkey_attempt", "platform_team_members", ["passkey_attempt"], unique=True)
    op.create_index("uq_platform_team_passkey_id", "platform_team_members", ["passkey_id"], unique=True)


def downgrade():
    op.drop_index("uq_platform_team_passkey_attempt", table_name="platform_team_members")
    op.drop_index("uq_platform_team_passkey_id", table_name="platform_team_members")
    for name in ("passkey_attempt", "passkey_pending", "passkey_sign_count", "passkey_public_key", "passkey_id", "passkey_required"):
        op.drop_column("platform_team_members", name)
