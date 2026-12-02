from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Index, Integer, String

from app.core.database import Base


class Food99CallbackFailure(Base):
    __tablename__ = "food99_callback_failures"
    __table_args__ = (
        Index("ix_food99_callback_failures_store_time", "tenant_id", "failed_at", "body_digest"),
    )

    body_digest = Column(String(64), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    app_id = Column(String(19), nullable=False)
    app_shop_id = Column(String(128), nullable=False)
    event_type = Column(String(80), nullable=False)
    event_timestamp = Column(BigInteger, nullable=False)
    order_id = Column(String(19))
    reason = Column(String(40), nullable=False)
    failed_at = Column(DateTime(timezone=True), nullable=False)
