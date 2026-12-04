from datetime import datetime

from sqlalchemy import (
    Integer,
    String,
    Text,
    DateTime,
    JSON,
    func
)
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import Vector

from utils.database import Base


class DocumentChunk(Base):

    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    source: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    page: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    sections: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list
    )

    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    # Gemini embedding-004 produces 768-dimensional vectors
    embedding: Mapped[list[float]] = mapped_column(
        Vector(768),
        nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now()
    )

