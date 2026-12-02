"""Create isolated accounts and audit records for the platform team."""
from alembic import op
import sqlalchemy as sa

revision = "20261202_10_platform_team"
down_revision = "20261202_09_support_reads"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "platform_team_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("stores", sa.JSON(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("token_digest", sa.String(64), unique=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("session_digest", sa.String(64), unique=True),
        sa.Column("session_expires_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "platform_team_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Integer(), nullable=False),
        sa.Column("member_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("platform_team_audit")
    op.drop_table("platform_team_members")
