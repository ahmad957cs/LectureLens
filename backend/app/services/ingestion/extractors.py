"""Multimodal content extractors with strict provenance and OCR/media fallbacks."""

from __future__ import annotations

import io
import math
import re
import shutil
import subprocess
import tempfile
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import AppConfig
from app.services.ingestion.exceptions import (
    CorruptedMediaError,
    TransientIngestionError,
    UnsupportedFormatError,
)
from app.services.model_registry import ModelRegistry

_SRT_TIME_RE = re.compile(
    r"^\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[,.](\d{3})"
)
_TAG_RE = re.compile(r"<[^>]+>")
_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")


@dataclass
class ExtractedSegment:
    segment_index: int
    raw_text: str
    extraction_method: str
    page_number: int | None = None
    section_path: str | None = None
    paragraph_index: int | None = None
    start_time_sec: float | None = None
    end_time_sec: float | None = None
    needs_ocr: bool = False
    confidence: float | None = None


@dataclass
class ExtractionResult:
    segments: list[ExtractedSegment]
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line).strip()


def _parse_timestamp(h: str | None, m: str, s: str, ms: str) -> float:
    hours = int(h) if h else 0
    return round(hours * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0, 3)


def _resolve_ffmpeg_binary() -> str | None:
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _resolve_tesseract_available(config: AppConfig) -> bool:
    if config.enable_ocr.lower() == "off":
        return False
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract  # noqa: F401

        return True
    except Exception:
        return False


class PdfExtractor:
    """Extract PDF pages with PyMuPDF and optional Tesseract OCR fallback."""

    def extract(self, path: Path, config: AppConfig) -> ExtractionResult:
        import fitz

        try:
            doc = fitz.open(path)
        except Exception as exc:
            raise CorruptedMediaError(f"Unable to open PDF file: {exc}") from exc

        try:
            if doc.needs_pass:
                raise CorruptedMediaError(
                    "Encrypted or password-protected PDF files are not supported."
                )
            page_count = len(doc)
            if page_count == 0:
                raise CorruptedMediaError("PDF document has 0 pages.")

            ocr_enabled = config.enable_ocr.lower() != "off"
            ocr_available = _resolve_tesseract_available(config)
            segments: list[ExtractedSegment] = []
            warnings: list[str] = []
            ocr_pages: list[int] = []
            ocr_unavailable_pages: list[int] = []
            ocr_failed_pages: list[int] = []

            for idx in range(page_count):
                page_num = idx + 1
                page = doc.load_page(idx)
                blocks = page.get_text("blocks")
                text_blocks = [
                    b for b in blocks if len(b) >= 7 and b[6] == 0 and str(b[4]).strip()
                ]
                text_blocks.sort(key=lambda b: (round(float(b[1]), 1), round(float(b[0]), 1)))
                raw_page_text = _normalize_text("\n".join(str(b[4]) for b in text_blocks))
                alnum_count = sum(1 for ch in raw_page_text if ch.isalnum())
                has_images = len(page.get_images(full=True)) > 0

                if alnum_count < 50 and has_images:
                    if ocr_enabled and ocr_available:
                        try:
                            import pytesseract
                            from PIL import Image

                            pix = page.get_pixmap(dpi=200)
                            img = Image.open(io.BytesIO(pix.tobytes("png")))
                            ocr_text = _normalize_text(pytesseract.image_to_string(img))
                            if ocr_text:
                                ocr_pages.append(page_num)
                                segments.append(
                                    ExtractedSegment(
                                        segment_index=len(segments),
                                        page_number=page_num,
                                        extraction_method="tesseract_ocr",
                                        needs_ocr=False,
                                        raw_text=ocr_text,
                                    )
                                )
                                continue
                            ocr_failed_pages.append(page_num)
                        except Exception:
                            ocr_failed_pages.append(page_num)
                    else:
                        ocr_unavailable_pages.append(page_num)

                    segments.append(
                        ExtractedSegment(
                            segment_index=len(segments),
                            page_number=page_num,
                            extraction_method="pymupdf",
                            needs_ocr=True,
                            raw_text=raw_page_text,
                        )
                    )
                elif raw_page_text:
                    segments.append(
                        ExtractedSegment(
                            segment_index=len(segments),
                            page_number=page_num,
                            extraction_method="pymupdf",
                            needs_ocr=False,
                            raw_text=raw_page_text,
                        )
                    )

            non_empty = [s for s in segments if s.raw_text.strip()]
            if ocr_unavailable_pages:
                msg = (
                    f"Tesseract OCR unavailable or disabled; scanned/low-text PDF pages "
                    f"{ocr_unavailable_pages} were flagged needs_ocr=true."
                )
                warnings.append(msg)
            if ocr_failed_pages:
                warnings.append(
                    f"Tesseract OCR returned no text on pages {ocr_failed_pages}."
                )

            if not non_empty:
                reason = (
                    "PDF contains no extractable digital text"
                    + (
                        " and Tesseract OCR is unavailable."
                        if ocr_unavailable_pages
                        else "."
                    )
                )
                raise CorruptedMediaError(reason)

            return ExtractionResult(
                segments=segments,
                warnings=warnings,
                metadata={
                    "page_count": page_count,
                    "ocr_enabled": ocr_enabled,
                    "ocr_available": ocr_available,
                    "ocr_pages": ocr_pages,
                    "ocr_unavailable_pages": ocr_unavailable_pages,
                    "ocr_failed_pages": ocr_failed_pages,
                },
            )
        finally:
            doc.close()


