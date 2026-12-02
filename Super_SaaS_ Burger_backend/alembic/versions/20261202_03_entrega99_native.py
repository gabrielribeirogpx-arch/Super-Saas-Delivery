"""Persist quotes and 99Entrega bookings for native orders."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_03_entrega99_native"
down_revision = "20261202_02_food99_driver_pool"
branch_labels = None
depends_on = None


def upgrade():
    existing = set()
    if not op.get_context().as_sql:
        existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("orders")}
    for name in ("entrega99_quote", "entrega99_delivery"):
        if name not in existing:
            op.add_column("orders", sa.Column(name, sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("orders") as batch:
        batch.drop_column("entrega99_delivery")
        batch.drop_column("entrega99_quote")
