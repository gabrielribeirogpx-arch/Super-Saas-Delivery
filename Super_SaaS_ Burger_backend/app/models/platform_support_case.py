from sqlalchemy import Boolean, Column, false, DateTime, ForeignKey, Index, Integer, String, Text, func

from app.core.database import Base


class PlatformSupportCase(Base):
    __tablename__ = "platform_support_cases"
    __table_args__ = (
        Index("ix_support_cases_store_id", "tenant_id", "id"),
        Index("ix_support_cases_status_id", "status", "id"),
        Index("ux_support_cases_food99_failure", "food99_failure_digest", unique=True),
    )

    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    subject = Column(String(160), nullable=False)
    order_reference = Column(String(64))
    food99_failure_digest = Column(String(64))
    merchant_visible = Column(Boolean, nullable=False, server_default=false())
    status = Column(String(32), nullable=False)
    assignee_id = Column(Integer)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    __mapper_args__ = {"version_id_col": version}


class PlatformSupportCaseEvent(Base):
    __tablename__ = "platform_support_case_events"
    __table_args__ = (Index("ix_support_case_events_case_id", "case_id", "id"),)

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("platform_support_cases.id"), nullable=False)
    operator_id = Column(Integer, nullable=False)
    operator_name = Column(String, nullable=False)
    note = Column(Text, nullable=False)
    visibility = Column(String(16), nullable=False, server_default="internal")
    status = Column(String(32), nullable=False)
    assignee_id = Column(Integer)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class MerchantSupportRead(Base):
    __tablename__ = "merchant_support_reads"

    user_id = Column(Integer, ForeignKey("admin_users.id", ondelete="CASCADE"), primary_key=True)
    case_id = Column(Integer, ForeignKey("platform_support_cases.id", ondelete="CASCADE"), primary_key=True)
    last_event_id = Column(Integer, nullable=False)
