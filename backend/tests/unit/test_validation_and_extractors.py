"""Phase 2 unit tests: upload security validation and multimodal extractors."""

from __future__ import annotations

import io
import math
import struct
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
from werkzeug.datastructures import FileStorage

from app.config import AppConfig
from app.services.ingestion.exceptions import (
    CorruptedMediaError,
    TransientIngestionError,
    UnsupportedFormatError,
    UploadValidationError,
)
from app.services.ingestion.extractors import (
    AudioVideoTranscriber,
    DocxExtractor,
    PdfExtractor,
    SubtitleExtractor,
    TextExtractor,
)
from app.services.ingestion.validation import validate_and_stage_upload
from app.services.model_registry import ModelRegistry


def _make_wav_bytes(duration_sec: float = 0.4, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n_frames = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        samples = bytearray()
        for i in range(n_frames):
            val = int(12000 * math.sin(2 * math.pi * 440.0 * i / sample_rate))
            samples.extend(struct.pack("<h", val))
        wf.writeframes(bytes(samples))
    return buf.getvalue()


def test_upload_validation_rejects_disallowed_and_corrupted_files(tmp_path: Path) -> None:
    upload_root = tmp_path / "uploads"

    # Disallowed extension
    with pytest.raises(UploadValidationError) as exc:
        validate_and_stage_upload(
            FileStorage(stream=io.BytesIO(b"calc"), filename="payload.exe"),
            course_id=1,
            upload_root=upload_root,
        )
    assert exc.value.status_code == 415

    # Empty file
    with pytest.raises(UploadValidationError) as exc:
        validate_and_stage_upload(
            FileStorage(stream=io.BytesIO(b""), filename="empty.txt"),
            course_id=1,
            upload_root=upload_root,
        )
    assert exc.value.code == "EMPTY_FILE"

    # Spoofed PDF magic bytes
    with pytest.raises(UploadValidationError) as exc:
        validate_and_stage_upload(
            FileStorage(stream=io.BytesIO(b"not really a pdf"), filename="notes.pdf"),
            course_id=1,
            upload_root=upload_root,
        )
    assert exc.value.code == "INVALID_MAGIC_BYTES"

    # Fake DOCX (ZIP without word/document.xml)
    with pytest.raises(UploadValidationError) as exc:
        validate_and_stage_upload(
            FileStorage(stream=io.BytesIO(b"PK\x03\x04corrupted"), filename="bad.docx"),
            course_id=1,
            upload_root=upload_root,
        )
    assert exc.value.code == "CORRUPTED_DOCX"

    # Binary bytes disguised as TXT
    with pytest.raises(UploadValidationError) as exc:
        validate_and_stage_upload(
            FileStorage(stream=io.BytesIO(b"hello\x00world"), filename="bad.txt"),
            course_id=1,
            upload_root=upload_root,
        )
    assert exc.value.code == "INVALID_TEXT_FILE"

    # Invalid WAV header
    with pytest.raises(UploadValidationError) as exc:
        validate_and_stage_upload(
            FileStorage(stream=io.BytesIO(b"NOT_A_WAV_HEADER_123"), filename="bad.wav"),
            course_id=1,
            upload_root=upload_root,
        )
    assert exc.value.code == "INVALID_MAGIC_BYTES"

    # Oversized file
    with pytest.raises(UploadValidationError) as exc:
        validate_and_stage_upload(
            FileStorage(stream=io.BytesIO(b"a" * (2 * 1024 * 1024)), filename="big.txt"),
            course_id=1,
            upload_root=upload_root,
            max_upload_mb=1,
        )
    assert exc.value.status_code == 413


def test_upload_sanitizes_traversal_filename_and_uses_uuid(tmp_path: Path) -> None:
    upload_root = tmp_path / "uploads"
    staged = validate_and_stage_upload(
        FileStorage(
            stream=io.BytesIO(b"Virtual memory uses page tables."),
            filename="../../etc/lecture_notes.txt",
        ),
        course_id=3,
        upload_root=upload_root,
    )
    assert staged.absolute_path.is_relative_to(upload_root.resolve())
    assert staged.absolute_path.parent.name == "course_3"
    assert staged.original_filename == "lecture_notes.txt"
    assert staged.absolute_path.name.endswith("_lecture_notes.txt")
    assert len(staged.sha256) == 64


def test_pdf_extractor_preserves_pages_and_flags_missing_ocr(tmp_path: Path, monkeypatch) -> None:
    import fitz

    pdf_path = tmp_path / "slides.pdf"
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "Lecture 1: Operating Systems.\nPaging separates logical addresses from physical frames.",
    )
    # Page 2: image-only page (small PNG) with zero digital text
    p2 = doc.new_page()
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 40), 0)
    pix.clear_with(200)
    p2.insert_image(fitz.Rect(50, 50, 150, 150), stream=pix.tobytes("png"))
    doc.save(pdf_path)
    doc.close()

    # Force Tesseract absent to test graceful OCR warning
    monkeypatch.setattr("app.services.ingestion.extractors.shutil.which", lambda _cmd: None)
    cfg = AppConfig(enable_ocr="auto")
    result = PdfExtractor().extract(pdf_path, cfg)

    assert len(result.segments) == 2
    assert result.segments[0].page_number == 1
    assert result.segments[0].extraction_method == "pymupdf"
    assert result.segments[0].needs_ocr is False
    assert "Paging separates logical addresses" in result.segments[0].raw_text

    assert result.segments[1].page_number == 2
    assert result.segments[1].needs_ocr is True
    assert result.metadata["ocr_unavailable_pages"] == [2]
    assert any("Tesseract OCR unavailable" in w for w in result.warnings)


