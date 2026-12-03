
"""Lightweight concept extraction using frequency, TextRank, and rules."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Sequence


STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being",
    "by", "for", "from", "has", "have", "in", "into", "is", "it",
    "its", "of", "on", "or", "that", "the", "their", "this",
    "to", "was", "were", "which", "with", "we", "you", "your",
    "they", "these", "those", "can", "could", "should", "would",
    "will", "may", "might", "must", "not", "than", "then",
    "there", "here", "when", "where", "what", "who", "how",
    "also", "such", "using", "used", "use", "uses", "based",
    "example", "examples", "following", "above", "below",
    "figure", "table", "one", "two", "first", "second", "new",
    "many", "some", "helps", "help", "support", "supports",
    "enable", "enables", "allow", "allows", "learn", "learns",
    "process", "processes", "provide", "provides", "include",
    "includes", "including", "make", "makes", "show", "shows",
    "describe", "describes", "perform", "performs",
    "divides", "called", "converts", "assigns", "identifies",
    "finds", "represent", "represents", "while", "assume",
    "generate", "generates", "indicate", "indicates", "requires",
    "contains", "contain",
}

GENERIC_TERMS = {
    "introduction", "conclusion", "overview", "summary",
    "chapter", "section", "lecture", "topic", "information",
    "method", "methods", "result", "results", "thing", "things",
    "field", "approach", "approaches", "system", "systems",
}

# Recognized acronyms are allowed even when they are short or uppercase.
# This list is deliberately conservative and can be extended as needed.
TECHNICAL_ACRONYMS = {
    "ai", "ml", "nlp", "ir", "ocr", "api", "cpu", "gpu",
    "cnn", "rnn", "lstm", "bert", "gpt", " svm", " gan",
    "llm", "rag", "sql", "xml", "html", "json", "faiss",
}

# Common technical single-word concepts. Other single words need stronger
# evidence from a definition or heading to be retained.
TECHNICAL_SINGLE_WORDS = {
    "algorithm", "algorithms", "architecture", "architectures",
    "classification", "classifier", "classifiers", "clustering",
    "dataset", "datasets", "embedding", "embeddings",
    "evaluation", "feature", "features", "framework",
    "frameworks", "generation", "inference", "learning",
    "linguistics", "machine", "model", "models", "neural",
    "network", "networks", "optimization", "parsing",
    "representation", "representations", "retrieval",
    "semantic", "semantics", "token", "tokens", "training",
    "transformer", "transformers", "vector", "vectors",
}

DEFINITION_PATTERNS = (
    re.compile(r"\b(.{0,100}?)\s+is defined as\b", re.I),
    re.compile(r"\b(.{0,100}?)\s+refers to\b", re.I),
    re.compile(r"\b(.{0,100}?)\s+is known as\b", re.I),
    re.compile(r"\b(.{0,100}?)\s+is a\b", re.I),
    re.compile(r"\b(.{0,100}?)\s+is an\b", re.I),
)


@dataclass(frozen=True)
class ConceptInput:
    """Text and provenance supplied by a stored TextChunk."""

    chunk_id: int
    text: str
    heading_path: str | None = None
    modality: str = "text"


@dataclass
class ConceptMentionCandidate:
    chunk_id: int
    surface_form: str
    span_start: int
    span_end: int
    is_definition: bool = False
    confidence: float = 0.0


@dataclass
class ConceptCandidate:
    canonical_name: str
    normalized_key: str
    aliases: list[str] = field(default_factory=list)
    importance_score: float = 0.0
    definition_snippet: str | None = None
    definition_chunk_id: int | None = None
    mention_count: int = 0
    modality_flags: list[str] = field(default_factory=list)
    extraction_method: str = "tfidf_textrank_rules"
    mentions: list[ConceptMentionCandidate] = field(default_factory=list)


class ConceptExtractor:
    """Extract candidate concepts with conservative lexical filtering."""

    def __init__(
        self,
        max_phrase_tokens: int = 4,
        min_score: float = 0.12,
    ) -> None:
        if max_phrase_tokens < 1:
            raise ValueError("max_phrase_tokens must be positive")
        if not 0.0 <= min_score <= 1.0:
            raise ValueError("min_score must be between 0 and 1")

        self.max_phrase_tokens = max_phrase_tokens
        self.min_score = min_score

    @staticmethod
    def _normalize(text: str) -> str:
        return " ".join(re.findall(r"[a-z0-9]+", text.lower()))

    @staticmethod
    def _tokens(text: str) -> list[tuple[str, int, int, str]]:
        return [
            (
                match.group().lower(),
                match.start(),
                match.end(),
                match.group(),
            )
            for match in re.finditer(
                r"\b[A-Za-z][A-Za-z0-9_-]*\b", text
            )
        ]

    @staticmethod
    def _is_valid_token(word: str, original: str) -> bool:
        """Reject likely OCR noise without rejecting known acronyms."""
        if word in TECHNICAL_ACRONYMS:
            return True

        # Unknown all-uppercase tokens are often OCR fragments or labels.
        if original.isupper():
            return False

        # Very short lowercase fragments are not useful standalone terms.
        if len(word) < 4:
            return False

        letters = [char for char in word if char.isalpha()]
        vowels = sum(char in "aeiou" for char in letters)

        # Reject strings with no vowels or an implausibly low vowel ratio.
        if len(letters) >= 3 and vowels == 0:
            return False

        if len(letters) >= 5 and vowels / len(letters) < 0.20:
            return False

        # Repeated character runs are a common OCR corruption pattern.
        if re.search(r"(.)\1{2,}", word):
            return False

        return True

    def _candidate_phrases(
        self,
        text: str,
        definition_terms: set[str] | None = None,
        heading_terms: set[str] | None = None,
    ) -> list[tuple[str, int, int]]:
        tokens = self._tokens(text)
        candidates: list[tuple[str, int, int]] = []
        definition_terms = definition_terms or set()
        heading_terms = heading_terms or set()

        for start in range(len(tokens)):
            first, _, _, original = tokens[start]

            if first in STOPWORDS:
                continue

            for size in range(1, self.max_phrase_tokens + 1):
                end_index = start + size
                if end_index > len(tokens):
                    break

                phrase_tokens = tokens[start:end_index]
                words = [item[0] for item in phrase_tokens]
                originals = [item[3] for item in phrase_tokens]

                if any(word in STOPWORDS for word in words):
                    break

                if not all(
                    self._is_valid_token(word, raw)
                    for word, raw in zip(words, originals)
                ):
                    break

                phrase = " ".join(words)

                if phrase in GENERIC_TERMS:
                    continue

                # Avoid unrestricted single-word concept generation.
                if size == 1:
                    is_supported = (
                        phrase in TECHNICAL_SINGLE_WORDS
                        or phrase in TECHNICAL_ACRONYMS
                        or phrase in definition_terms
                        or phrase in heading_terms
                    )
                    if not is_supported:
                        continue

                candidates.append(
                    (
                        phrase,
                        phrase_tokens[0][1],
                        phrase_tokens[-1][2],
                    )
                )

        return candidates

    @staticmethod
    def _definition_terms(text: str) -> set[str]:
        terms: set[str] = set()

        for pattern in DEFINITION_PATTERNS:
            for match in pattern.finditer(text):
                prefix = match.group(1).strip(" ,:;-")
                words = re.findall(
                    r"\b[A-Za-z][A-Za-z0-9_-]*\b", prefix
                )

                if words:
                    terms.add(" ".join(words[-4:]).lower())

        return terms

    @staticmethod
    def _textrank(
        sentence_candidates: list[set[str]],
        iterations: int = 15,
        damping: float = 0.85,
    ) -> dict[str, float]:
        graph: dict[str, Counter[str]] = defaultdict(Counter)

        for candidates in sentence_candidates:
            terms = sorted(candidates)

            for i, left in enumerate(terms):
                for right in terms[i + 1:]:
                    graph[left][right] += 1
                    graph[right][left] += 1

        if not graph:
            return {}

        nodes = list(graph)
        scores = {node: 1.0 for node in nodes}

        for _ in range(iterations):
            updated: dict[str, float] = {}

            for node in nodes:
                rank = 1.0 - damping

                for neighbor, weight in graph[node].items():
                    total_weight = sum(graph[neighbor].values())

                    if total_weight:
                        rank += (
                            damping
                            * scores[neighbor]
                            * weight
                            / total_weight
                        )

                updated[node] = rank

            scores = updated

        maximum = max(scores.values(), default=1.0)

        return {
            node: score / maximum
            for node, score in scores.items()
        }

    @staticmethod
    def _remove_nested_mentions(
        mentions: dict[str, list[ConceptMentionCandidate]],
        definition_data: dict[str, tuple[str, int]],
        structural_scores: Counter[str],
    ) -> None:
        """Remove phrases that only occur inside longer extracted phrases."""
        keys = list(mentions)
        to_remove: set[str] = set()

        for short_key in keys:
            # Preserve meaningful multiword concepts.
            if len(short_key.split()) > 1:
                continue
            # Preserve terms explicitly supported by definitions/headings.
            if short_key in definition_data or structural_scores[short_key]:
                continue

            short_mentions = mentions[short_key]
            if not short_mentions:
                continue

            all_nested = True

            for short in short_mentions:
                contained = False

                for long_key in keys:
                    if len(long_key) <= len(short_key):
                        continue

                    for long in mentions[long_key]:
                        if (
                            long.chunk_id == short.chunk_id
                            and long.span_start <= short.span_start
                            and long.span_end >= short.span_end
                            and (
                                long.span_start < short.span_start
                                or long.span_end > short.span_end
                            )
                        ):
                            contained = True
                            break

                    if contained:
                        break

                if not contained:
                    all_nested = False
                    break

            if all_nested:
                to_remove.add(short_key)

        for key in to_remove:
            mentions.pop(key, None)

    def extract(
        self, chunks: Sequence[ConceptInput]
    ) -> list[ConceptCandidate]:
        """Extract ranked concepts while retaining exact source provenance."""
        if not chunks:
            return []

        document_frequency: Counter[str] = Counter()
        term_frequency: Counter[str] = Counter()
        mentions: dict[str, list[ConceptMentionCandidate]] = defaultdict(list)
        aliases: dict[str, Counter[str]] = defaultdict(Counter)
        modality_flags: dict[str, set[str]] = defaultdict(set)
        definition_data: dict[str, tuple[str, int]] = {}
        sentence_graph: list[set[str]] = []
        structural_scores: Counter[str] = Counter()

        for chunk in chunks:
            text = chunk.text or ""
            chunk_terms: set[str] = set()
            definition_terms = self._definition_terms(text)

            heading = self._normalize(chunk.heading_path or "")
            heading_terms = set(heading.split())

            for sentence_match in re.finditer(r"[^.!?\n]+", text):
                sentence = sentence_match.group().strip()
                sentence_offset = sentence_match.start()

                if not sentence:
                    continue

                sentence_terms: set[str] = set()

                for phrase, start, end in self._candidate_phrases(
                    sentence,
                    definition_terms=definition_terms,
                    heading_terms=heading_terms,
                ):
                    key = self._normalize(phrase)

                    if not key:
                        continue

                    absolute_start = sentence_offset + start
                    absolute_end = sentence_offset + end
                    original_surface = text[absolute_start:absolute_end]

                    is_definition = any(
                        key == term
                        or key.endswith(" " + term)
                        or term.endswith(" " + key)
                        for term in definition_terms
                    )

                    confidence = 0.90 if is_definition else 0.70

                    mentions[key].append(
                        ConceptMentionCandidate(
                            chunk_id=chunk.chunk_id,
                            surface_form=original_surface,
                            span_start=absolute_start,
                            span_end=absolute_end,
                            is_definition=is_definition,
                            confidence=confidence,
                        )
                    )

                    aliases[key][original_surface] += 1
                    modality_flags[key].add(chunk.modality)
                    chunk_terms.add(key)
                    sentence_terms.add(key)

                    if is_definition and key not in definition_data:
                        definition_data[key] = (
                            text[:500],
                            chunk.chunk_id,
                        )

                    if heading and (
                        key in heading or heading in key
                    ):
                        structural_scores[key] += 1

                if sentence_terms:
                    sentence_graph.append(sentence_terms)

            term_frequency.update(chunk_terms)
            document_frequency.update(chunk_terms)

        if not mentions:
            return []

        self._remove_nested_mentions(
            mentions,
            definition_data,
            structural_scores,
        )

        if not mentions:
            return []

        # Chunk-frequency/IDF proxy: counts chunk presence rather than
        # conventional within-document term frequency.
        total_chunks = max(len(chunks), 1)
        tfidf_scores: dict[str, float] = {}

        for key, count in term_frequency.items():
            if key not in mentions:
                continue

            df = document_frequency[key]
            tfidf_scores[key] = count * (
                math.log((total_chunks + 1) / (df + 1)) + 1
            )

        max_tfidf = max(tfidf_scores.values(), default=1.0)

        tfidf_scores = {
            key: value / max_tfidf
            for key, value in tfidf_scores.items()
        }

        # Rebuild the sentence graph using only surviving candidates.
        filtered_graph = [
            terms.intersection(mentions.keys())
            for terms in sentence_graph
        ]

        textrank_scores = self._textrank(filtered_graph)

        candidates: list[ConceptCandidate] = []

        for key, concept_mentions in mentions.items():
            rank_score = textrank_scores.get(key, 0.0)
            tfidf_score = tfidf_scores.get(key, 0.0)

            definition_bonus = (
                1.0 if key in definition_data else 0.0
            )
            heading_bonus = min(
                structural_scores[key] / total_chunks,
                1.0,
            )

            score = (
                0.40 * tfidf_score
                + 0.30 * rank_score
                + 0.20 * definition_bonus
                + 0.10 * heading_bonus
            )

            score = round(min(score, 1.0), 4)

            if score < self.min_score:
                continue

            most_common_alias = aliases[key].most_common(1)[0][0]
            definition = definition_data.get(key)

            candidates.append(
                ConceptCandidate(
                    canonical_name=most_common_alias,
                    normalized_key=key,
                    aliases=sorted(aliases[key].keys()),
                    importance_score=score,
                    definition_snippet=(
                        definition[0] if definition else None
                    ),
                    definition_chunk_id=(
                        definition[1] if definition else None
                    ),
                    mention_count=len(concept_mentions),
                    modality_flags=sorted(modality_flags[key]),
                    mentions=concept_mentions,
                )
            )

        candidates.sort(
            key=lambda item: (
                item.importance_score,
                item.mention_count,
                item.normalized_key,
            ),
            reverse=True,
        )

        return candidates