class DocxExtractor:
    """Extract DOCX text, headings, tables, and embedded images with provenance."""

    def extract(self, path: Path, config: AppConfig) -> ExtractionResult:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        try:
            document = docx.Document(str(path))
        except Exception as exc:
            raise CorruptedMediaError(f"Unable to open DOCX file: {exc}") from exc

        heading_stack: dict[int, str] = {}
        segments: list[ExtractedSegment] = []
        para_idx = 0
        ocr_images = 0
        ocr_failed_images = 0
        ocr_unavailable = False

        ocr_enabled = config.enable_ocr.lower() != "off"
        ocr_available = _resolve_tesseract_available(config)

        for child in document.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]

            if tag == "p":
                para = Paragraph(child, document)
                text = _normalize_text(para.text)
                style_name = para.style.name if para.style else ""

                heading_match = re.match(
                    r"Heading\s+(\d+)", style_name, re.IGNORECASE
                )
                if heading_match and text:
                    level = int(heading_match.group(1))
                    heading_stack[level] = text
                    for k in list(heading_stack.keys()):
                        if k > level:
                            del heading_stack[k]

                section_path = (
                    " > ".join(heading_stack[k] for k in sorted(heading_stack))
                    if heading_stack
                    else None
                )

                if text:
                    segments.append(
                        ExtractedSegment(
                            segment_index=len(segments),
                            section_path=section_path,
                            paragraph_index=para_idx,
                            extraction_method="python_docx",
                            raw_text=text,
                        )
                    )

                # OCR images embedded in this paragraph, preserving paragraph provenance.
                image_rids = []
                for blip in child.iter():
                    if blip.tag.endswith("}blip"):
                        rid = blip.get(
                            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
                        )
                        if rid and rid not in image_rids:
                            image_rids.append(rid)

                for rid in image_rids:
                    if not ocr_enabled:
                        ocr_unavailable = True
                        continue

                    if not ocr_available:
                        ocr_unavailable = True
                        continue

                    try:
                        import pytesseract
                        from PIL import Image

                        image_part = document.part.related_parts[rid]
                        with Image.open(io.BytesIO(image_part.blob)) as image:
                            image_text = _normalize_text(
                                pytesseract.image_to_string(image)
                            )

                        if image_text:
                            segments.append(
                                ExtractedSegment(
                                    segment_index=len(segments),
                                    section_path=section_path,
                                    paragraph_index=para_idx,
                                    extraction_method="tesseract_ocr",
                                    needs_ocr=False,
                                    raw_text=image_text,
                                )
                            )
                            ocr_images += 1
                        else:
                            ocr_failed_images += 1
                    except Exception:
                        ocr_failed_images += 1

                para_idx += 1

            elif tag == "tbl":
                table = Table(child, document)
                rows_text: list[str] = []

                for row in table.rows:
                    cells = [_normalize_text(cell.text) for cell in row.cells]
                    if any(cells):
                        rows_text.append(" | ".join(cells))

                if rows_text:
                    section_path = (
                        " > ".join(heading_stack[k] for k in sorted(heading_stack))
                        if heading_stack
                        else None
                    )
                    segments.append(
                        ExtractedSegment(
                            segment_index=len(segments),
                            section_path=section_path,
                            paragraph_index=para_idx,
                            extraction_method="python_docx",
                            raw_text="\n".join(rows_text),
                        )
                    )
                para_idx += 1

        if not segments:
            raise CorruptedMediaError(
                "DOCX file contains no extractable text, tables, or OCR text."
            )

        warnings = []
        if ocr_unavailable:
            warnings.append(
                "Embedded DOCX images were not OCR-processed because OCR is disabled or unavailable."
            )
        if ocr_failed_images:
            warnings.append(
                f"OCR returned no text or failed for {ocr_failed_images} embedded DOCX image(s)."
            )

        return ExtractionResult(
            segments=segments,
            warnings=warnings,
            metadata={
                "paragraph_blocks_scanned": para_idx,
                "segment_count": len(segments),
                "embedded_images_ocr": ocr_images,
                "embedded_images_ocr_failed": ocr_failed_images,
                "ocr_available": ocr_available,
                "ocr_enabled": ocr_enabled,
            },
        )


