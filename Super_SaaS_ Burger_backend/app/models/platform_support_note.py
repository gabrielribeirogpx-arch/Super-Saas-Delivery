from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text, func

from app.core.database import Base


class PlatformSupportNote(Base):
    __tablename__ = "platform_support_notes"
    __table_args__ = (Index("ix_platform_support_notes_store_id", "tenant_id", "id"),)

    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    operator_id = Column(Integer, nullable=False)
    operator_name = Column(String, nullable=False)
    note = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
