
"""Sentence-aware text chunking with source character offsets."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import spacy
from spacy.language import Language


@dataclass(frozen=True)
class ChunkSpan:
    """A text chunk with offsets relative to its original source text."""

    chunk_index: int
    char_start: int
    char_end: int
    token_count: int
    text: str


@lru_cache(maxsize=1)
def _load_sentence_pipeline() -> Language:
    """Load a lightweight English sentence-boundary pipeline."""
    nlp = spacy.blank("en")
    nlp.add_pipe("sentencizer")
    return nlp


class TextChunker:
    """Create sentence-aligned chunks while retaining source offsets."""

    def __init__(
        self,
        min_tokens: int = 180,
        max_tokens: int = 280,
        overlap_tokens: int = 35,
    ) -> None:
        if min_tokens < 1:
            raise ValueError("min_tokens must be positive")
        if max_tokens < min_tokens:
            raise ValueError("max_tokens must be >= min_tokens")
        if overlap_tokens < 0 or overlap_tokens >= max_tokens:
            raise ValueError("overlap_tokens must be between 0 and max_tokens")

        self.min_tokens = min_tokens
        self.max_tokens = max_tokens
        self.overlap_tokens = overlap_tokens
        self.nlp = _load_sentence_pipeline()

    def chunk(self, text: str) -> list[ChunkSpan]:
        """Split source text into chunks without changing its character offsets."""
        if not text or not text.strip():
            return []

        doc = self.nlp(text)

        # Each unit normally represents one complete sentence.
        # Exception: unusually long sentences are divided at token boundaries.
        units: list[tuple[int, int, int]] = []

        for sentence in doc.sents:
            tokens = [token for token in sentence if not token.is_space]
            if not tokens:
                continue

            if len(tokens) <= self.max_tokens:
                units.append(
                    (
                        tokens[0].idx,
                        tokens[-1].idx + len(tokens[-1].text),
                        len(tokens),
                    )
                )
                continue

            # Avoid producing a single chunk larger than max_tokens.
            for offset in range(0, len(tokens), self.max_tokens):
                batch = tokens[offset : offset + self.max_tokens]
                units.append(
                    (
                        batch[0].idx,
                        batch[-1].idx + len(batch[-1].text),
                        len(batch),
                    )
                )

        if not units:
            return []

        chunks: list[ChunkSpan] = []
        start_unit = 0

        while start_unit < len(units):
            end_unit = start_unit
            token_total = 0

            # Add complete sentence units until the maximum is reached.
            while end_unit < len(units):
                next_count = units[end_unit][2]
                if token_total + next_count > self.max_tokens:
                    break
                token_total += next_count
                end_unit += 1

            # Every individual unit is at most max_tokens.
            if end_unit == start_unit:
                end_unit += 1
                token_total = units[start_unit][2]

            char_start = units[start_unit][0]
            char_end = units[end_unit - 1][1]

            chunks.append(
                ChunkSpan(
                    chunk_index=len(chunks),
                    char_start=char_start,
                    char_end=char_end,
                    token_count=token_total,
                    text=text[char_start:char_end],
                )
            )

            if end_unit >= len(units):
                break

            # Retain complete previous sentences up to the overlap target.
            # Sentence boundaries take priority over an exact token overlap.
            next_start = end_unit
            overlap_total = 0

            while next_start > start_unit:
                previous_count = units[next_start - 1][2]
                # Always preserve at least one complete previous sentence.
                if overlap_total > 0 and (
                    overlap_total + previous_count > self.overlap_tokens
                ):
                    break
                overlap_total += previous_count
                next_start -= 1

            # Always make forward progress, even when the last sentence
            # is longer than the requested overlap.
            start_unit = max(start_unit + 1, next_start)

        return chunks
