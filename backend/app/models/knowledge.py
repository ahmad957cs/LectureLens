"""Concept, ConceptMention, and ConceptEdge ORM models."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Concept(Base):
    """Canonical domain concept extracted within a course."""

    __tablename__ = "concepts"
    __table_args__ = (
        UniqueConstraint("course_id", "normalized_key", name="uq_course_concept_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    canonical_name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_key: Mapped[str] = mapped_column(String(200), nullable=False)
    aliases_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    importance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    definition_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    definition_chunk_id: Mapped[int | None] = mapped_column(
        ForeignKey("text_chunks.id", ondelete="SET NULL"), nullable=True
    )
    mention_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    modality_flags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False)

    course: Mapped["Course"] = relationship(  # type: ignore[name-defined]
        back_populates="concepts"
    )
    mentions: Mapped[list["ConceptMention"]] = relationship(
        back_populates="concept", cascade="all, delete-orphan"
    )


class ConceptMention(Base):
    """Exact provenance span linking a Concept to a TextChunk."""

    __tablename__ = "concept_mentions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    concept_id: Mapped[int] = mapped_column(
        ForeignKey("concepts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_id: Mapped[int] = mapped_column(
        ForeignKey("text_chunks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lecture_id: Mapped[int] = mapped_column(
        ForeignKey("lectures.id", ondelete="CASCADE"), nullable=False, index=True
    )
    surface_form: Mapped[str] = mapped_column(String(200), nullable=False)
    span_start: Mapped[int] = mapped_column(Integer, nullable=False)
    span_end: Mapped[int] = mapped_column(Integer, nullable=False)
    is_definition: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)

    concept: Mapped["Concept"] = relationship(back_populates="mentions")


class ConceptEdge(Base):
    """Typed concept relationship edge (cyclic semantic edges allowed; PREREQUISITE_OF is DAG-enforced)."""

    __tablename__ = "concept_edges"
    __table_args__ = (
        UniqueConstraint(
            "course_id",
            "source_concept_id",
            "target_concept_id",
            "relation_type",
            name="uq_concept_edge",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_concept_id: Mapped[int] = mapped_column(
        ForeignKey("concepts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_concept_id: Mapped[int] = mapped_column(
        ForeignKey("concepts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    evidence_chunk_id: Mapped[int | None] = mapped_column(
        ForeignKey("text_chunks.id", ondelete="SET NULL"), nullable=True
    )
    evidence_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(48), nullable=False)
