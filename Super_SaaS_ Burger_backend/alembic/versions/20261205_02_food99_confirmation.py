"""Persist verified bindings and single-attempt 99Food manual confirmation."""

from alembic import op
import sqlalchemy as sa

revision = "20261205_02_food99_confirmation"
down_revision = "20261205_01_food99_ingress"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("food99_production_bindings", sa.Column("verified_at", sa.DateTime(timezone=True)))
    # Batch mode copies the table on SQLite and uses ALTER on PostgreSQL.
    with op.batch_alter_table("food99_production_order_receipts") as batch:
        batch.add_column(sa.Column("confirmation_state", sa.String(16)))
        batch.create_check_constraint(
            "ck_food99_confirmation_state", "confirmation_state IN ('pending', 'accepted')",
        )


def downgrade():
    with op.batch_alter_table("food99_production_order_receipts") as batch:
        batch.drop_constraint("ck_food99_confirmation_state", type_="check")
        batch.drop_column("confirmation_state")
    op.drop_column("food99_production_bindings", "verified_at")
