import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.db.session import Base


class FixAttempt(Base):
    __tablename__ = "fix_attempts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    incident_id = Column(Integer, ForeignKey("error_events.id", ondelete="CASCADE"), nullable=True, index=True)
    finding_id = Column(String(36), ForeignKey("findings.id", ondelete="CASCADE"), nullable=True, index=True)
    snapshot_id = Column(String(36), ForeignKey("snapshots.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(20), nullable=False, default="pending")  # pending | generating | static_passed | unverified | failed
    attempts = Column(Integer, nullable=False, default=1)
    root_cause = Column(Text, nullable=True)
    patched_file = Column(String(500), nullable=True)
    diff = Column(Text, nullable=True)
    verification_logs = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    finished_at = Column(DateTime(timezone=True), nullable=True)

    project = relationship("Project", back_populates="fix_attempts")
