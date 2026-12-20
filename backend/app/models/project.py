from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.db.session import Base

class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    chat_model = Column(String(100), nullable=False, server_default="gemini-3.5-flash-lite")
    embedding_model = Column(String(100), nullable=False, server_default="gemini-embedding-2")
    gemini_key = Column(Text, nullable=True)
    openai_key = Column(Text, nullable=True)

    user = relationship("User", back_populates="projects")
    api_keys = relationship("ApiKey", back_populates="project", cascade="all, delete-orphan")
    error_events = relationship("ErrorEvent", back_populates="project", cascade="all, delete-orphan")
    snapshots = relationship("Snapshot", back_populates="project", cascade="all, delete-orphan")
    scans = relationship("Scan", back_populates="project", cascade="all, delete-orphan")
    vuln_audits = relationship("VulnAudit", back_populates="project", cascade="all, delete-orphan")
    orchestrated_scans = relationship("OrchestratedScan", back_populates="project", cascade="all, delete-orphan")
    doc_chunks = relationship("DocChunk", back_populates="project", cascade="all, delete-orphan")
    fix_attempts = relationship("FixAttempt", back_populates="project", cascade="all, delete-orphan")


