
from app.services.nlp.concept_extractor import (
    ConceptExtractor,
    ConceptInput,
)


def test_empty_input_returns_no_concepts():
    assert ConceptExtractor().extract([]) == []


def test_extracts_technical_concepts():
    chunks = [
        ConceptInput(
            chunk_id=1,
            text=(
                "Natural language processing is a field of artificial "
                "intelligence. Machine learning helps computers process "
                "human language."
            ),
            heading_path="Natural Language Processing",
        ),
        ConceptInput(
            chunk_id=2,
            text=(
                "Machine learning is defined as a method that enables "
                "computers to learn from data. Natural language processing "
                "uses machine learning techniques."
            ),
        ),
    ]

    concepts = ConceptExtractor().extract(chunks)
    keys = {concept.normalized_key for concept in concepts}

    assert "natural language processing" in keys
    assert "machine learning" in keys


def test_concepts_preserve_chunk_provenance():
    chunks = [
        ConceptInput(
            chunk_id=42,
            text="Information retrieval finds relevant documents.",
        )
    ]

    concepts = ConceptExtractor().extract(chunks)
    retrieval = next(
        item for item in concepts
        if item.normalized_key == "information retrieval"
    )

    assert retrieval.mentions
    assert retrieval.mentions[0].chunk_id == 42
    assert retrieval.mentions[0].surface_form == "Information retrieval"
    assert retrieval.mentions[0].span_start == 0


def test_definition_signal_is_recorded():
    chunks = [
        ConceptInput(
            chunk_id=7,
            text=(
                "Machine learning is defined as a method for learning "
                "patterns from data."
            ),
        )
    ]

    concepts = ConceptExtractor().extract(chunks)
    machine_learning = next(
        item for item in concepts
        if item.normalized_key == "machine learning"
    )

    assert machine_learning.definition_chunk_id == 7
    assert machine_learning.definition_snippet is not None


def test_importance_scores_are_bounded_and_sorted():
    chunks = [
        ConceptInput(
            chunk_id=1,
            text=(
                "Deep learning uses neural networks. Neural networks "
                "learn representations. Deep learning supports NLP."
            ),
        ),
        ConceptInput(
            chunk_id=2,
            text=(
                "Natural language processing uses deep learning "
                "and neural networks."
            ),
        ),
    ]

    concepts = ConceptExtractor().extract(chunks)
    scores = [item.importance_score for item in concepts]

    assert all(0.0 <= score <= 1.0 for score in scores)
    assert scores == sorted(scores, reverse=True)

def test_prefers_meaningful_longer_concepts():
    chunks = [
        ConceptInput(
            chunk_id=10,
            text=(
                "Natural language processing helps computers "
                "understand human language."
            ),
        )
    ]

    concepts = ConceptExtractor().extract(chunks)
    keys = {item.normalized_key for item in concepts}

    assert "natural language processing" in keys


def test_filters_ocr_noise_and_malformed_tokens():
    chunks = [
        ConceptInput(
            chunk_id=11,
            text=(
                "Natural language processing is useful. "
                "GQZ qxv 12345 AINN zzxx."
            ),
        )
    ]

    concepts = ConceptExtractor().extract(chunks)
    keys = {item.normalized_key for item in concepts}

    assert "natural language processing" in keys
    assert "gqz" not in keys
    assert "qxv" not in keys
    assert "zzxx" not in keys


def test_filters_generic_single_word_candidates():
    chunks = [
        ConceptInput(
            chunk_id=12,
            text=(
                "Information retrieval is an important method. "
                "The system provides useful information and results."
            ),
        )
    ]

    concepts = ConceptExtractor().extract(chunks)
    keys = {item.normalized_key for item in concepts}

    assert "information retrieval" in keys
    assert "method" not in keys
    assert "information" not in keys
    assert "results" not in keys
