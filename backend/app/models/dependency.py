import uuid
from sqlalchemy import Column, Integer, String, Text, Boolean, ForeignKey
from sqlalchemy.orm import relationship
from app.db.session import Base

class Dependency(Base):
    __tablename__ = "dependencies"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    snapshot_id = Column(String(36), ForeignKey("snapshots.id", ondelete="CASCADE"), nullable=False, index=True)
    ecosystem = Column(String(20), nullable=False)   # "npm" | "PyPI"
    name = Column(Text, nullable=False)
    version = Column(Text, nullable=True)
    is_dev = Column(Boolean, default=False, nullable=False)
    source_file = Column(Text, nullable=False)
    incomplete_lock = Column(Boolean, nullable=False, default=False, server_default="false")
    kind = Column(String(10), nullable=False, default="registry", server_default="registry")  # "registry" | "local"

    snapshot = relationship("Snapshot", back_populates="dependencies")
