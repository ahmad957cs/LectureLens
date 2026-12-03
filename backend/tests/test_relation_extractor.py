
from app.services.nlp.relation_extractor import (
    RelationChunkInput,
    RelationConceptInput,
    RelationExtractor,
)


def make_concepts(*names):
    return [
        RelationConceptInput(
            normalized_key=name.lower(),
            canonical_name=name,
        )
        for name in names
    ]


def test_extracts_subfield_of_relationship():
    concepts = make_concepts(
        "natural language processing",
        "artificial intelligence",
    )
    chunks = [
        RelationChunkInput(
            1,
            "Natural language processing is a field of artificial intelligence.",
        )
    ]

    relations = RelationExtractor().extract(concepts, chunks)

    assert any(
        item.relation_type == "SUBFIELD_OF"
        and item.source_key == "natural language processing"
        and item.target_key == "artificial intelligence"
        for item in relations
    )


def test_extracts_part_of_relationship():
    concepts = make_concepts("neural network", "deep learning")
    chunks = [
        RelationChunkInput(
            2,
            "Neural network is a component of deep learning.",
        )
    ]

    relations = RelationExtractor().extract(concepts, chunks)

    assert any(
        item.relation_type == "PART_OF"
        and item.source_key == "neural network"
        and item.target_key == "deep learning"
        for item in relations
    )


def test_requires_reverses_prerequisite_direction():
    concepts = make_concepts("deep learning", "linear algebra")
    chunks = [
        RelationChunkInput(
            3,
            "Deep learning requires linear algebra.",
        )
    ]

    relations = RelationExtractor().extract(concepts, chunks)

    assert any(
        item.relation_type == "PREREQUISITE_OF"
        and item.source_key == "linear algebra"
        and item.target_key == "deep learning"
        for item in relations
    )


def test_prerequisite_cycles_are_rejected():
    concepts = make_concepts("concept a", "concept b")
    chunks = [
        RelationChunkInput(
            1, "Concept A requires Concept B."
        ),
        RelationChunkInput(
            2, "Concept B requires Concept A."
        ),
    ]

    relations = RelationExtractor().extract(concepts, chunks)

    prerequisites = [
        item for item in relations
        if item.relation_type == "PREREQUISITE_OF"
    ]

    assert len(prerequisites) == 1


def test_unrelated_cooccurrence_does_not_create_relationship():
    concepts = make_concepts("machine learning", "data mining")
    chunks = [
        RelationChunkInput(
            9,
            "Machine learning is frequently discussed alongside data mining.",
        )
    ]

    relations = RelationExtractor().extract(concepts, chunks)

    assert relations == []
