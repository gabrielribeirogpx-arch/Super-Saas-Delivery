import sqlalchemy as sa

from app.core.database import Base


class Food99TestOrder(Base):
    __tablename__ = "food99_test_orders"

    tenant_id = sa.Column(sa.Integer, primary_key=True)
    order_id = sa.Column(sa.String(19), primary_key=True)
    card = sa.Column(sa.JSON(none_as_null=True), nullable=True)