class TextExtractor:
    """Extract TXT and Markdown files preserving heading hierarchy and paragraph indices."""

    def extract(self, path: Path, _config: AppConfig) -> ExtractionResult:
        raw_bytes = path.read_bytes()
        text: str | None = None
        for enc in ("utf-8-sig", "utf-8", "cp1252"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise CorruptedMediaError("Text file could not be decoded as UTF-8 or CP1252.")

        blocks = re.split(r"\r?\n\s*\r?\n", text)
        heading_stack: dict[int, str] = {}
        segments: list[ExtractedSegment] = []

        for idx, block in enumerate(blocks):
            cleaned = _normalize_text(block)
            if not cleaned:
                continue

            first_line = cleaned.split("\n", 1)[0]
            md_match = _MD_HEADING_RE.match(first_line)
            if md_match:
                level = len(md_match.group(1))
                heading_stack[level] = md_match.group(2).strip()
                for k in list(heading_stack.keys()):
                    if k > level:
                        del heading_stack[k]

            section_path = (
                " > ".join(heading_stack[k] for k in sorted(heading_stack))
                if heading_stack
                else None
            )
            segments.append(
                ExtractedSegment(
                    segment_index=len(segments),
                    section_path=section_path,
                    paragraph_index=idx,
                    extraction_method="plain_text",
                    raw_text=cleaned,
                )
            )

        if not segments:
            raise CorruptedMediaError("Text file contains no readable content.")

        return ExtractionResult(
            segments=segments,
            metadata={"paragraph_count": len(segments)},
        )


class SubtitleExtractor:
    """Extract SRT and VTT subtitle files preserving monotonic timestamps."""

    def extract(self, path: Path, _config: AppConfig) -> ExtractionResult:
        raw_bytes = path.read_bytes()
        text: str | None = None
        for enc in ("utf-8-sig", "utf-8", "cp1252"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise CorruptedMediaError("Subtitle file encoding is unreadable.")

        blocks = re.split(r"\r?\n\s*\r?\n", text.strip())
        segments: list[ExtractedSegment] = []

        for block in blocks:
            lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
            if not lines:
                continue
            if lines[0].upper().startswith("WEBVTT") or lines[0].upper().startswith("NOTE"):
                continue

            time_line_idx = None
            match = None
            for i, ln in enumerate(lines[:2]):
                m = _SRT_TIME_RE.match(ln)
                if m:
                    time_line_idx = i
                    match = m
                    break

            if match is None or time_line_idx is None:
                continue

            start_sec = _parse_timestamp(match.group(1), match.group(2), match.group(3), match.group(4))
            end_sec = _parse_timestamp(match.group(5), match.group(6), match.group(7), match.group(8))
            if end_sec < start_sec:
                raise CorruptedMediaError(
                    f"Malformed subtitle cue with end < start ({start_sec} > {end_sec})."
                )

            cue_text = _normalize_text(_TAG_RE.sub("", "\n".join(lines[time_line_idx + 1 :])))
            if not cue_text:
                continue

            segments.append(
                ExtractedSegment(
                    segment_index=len(segments),
                    start_time_sec=start_sec,
                    end_time_sec=end_sec,
                    extraction_method="subtitle_parser",
                    raw_text=cue_text,
                )
            )

        if not segments:
            raise CorruptedMediaError(
                "Subtitle file contains no valid timestamped cues."
            )

        return ExtractionResult(
            segments=segments,
            metadata={"cue_count": len(segments), "duration_sec": segments[-1].end_time_sec},
        )


class AudioVideoTranscriber:
    """Normalize audio/video via FFmpeg and transcribe locally via faster-whisper."""

    def __init__(self, model_registry: ModelRegistry) -> None:
        self._registry = model_registry

    def extract(self, path: Path, config: AppConfig) -> ExtractionResult:
        if config.whisper_model.lower() == "off":
            raise UnsupportedFormatError(
                "Audio/video transcription is disabled (LECTURELENS_WHISPER_MODEL=off). "
                "Upload an .srt or .vtt transcript instead."
            )

        ffmpeg_bin = _resolve_ffmpeg_binary()
        if not ffmpeg_bin:
            raise UnsupportedFormatError(
                "FFmpeg binary not available for audio/video decoding. "
                "Install ffmpeg or imageio-ffmpeg, or upload an .srt/.txt transcript."
            )

        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = Path(tmpdir) / "normalized.wav"
            cmd = [
                ffmpeg_bin,
                "-y",
                "-v",
                "error",
                "-i",
                str(path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "wav",
                str(wav_path),
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            if proc.returncode != 0 or not wav_path.exists():
                detail = (proc.stderr or "FFmpeg failed to decode media stream.").strip()
                raise CorruptedMediaError(f"Unreadable or corrupted media file: {detail}")

            try:
                with wave.open(str(wav_path), "rb") as wf:
                    frames = wf.getnframes()
                    rate = wf.getframerate()
                    duration_sec = round(frames / float(rate), 3) if rate else 0.0
            except Exception as exc:
                raise CorruptedMediaError(f"Decoded WAV stream invalid: {exc}") from exc

            if duration_sec < 0.05:
                raise CorruptedMediaError("Media file contains no usable audio duration.")

            try:
                whisper = self._registry.get_whisper()
            except Exception as exc:
                raise TransientIngestionError(
                    f"Failed to load faster-whisper model '{config.whisper_model}': {exc}"
                ) from exc

            warnings: list[str] = []
            try:
                raw_segments, info = whisper.transcribe(
                    str(wav_path),
                    vad_filter=True,
                    vad_parameters={"min_silence_duration_ms": 500},
                )
                seg_list = list(raw_segments)
                if not seg_list:
                    raw_segments_novad, info = whisper.transcribe(
                        str(wav_path), vad_filter=False
                    )
                    seg_list = list(raw_segments_novad)
                    if seg_list:
                        warnings.append(
                            "Silero VAD filtered all frames; transcribed without VAD fallback."
                        )
            except Exception as exc:
                raise TransientIngestionError(
                    f"Whisper transcription interrupted: {exc}"
                ) from exc
            finally:
                self._registry.unload_whisper()

            segments: list[ExtractedSegment] = []
            for seg in seg_list:
                text = _normalize_text(seg.text)
                if not text:
                    continue
                conf = None
                if getattr(seg, "avg_logprob", None) is not None:
                    conf = round(max(0.0, min(1.0, math.exp(float(seg.avg_logprob)))), 3)
                segments.append(
                    ExtractedSegment(
                        segment_index=len(segments),
                        start_time_sec=round(float(seg.start), 3),
                        end_time_sec=round(float(seg.end), 3),
                        extraction_method="faster_whisper",
                        confidence=conf,
                        raw_text=text,
                    )
                )

            if not segments:
                raise CorruptedMediaError(
                    "No transcribable speech was detected in the audio track."
                )

            device, compute_type = self._registry.resolve_device()
            return ExtractionResult(
                segments=segments,
                warnings=warnings,
                metadata={
                    "duration_sec": duration_sec,
                    "whisper_model": config.whisper_model,
                    "device": device,
                    "compute_type": compute_type,
                    "language": getattr(info, "language", None),
                    "ffmpeg_binary": Path(ffmpeg_bin).name,
                },
            )


def get_extractor_for_modality(modality: str, model_registry: ModelRegistry):
    if modality == "pdf":
        return PdfExtractor()
    if modality == "docx":
        return DocxExtractor()
    if modality == "text":
        return TextExtractor()
    if modality == "subtitle":
        return SubtitleExtractor()
    if modality in {"audio", "video"}:
        return AudioVideoTranscriber(model_registry)
    raise UnsupportedFormatError(f"No extractor registered for modality '{modality}'.")
