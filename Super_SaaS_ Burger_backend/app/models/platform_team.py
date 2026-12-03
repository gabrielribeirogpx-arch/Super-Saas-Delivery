from sqlalchemy import JSON, BigInteger, Boolean, Column, DateTime, Index, Integer, LargeBinary, String, false, func

from app.core.database import Base


class PlatformTeamMember(Base):
    __tablename__ = "platform_team_members"
    __table_args__ = (
        Index("uq_platform_team_passkey_id", "passkey_id", unique=True),
        Index("uq_platform_team_passkey_attempt", "passkey_attempt", unique=True),
    )

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(254), nullable=False, unique=True)
    role = Column(String(16), nullable=False)
    stores = Column(JSON, nullable=False)
    state = Column(String(16), nullable=False)
    password_hash = Column(String(255))
    token_digest = Column(String(64), unique=True)
    token_expires_at = Column(DateTime(timezone=True))
    sent_at = Column(DateTime(timezone=True))
    session_digest = Column(String(64), unique=True)
    session_expires_at = Column(DateTime(timezone=True))
    passkey_required = Column(Boolean, nullable=False, server_default=false())
    passkey_id = Column(LargeBinary)
    passkey_public_key = Column(LargeBinary)
    passkey_sign_count = Column(BigInteger)
    passkey_pending = Column(JSON)
    passkey_attempt = Column(String(43))


class PlatformTeamAudit(Base):
    __tablename__ = "platform_team_audit"

    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, nullable=False)
    member_id = Column(Integer, nullable=False)
    action = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
