from sqlalchemy import JSON, Column, DateTime, Integer, String, func

from app.core.database import Base


class PlatformTeamMember(Base):
    __tablename__ = "platform_team_members"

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


class PlatformTeamAudit(Base):
    __tablename__ = "platform_team_audit"

    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, nullable=False)
    member_id = Column(Integer, nullable=False)
    action = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
