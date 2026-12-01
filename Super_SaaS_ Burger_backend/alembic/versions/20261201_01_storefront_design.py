"""Store promotional banners and category icons per tenant."""

import sqlalchemy as sa
from alembic import op

revision = "20261201_01_storefront_design"
down_revision = "20261130_01_ifood_address"
branch_labels = None
depends_on = None


def upgrade():
    if not op.get_context().as_sql:
        columns = sa.inspect(op.get_bind()).get_columns("tenant_public_settings")
        if any(column["name"] == "storefront_design" for column in columns):
            return
    op.add_column("tenant_public_settings", sa.Column("storefront_design", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("tenant_public_settings", "storefront_design")
