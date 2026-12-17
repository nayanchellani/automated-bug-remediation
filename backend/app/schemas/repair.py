from __future__ import annotations

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict


class FixAttemptOut(BaseModel):
    id: str
    project_id: int
    incident_id: Optional[int] = None
    finding_id: Optional[str] = None
    snapshot_id: Optional[str] = None
    status: str
    attempts: int
    root_cause: Optional[str] = None
    patched_file: Optional[str] = None
    diff: Optional[str] = None
    verification_logs: Optional[str] = None
    error: Optional[str] = None
    created_at: datetime
    finished_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
