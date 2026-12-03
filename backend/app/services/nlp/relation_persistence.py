
"""Persist evidence-backed concept relationships for an entire course."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.content import TextChunk
from app.models.knowledge import Concept, ConceptEdge
from app.services.nlp.relation_extractor import (
    RelationChunkInput,
    RelationConceptInput,
    RelationExtractor,
)


def persist_relations(session: Session, course_id: int) -> int:
    """Rebuild all course concept edges from its current chunks."""
    concepts = session.scalars(
        select(Concept).where(Concept.course_id == course_id)
    ).all()

    chunks = session.scalars(
        select(TextChunk)
        .where(TextChunk.course_id == course_id)
        .order_by(TextChunk.id)
    ).all()

    # Remove the previous graph before rebuilding it.
    session.execute(
        delete(ConceptEdge).where(
            ConceptEdge.course_id == course_id
        )
    )
    session.flush()

    if len(concepts) < 2 or not chunks:
        return 0

    concept_inputs = [
        RelationConceptInput(
            normalized_key=concept.normalized_key,
            canonical_name=concept.canonical_name,
        )
        for concept in concepts
    ]

    chunk_inputs = [
        RelationChunkInput(
            chunk_id=chunk.id,
            text=chunk.text,
        )
        for chunk in chunks
    ]

    candidates = RelationExtractor().extract(
        concepts=concept_inputs,
        chunks=chunk_inputs,
    )

    concept_ids = {
        concept.normalized_key: concept.id
        for concept in concepts
    }

    saved_count = 0

    for candidate in candidates:
        source_id = concept_ids.get(candidate.source_key)
        target_id = concept_ids.get(candidate.target_key)

        if source_id is None or target_id is None:
            continue

        if source_id == target_id:
            continue

        session.add(
            ConceptEdge(
                course_id=course_id,
                source_concept_id=source_id,
                target_concept_id=target_id,
                relation_type=candidate.relation_type,
                weight=candidate.weight,
                evidence_chunk_id=candidate.evidence_chunk_id,
                evidence_text=candidate.evidence_text,
                extraction_method=candidate.extraction_method,
            )
        )
        saved_count += 1

    session.flush()
    return saved_count
