"""Record receipts for authenticated 99Food test callbacks."""

import sqlalchemy as sa
from alembic import op

revision = "20261201_02_food99_callbacks"
down_revision = "20261201_01_storefront_design"
branch_labels = None
depends_on = None


def upgrade():
    if not op.get_context().as_sql and sa.inspect(op.get_bind()).has_table("food99_callbacks"):
        return
    op.create_table(
        "food99_callbacks",
        sa.Column("body_digest", sa.String(64), primary_key=True),
        sa.Column("app_id", sa.String(19), nullable=False),
        sa.Column("app_shop_id", sa.String(128), nullable=False),
        sa.Column("event_type", sa.String(80), nullable=False),
        sa.Column("event_timestamp", sa.BigInteger(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("food99_callbacks")
