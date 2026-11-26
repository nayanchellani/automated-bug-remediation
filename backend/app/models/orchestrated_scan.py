import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, Text, ForeignKey
from sqlalchemy.orm import relationship
from app.db.session import Base


class OrchestratedScan(Base):
    __tablename__ = "orchestrated_scans"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    snapshot_id = Column(String(36), ForeignKey("snapshots.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="pending")  # pending | running | completed | failed
    current_stage = Column(String(30), nullable=False, default="init")  # init | osv_audit | static_analysis | validation | completed
    health_score = Column(Integer, nullable=True)
    vuln_audit_id = Column(String(36), ForeignKey("vuln_audits.id", ondelete="SET NULL"), nullable=True)
    scan_id = Column(String(36), ForeignKey("scans.id", ondelete="SET NULL"), nullable=True)
    total_findings = Column(Integer, nullable=False, default=0)
    started_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    finished_at = Column(DateTime(timezone=True), nullable=True)
    error = Column(Text, nullable=True)

    project = relationship("Project", back_populates="orchestrated_scans")
