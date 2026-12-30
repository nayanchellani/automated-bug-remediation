from datetime import datetime
from typing import Literal, List, Optional
from pydantic import BaseModel, Field, ConfigDict, field_validator
from app.schemas.scan import FindingOut
from app.schemas.rag import RagSearchHitOut

MAX_INT = 2**31 - 1  # PostgreSQL integer


class StorableText(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def replace_nul(cls, value):
        """PostgreSQL text cannot store NUL. Replace it as the SDKs do instead of failing."""
        return value.replace("\0", "\ufffd") if isinstance(value, str) else value


class Frame(StorableText):
    file: str = Field(max_length=500)
    line: int | None = Field(None, ge=0, le=MAX_INT)
    function: str | None = Field(None, max_length=200)
    in_app: bool = True

class ErrorIn(StorableText):
    name: str = Field(max_length=200)
    message: str = Field(max_length=2000)
    stack: str = Field(max_length=16000)
    frames: list[Frame] = Field(default_factory=list, max_length=50)
    route: str | None = Field(None, max_length=500)
    method: str | None = Field(None, max_length=10)
    environment: str | None = Field(None, max_length=50)
    release: str | None = Field(None, max_length=100)
    count: int = Field(1, ge=1, le=10000)

class IncidentOut(BaseModel):
    release: str | None = None
    id: int
    name: str
    message: str
    file: str | None = None
    line: int | None = None
    count: int
    first_seen: datetime
    last_seen: datetime

    model_config = ConfigDict(from_attributes=True)


class IncidentContextOut(BaseModel):
    incident: IncidentOut
    stack: str
    snapshot_match: Literal["release", "manual", "unmatched", "ambiguous", "unavailable"]
    snapshot_id: Optional[str] = None
    matched_file: Optional[str] = None
    enclosing_symbol: Optional[str] = None
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    imports: List[str] = []
    code_slice: Optional[str] = None
    correlated_findings: List[FindingOut] = []
    related_docs: List[RagSearchHitOut] = []
