
"""Persist extracted concepts and their source-level mentions."""

from __future__ import annotations

import json
from collections.abc import Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.content import TextChunk
from app.models.knowledge import Concept, ConceptMention
from app.services.nlp.concept_extractor import (
    ConceptExtractor,
    ConceptInput,
)


def persist_concepts(
    session: Session,
    course_id: int,
    lecture_id: int,
    chunks: Sequence[TextChunk],
) -> int:
    """Extract and persist concepts for chunks belonging to one material.

    Existing mentions for these chunks are replaced. Concepts and mentions
    belonging to other materials in the same course are preserved.
    """
    chunk_ids = [chunk.id for chunk in chunks]

    # Make this operation safe to repeat for the same chunks.
    if chunk_ids:
        session.execute(
            delete(ConceptMention).where(
                ConceptMention.chunk_id.in_(chunk_ids)
            )
        )
        session.flush()

    extractor = ConceptExtractor()

    inputs = [
        ConceptInput(
            chunk_id=chunk.id,
            text=chunk.text,
            heading_path=chunk.heading_path,
            modality="text",
        )
        for chunk in chunks
    ]

    candidates = extractor.extract(inputs)

    existing_concepts = session.scalars(
        select(Concept).where(Concept.course_id == course_id)
    ).all()

    concept_by_key = {
        concept.normalized_key: concept
        for concept in existing_concepts
    }

    for candidate in candidates:
        concept = concept_by_key.get(candidate.normalized_key)

        if concept is None:
            concept = Concept(
                course_id=course_id,
                canonical_name=candidate.canonical_name,
                normalized_key=candidate.normalized_key,
                aliases_json="[]",
                importance_score=candidate.importance_score,
                definition_snippet=candidate.definition_snippet,
                definition_chunk_id=candidate.definition_chunk_id,
                mention_count=0,
                modality_flags_json="[]",
                extraction_method=candidate.extraction_method,
            )
            session.add(concept)
            session.flush()
            concept_by_key[candidate.normalized_key] = concept

        # Merge aliases instead of overwriting information from other
        # materials or previous processing runs.
        try:
            old_aliases = json.loads(concept.aliases_json or "[]")
        except (TypeError, ValueError):
            old_aliases = []

        merged_aliases = sorted(
            set(old_aliases).union(candidate.aliases)
        )

        try:
            old_modalities = json.loads(
                concept.modality_flags_json or "[]"
            )
        except (TypeError, ValueError):
            old_modalities = []

        merged_modalities = sorted(
            set(old_modalities).union(candidate.modality_flags)
        )

        concept.aliases_json = json.dumps(merged_aliases)
        concept.modality_flags_json = json.dumps(merged_modalities)
        concept.importance_score = max(
            concept.importance_score,
            candidate.importance_score,
        )

        if candidate.definition_snippet:
            concept.definition_snippet = candidate.definition_snippet
            concept.definition_chunk_id = candidate.definition_chunk_id

        # Add source mentions with offsets relative to the original chunk.
        for mention in candidate.mentions:
            session.add(
                ConceptMention(
                    concept_id=concept.id,
                    chunk_id=mention.chunk_id,
                    lecture_id=lecture_id,
                    surface_form=mention.surface_form[:200],
                    span_start=mention.span_start,
                    span_end=mention.span_end,
                    is_definition=mention.is_definition,
                    confidence=mention.confidence,
                )
            )

    session.flush()

    # Update counts using all surviving mentions, including other materials.
    for concept in concept_by_key.values():
        count = session.scalar(
            select(func.count(ConceptMention.id)).where(
                ConceptMention.concept_id == concept.id
            )
        )
        concept.mention_count = count or 0

    # Remove concepts that no longer have any source mentions.
    orphaned = session.scalars(
        select(Concept).where(
            Concept.course_id == course_id,
            ~Concept.mentions.any(),
        )
    ).all()

    for concept in orphaned:
        session.delete(concept)

    session.flush()

    return len(candidates)
