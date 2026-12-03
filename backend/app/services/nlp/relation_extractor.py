
"""Extract explicit, evidence-backed relationships between course concepts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import combinations
from typing import Sequence


@dataclass(frozen=True)
class RelationConceptInput:
    normalized_key: str
    canonical_name: str


@dataclass(frozen=True)
class RelationChunkInput:
    chunk_id: int
    text: str


@dataclass(frozen=True)
class RelationCandidate:
    source_key: str
    target_key: str
    relation_type: str
    weight: float
    evidence_chunk_id: int
    evidence_text: str
    extraction_method: str = "lexical_patterns"


class RelationExtractor:
    """Extract typed relationships using explicit lexical evidence."""

    SUBFIELD_OF_PATTERN = re.compile(
        r"\b(?:is|are|was|were)\s+"
        r"(?:(?:a|an|the)\s+)?"
        r"(?:subfield|field|branch|area|discipline)\s+of\s*$",
        re.I,
    )

    IS_A_PATTERN = re.compile(
        r"\b(?:is|are|was|were)\s+"
        r"(?:(?:a|an|the)\s+)?"
        r"(?:type|kind|form|category|instance)\s+of\s*$",
        re.I,
    )

    PART_OF_PATTERN = re.compile(
        r"\b(?:is|are|was|were)\s+"
        r"(?:(?:a|an|the)\s+)?"
        r"(?:part|component|member|subcomponent)\s+of\s*$",
        re.I,
    )

    REQUIRES_PATTERN = re.compile(
        r"\b(?:requires?|needs?|depends\s+on|relies\s+on)\s*$",
        re.I,
    )

    REQUIRED_FOR_PATTERN = re.compile(
        r"\b(?:is|are|was|were)\s+"
        r"(?:required|needed|necessary)\s+for\s*$",
        re.I,
    )

    CONSISTS_OF_PATTERN = re.compile(
        r"\b(?:consists?\s+of|comprises?|contains?|"
        r"is\s+made\s+up\s+of|is\s+composed\s+of|"
        r"is\s+comprised\s+of)\s*$",
        re.I,
    )

    BELONGS_TO_PATTERN = re.compile(
        r"\b(?:belongs?\s+to|is\s+included\s+in)\s*$",
        re.I,
    )

    def __init__(self, max_gap_chars: int = 100) -> None:
        self.max_gap_chars = max_gap_chars

    @staticmethod
    def _find_occurrences(
        text: str,
        concepts: Sequence[RelationConceptInput],
    ) -> list[tuple[int, int, RelationConceptInput]]:
        occurrences = []

        for concept in concepts:
            key = concept.normalized_key.strip()
            if not key:
                continue

            pattern = re.compile(
                r"(?<!\w)" + re.escape(key) + r"(?!\w)",
                re.I,
            )

            for match in pattern.finditer(text):
                occurrences.append((match.start(), match.end(), concept))

        # Prefer longer concept phrases when spans overlap.
        occurrences.sort(
            key=lambda item: (item[0], -(item[1] - item[0]))
        )

        filtered = []
        occupied_until = -1

        for occurrence in occurrences:
            start, end, _ = occurrence
            if start < occupied_until:
                continue

            filtered.append(occurrence)
            occupied_until = end

        return filtered

    @staticmethod
    def _would_create_cycle(
        adjacency: dict[str, set[str]],
        source: str,
        target: str,
    ) -> bool:
        stack = [target]
        visited = set()

        while stack:
            node = stack.pop()

            if node == source:
                return True

            if node in visited:
                continue

            visited.add(node)
            stack.extend(adjacency.get(node, set()))

        return False

    def _classify(
        self,
        between: str,
        left_key: str,
        right_key: str,
    ) -> tuple[str, str, str, float] | None:
        """Return source, target, relation type and weight."""

        if len(between) > self.max_gap_chars:
            return None

        # X is a field/branch/area of Y.
        if self.SUBFIELD_OF_PATTERN.search(between):
            return left_key, right_key, "SUBFIELD_OF", 0.90

        # X is a type/kind/form/category of Y.
        if self.IS_A_PATTERN.search(between):
            return left_key, right_key, "IS_A", 0.85

        # X is a part/component of Y.
        if self.PART_OF_PATTERN.search(between):
            return left_key, right_key, "PART_OF", 0.85

        # X requires Y: Y is a prerequisite of X.
        if self.REQUIRES_PATTERN.search(between):
            return right_key, left_key, "PREREQUISITE_OF", 0.90

        # X is required for Y: X is a prerequisite of Y.
        if self.REQUIRED_FOR_PATTERN.search(between):
            return left_key, right_key, "PREREQUISITE_OF", 0.90

        # X consists of Y: Y is part of X.
        if self.CONSISTS_OF_PATTERN.search(between):
            return right_key, left_key, "PART_OF", 0.85

        # X belongs to Y: X is part of Y.
        if self.BELONGS_TO_PATTERN.search(between):
            return left_key, right_key, "PART_OF", 0.85

        # No explicit evidence means no relationship.
        return None

    def extract(
        self,
        concepts: Sequence[RelationConceptInput],
        chunks: Sequence[RelationChunkInput],
    ) -> list[RelationCandidate]:
        if not concepts or not chunks:
            return []

        results: dict[
            tuple[str, str, str], RelationCandidate
        ] = {}

        prerequisite_graph: dict[str, set[str]] = {}

        for chunk in chunks:
            for sentence_match in re.finditer(r"[^.!?\n]+", chunk.text):
                sentence = sentence_match.group().strip()

                if not sentence:
                    continue

                occurrences = self._find_occurrences(
                    sentence, concepts
                )

                if len(occurrences) < 2:
                    continue

                for left, right in combinations(occurrences, 2):
                    left_start, left_end, left_concept = left
                    right_start, right_end, right_concept = right

                    left_key = left_concept.normalized_key
                    right_key = right_concept.normalized_key

                    if left_key == right_key:
                        continue

                    between = sentence[left_end:right_start]

                    classified = self._classify(
                        between,
                        left_key,
                        right_key,
                    )

                    if classified is None:
                        continue

                    source, target, relation_type, weight = classified

                    # Prevent cycles in prerequisite relationships.
                    if relation_type == "PREREQUISITE_OF":
                        if self._would_create_cycle(
                            prerequisite_graph,
                            source,
                            target,
                        ):
                            continue

                        prerequisite_graph.setdefault(
                            source, set()
                        ).add(target)

                    candidate = RelationCandidate(
                        source_key=source,
                        target_key=target,
                        relation_type=relation_type,
                        weight=weight,
                        evidence_chunk_id=chunk.chunk_id,
                        evidence_text=sentence[:1000],
                    )

                    key = (source, target, relation_type)
                    previous = results.get(key)

                    if (
                        previous is None
                        or candidate.weight > previous.weight
                    ):
                        results[key] = candidate

        return list(results.values())
