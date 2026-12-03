
from app.services.nlp.text_chunker import TextChunker


def test_empty_text_returns_no_chunks():
    assert TextChunker().chunk("") == []
    assert TextChunker().chunk("   ") == []


def test_chunks_preserve_exact_source_offsets():
    text = " ".join(
        f"Sentence {i} explains an important NLP concept."
        for i in range(1, 31)
    )

    chunks = TextChunker(
        min_tokens=20,
        max_tokens=60,
        overlap_tokens=10,
    ).chunk(text)

    assert chunks

    for chunk in chunks:
        assert chunk.text == text[chunk.char_start:chunk.char_end]
        assert chunk.char_start < chunk.char_end
        assert chunk.token_count > 0


def test_chunks_respect_maximum_token_limit():
    text = " ".join(
        f"Sentence {i} explains language processing."
        for i in range(1, 61)
    )

    chunks = TextChunker(
        min_tokens=20,
        max_tokens=50,
        overlap_tokens=10,
    ).chunk(text)

    assert chunks
    assert all(chunk.token_count <= 50 for chunk in chunks)


def test_sentence_overlap_is_preserved():
    text = " ".join(
        f"Sentence number {i} explains NLP."
        for i in range(1, 31)
    )

    chunks = TextChunker(
        min_tokens=10,
        max_tokens=30,
        overlap_tokens=5,
    ).chunk(text)

    assert len(chunks) > 1
    assert chunks[0].char_end > chunks[1].char_start


def test_long_sentence_is_split_at_token_limit():
    text = " ".join(["language"] * 75) + "."

    chunks = TextChunker(
        min_tokens=10,
        max_tokens=30,
        overlap_tokens=5,
    ).chunk(text)

    assert len(chunks) >= 3
    assert all(chunk.token_count <= 30 for chunk in chunks)