def test_pdf_extractor_rejects_image_only_pdf_without_ocr(tmp_path: Path, monkeypatch) -> None:
    import fitz

    pdf_path = tmp_path / "scanned_only.pdf"
    doc = fitz.open()
    p1 = doc.new_page()
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 30, 30), 0)
    pix.clear_with(180)
    p1.insert_image(fitz.Rect(20, 20, 100, 100), stream=pix.tobytes("png"))
    doc.save(pdf_path)
    doc.close()

    monkeypatch.setattr("app.services.ingestion.extractors.shutil.which", lambda _cmd: None)
    with pytest.raises(CorruptedMediaError) as exc:
        PdfExtractor().extract(pdf_path, AppConfig(enable_ocr="auto"))
    assert "Tesseract OCR is unavailable" in str(exc.value)


def test_docx_extractor_preserves_headings_paragraphs_and_tables(tmp_path: Path) -> None:
    import docx

    docx_path = tmp_path / "handout.docx"
    document = docx.Document()
    document.add_heading("Module 1: Memory", level=1)
    document.add_paragraph("Virtual memory abstracts physical RAM.")
    document.add_heading("Page Tables", level=2)
    document.add_paragraph("A page table maps virtual pages to physical frames.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Term"
    table.cell(0, 1).text = "Meaning"
    table.cell(1, 0).text = "TLB"
    table.cell(1, 1).text = "Translation Lookaside Buffer"
    document.save(docx_path)

    result = DocxExtractor().extract(docx_path, AppConfig())
    assert len(result.segments) == 5
    assert result.segments[1].section_path == "Module 1: Memory"
    assert result.segments[1].paragraph_index == 1
    assert result.segments[3].section_path == "Module 1: Memory > Page Tables"
    assert result.segments[3].extraction_method == "python_docx"
    assert "TLB | Translation Lookaside Buffer" in result.segments[4].raw_text


def test_text_and_subtitle_extractors_preserve_provenance(tmp_path: Path) -> None:
    md_path = tmp_path / "notes.md"
    md_path.write_text(
        "# Processes\n\nA process is an executing program.\n\n## Threads\n\nThreads share address space.\n",
        encoding="utf-8",
    )
    txt_res = TextExtractor().extract(md_path, AppConfig())
    assert len(txt_res.segments) == 4
    assert txt_res.segments[1].section_path == "Processes"
    assert txt_res.segments[3].section_path == "Processes > Threads"

    srt_path = tmp_path / "captions.srt"
    srt_path.write_text(
        "1\n00:00:01,500 --> 00:00:04,250\n<i>Welcome</i> to Operating Systems.\n\n"
        "2\n00:00:05,000 --> 00:00:09,000\nToday we cover paging.\n",
        encoding="utf-8",
    )
    srt_res = SubtitleExtractor().extract(srt_path, AppConfig())
    assert len(srt_res.segments) == 2
    assert srt_res.segments[0].start_time_sec == 1.5
    assert srt_res.segments[0].end_time_sec == 4.25
    assert srt_res.segments[0].raw_text == "Welcome to Operating Systems."
    assert srt_res.segments[0].extraction_method == "subtitle_parser"

    bad_srt = tmp_path / "bad.srt"
    bad_srt.write_text("1\n00:00:10,000 --> 00:00:02,000\nInvalid order\n", encoding="utf-8")
    with pytest.raises(CorruptedMediaError):
        SubtitleExtractor().extract(bad_srt, AppConfig())


def test_audio_transcriber_ffmpeg_validation_and_whisper_handling(tmp_path: Path) -> None:
    cfg = AppConfig()
    registry = ModelRegistry(cfg)
    transcriber = AudioVideoTranscriber(registry)

    # Disabled whisper config fails explicitly
    disabled_cfg = AppConfig(whisper_model="off")
    with pytest.raises(UnsupportedFormatError):
        transcriber.extract(tmp_path / "any.wav", disabled_cfg)

    # Corrupted WAV payload caught by real FFmpeg decoding
    bad_wav = tmp_path / "corrupt.wav"
    bad_wav.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt corrupted_bytes")
    with pytest.raises(CorruptedMediaError):
        transcriber.extract(bad_wav, cfg)

    # Valid WAV decoded by real FFmpeg + verified Whisper segment/unload pipeline
    good_wav = tmp_path / "tone.wav"
    good_wav.write_bytes(_make_wav_bytes(0.4))

    class _FakeWhisper:
        def transcribe(self, _wav_path: str, **_kwargs):
            return (
                [
                    SimpleNamespace(
                        start=0.0,
                        end=0.38,
                        text="Processes and virtual memory.",
                        avg_logprob=-0.25,
                    )
                ],
                SimpleNamespace(language="en"),
            )

    registry.get_whisper = lambda: _FakeWhisper()  # type: ignore[method-assign]
    result = transcriber.extract(good_wav, cfg)
    assert len(result.segments) == 1
    assert result.segments[0].start_time_sec == 0.0
    assert result.segments[0].end_time_sec == 0.38
    assert result.segments[0].extraction_method == "faster_whisper"
    assert result.metadata["duration_sec"] >= 0.35

    # Whisper load failure triggers TransientIngestionError for retry policy
    def _fail_load():
        raise RuntimeError("offline hub timeout")

    registry.get_whisper = _fail_load  # type: ignore[method-assign]
    with pytest.raises(TransientIngestionError):
        transcriber.extract(good_wav, cfg)
