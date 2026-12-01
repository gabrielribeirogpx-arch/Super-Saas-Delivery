import sqlalchemy as sa

from app.core.database import Base


class Food99Callback(Base):
    __tablename__ = "food99_callbacks"

    body_digest = sa.Column(sa.String(64), primary_key=True)
    app_id = sa.Column(sa.String(19), nullable=False)
    app_shop_id = sa.Column(sa.String(128), nullable=False)
    event_type = sa.Column(sa.String(80), nullable=False)
    event_timestamp = sa.Column(sa.BigInteger, nullable=False)
    received_at = sa.Column(sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
