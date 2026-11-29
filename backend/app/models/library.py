"""Database model for the shared toolkit library."""

from datetime import datetime
from sqlalchemy import Column, DateTime, String, Boolean, Text, ForeignKey, Index, func, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import relationship

from app.database.session import Base


class LibrarySync(Base):
    """Track the shared personal-agent-toolkit checkout."""

    __tablename__ = "library_sync"

    id = Column(
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    library_key = Column(
        String(100),
        nullable=False,
        unique=True,
        server_default=text("'personal-agent-toolkit'"),
    )
    repository_url = Column(String(500), nullable=False)
    commit_hash = Column(String(40), nullable=True)
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )