"""Allow merchants to open support cases with a public conversation."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_08_merchant_support"
down_revision = "20261202_07_food99_case_link"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("platform_support_cases", sa.Column(
        "merchant_visible", sa.Boolean(), nullable=False, server_default=sa.false(),
    ))
    op.add_column("platform_support_case_events", sa.Column(
        "visibility", sa.String(16), nullable=False, server_default="internal",
    ))


def downgrade():
    op.drop_column("platform_support_case_events", "visibility")
    op.drop_column("platform_support_cases", "merchant_visible")
