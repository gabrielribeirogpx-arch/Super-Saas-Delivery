from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Column, DateTime, Index, Integer, JSON, LargeBinary, String, UniqueConstraint

from app.core.database import Base


class AdminUser(Base):
    __tablename__ = "admin_users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email", name="uq_admin_users_tenant_email"),
        Index("uq_admin_users_platform_passkey_attempt", "platform_passkey_attempt", unique=True),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, nullable=False, index=True)

    email = Column(String, nullable=False)
    email_verification_required = Column(Boolean, nullable=False, default=False, server_default="0")
    email_verified_at = Column(DateTime(timezone=True), nullable=True)
    email_verification_sent_at = Column(DateTime(timezone=True), nullable=True)
    name = Column(String, nullable=False)
    credential_version = Column(Integer, nullable=False, default=0, server_default="0")
    passkey_id = Column("platform_passkey_id", LargeBinary)
    passkey_public_key = Column("platform_passkey_public_key", LargeBinary)
    passkey_sign_count = Column("platform_passkey_sign_count", BigInteger)
    passkey_pending = Column("platform_passkey_pending", JSON)
    passkey_attempt = Column("platform_passkey_attempt", String(43))
    passkey_recovery_digest = Column("platform_passkey_recovery_digest", String(64))
    passkey_version = Column("platform_passkey_version", Integer, nullable=False, default=0, server_default="0")
    recovery_sent_at = Column(DateTime, nullable=True)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False, default="admin")
    active = Column(Boolean, default=True)
    status = Column(String, nullable=False, default="OFFLINE")
    created_at = Column(DateTime, default=datetime.utcnow)
