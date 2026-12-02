"""Allow invited platform operators to set a password."""
from alembic import op
import sqlalchemy as sa

revision = "20261202_11_platform_password"
down_revision = "20261202_10_platform_team"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("platform_team_members", sa.Column("password_hash", sa.String(255), nullable=True))


def downgrade():
    op.drop_column("platform_team_members", "password_hash")
