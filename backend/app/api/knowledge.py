
"""Course concept and knowledge graph REST endpoints."""

from __future__ import annotations

import json

from flask import Blueprint, current_app
from sqlalchemy import select

from app.api.errors import ApiError, success_response
from app.db import get_db_session
from app.models.content import TextChunk
from app.models.course import Course
from app.models.knowledge import Concept, ConceptEdge, ConceptMention


knowledge_bp = Blueprint("knowledge", __name__, url_prefix="/api")


def _json_list(value: str | None) -> list:
    try:
        result = json.loads(value or "[]")
        return result if isinstance(result, list) else []
    except (TypeError, ValueError):
        return []


@knowledge_bp.get("/courses/<int:course_id>/concepts")
def list_course_concepts(course_id: int):
    session = get_db_session(current_app)

    if session.get(Course, course_id) is None:
        raise ApiError(
            f"Course {course_id} not found.",
            status_code=404,
            code="NOT_FOUND",
        )

    concepts = session.scalars(
        select(Concept)
        .where(Concept.course_id == course_id)
        .order_by(Concept.importance_score.desc())
    ).all()

    return success_response({
        "course_id": course_id,
        "total": len(concepts),
        "concepts": [
            {
                "id": concept.id,
                "name": concept.canonical_name,
                "normalized_key": concept.normalized_key,
                "aliases": _json_list(concept.aliases_json),
                "importance_score": concept.importance_score,
                "definition": concept.definition_snippet,
                "definition_chunk_id": concept.definition_chunk_id,
                "mention_count": concept.mention_count,
                "modalities": _json_list(concept.modality_flags_json),
                "extraction_method": concept.extraction_method,
            }
            for concept in concepts
        ],
    })


@knowledge_bp.get("/concepts/<int:concept_id>")
def get_concept(concept_id: int):
    session = get_db_session(current_app)
    concept = session.get(Concept, concept_id)

    if concept is None:
        raise ApiError(
            f"Concept {concept_id} not found.",
            status_code=404,
            code="NOT_FOUND",
        )

    mentions = session.scalars(
        select(ConceptMention)
        .where(ConceptMention.concept_id == concept_id)
        .order_by(ConceptMention.id)
    ).all()

    mention_items = []

    for mention in mentions:
        chunk = session.get(TextChunk, mention.chunk_id)

        mention_items.append({
            "mention_id": mention.id,
            "chunk_id": mention.chunk_id,
            "lecture_id": mention.lecture_id,
            "surface_form": mention.surface_form,
            "span_start": mention.span_start,
            "span_end": mention.span_end,
            "is_definition": mention.is_definition,
            "confidence": mention.confidence,
            "source_text": chunk.text if chunk else None,
            "page_number": chunk.page_number if chunk else None,
            "heading_path": chunk.heading_path if chunk else None,
            "start_time_sec": chunk.start_time_sec if chunk else None,
            "end_time_sec": chunk.end_time_sec if chunk else None,
        })

    return success_response({
        "id": concept.id,
        "course_id": concept.course_id,
        "name": concept.canonical_name,
        "normalized_key": concept.normalized_key,
        "aliases": _json_list(concept.aliases_json),
        "importance_score": concept.importance_score,
        "definition": concept.definition_snippet,
        "definition_chunk_id": concept.definition_chunk_id,
        "mention_count": concept.mention_count,
        "modalities": _json_list(concept.modality_flags_json),
        "extraction_method": concept.extraction_method,
        "mentions": mention_items,
    })


@knowledge_bp.get("/courses/<int:course_id>/graph")
def get_course_graph(course_id: int):
    session = get_db_session(current_app)

    if session.get(Course, course_id) is None:
        raise ApiError(
            f"Course {course_id} not found.",
            status_code=404,
            code="NOT_FOUND",
        )

    concepts = session.scalars(
        select(Concept).where(Concept.course_id == course_id)
    ).all()

    edges = session.scalars(
        select(ConceptEdge).where(ConceptEdge.course_id == course_id)
    ).all()

    nodes = [
        {
            "id": str(concept.id),
            "concept_id": concept.id,
            "label": concept.canonical_name,
            "importance_score": concept.importance_score,
            "mention_count": concept.mention_count,
            "definition": concept.definition_snippet,
        }
        for concept in concepts
    ]

    links = [
        {
            "id": str(edge.id),
            "source": str(edge.source_concept_id),
            "target": str(edge.target_concept_id),
            "relation_type": edge.relation_type,
            "weight": edge.weight,
            "evidence_chunk_id": edge.evidence_chunk_id,
            "evidence_text": edge.evidence_text,
        }
        for edge in edges
    ]

    return success_response({
        "course_id": course_id,
        "node_count": len(nodes),
        "edge_count": len(links),
        "nodes": nodes,
        "edges": links,
    })
