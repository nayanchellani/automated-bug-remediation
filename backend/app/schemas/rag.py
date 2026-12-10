from __future__ import annotations

from typing import Optional
from pydantic import BaseModel


class RagIndexOut(BaseModel):
    snapshot_id: str
    files_indexed: int
    chunks_indexed: int


class RagStatusOut(BaseModel):
    indexed_chunks: int
    indexed_files: int
    snapshot_id: Optional[str] = None
