from __future__ import annotations

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict


class OrchestratedScanOut(BaseModel):
    id: str
    project_id: int
    snapshot_id: str
    status: str
    current_stage: str
    health_score: Optional[int] = None
    vuln_audit_id: Optional[str] = None
    scan_id: Optional[str] = None
    total_findings: int
    started_at: datetime
    finished_at: Optional[datetime] = None
    error: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)
