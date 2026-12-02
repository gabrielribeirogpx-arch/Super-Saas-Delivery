"""Link at most one support case to a 99Food failure."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_07_food99_case_link"
down_revision = "20261202_06_food99_failures"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("platform_support_cases", sa.Column("food99_failure_digest", sa.String(64), nullable=True))
    op.create_index("ux_support_cases_food99_failure", "platform_support_cases", ["food99_failure_digest"], unique=True)


def downgrade():
    op.drop_index("ux_support_cases_food99_failure", table_name="platform_support_cases")
    op.drop_column("platform_support_cases", "food99_failure_digest")
