"""Upload security validation, magic-byte inspection, SHA-256 hashing, and safe UUID storage."""

from __future__ import annotations

import hashlib
import mimetypes
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import BinaryIO

from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.services.ingestion.exceptions import UploadValidationError

EXTENSION_TO_MODALITY: dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".txt": "text",
    ".md": "text",
    ".srt": "subtitle",
    ".vtt": "subtitle",
    ".mp3": "audio",
    ".wav": "audio",
    ".m4a": "audio",
    ".mp4": "video",
    ".mkv": "video",
    ".webm": "video",
}

TEXT_MODALITIES = {"text", "subtitle"}
DOC_MODALITIES = {"pdf", "docx", "text", "subtitle", "image"}

DEFAULT_DOC_MAX_BYTES = 25 * 1024 * 1024  # 25 MB


@dataclass(frozen=True)
class StagedUpload:
    original_filename: str
    safe_filename: str
    storage_rel_path: str
    absolute_path: Path
    sha256: str
    size_bytes: int
    modality: str
    mime_type: str


def _inspect_magic_bytes(path: Path, ext: str, client_mime: str | None) -> str:
    """Validate file header / container signature against declared extension."""
    with path.open("rb") as f:
        header = f.read(4096)

    if not header:
        raise UploadValidationError(
            "Uploaded file is empty (0 bytes).", status_code=422, code="EMPTY_FILE"
        )

    if ext == ".pdf":
        if b"%PDF-" not in header[:1024]:
            raise UploadValidationError(
                "File does not have a valid PDF signature (%PDF-).",
                status_code=422,
                code="INVALID_MAGIC_BYTES",
            )
        return "application/pdf"

    if ext == ".docx":
        if not header.startswith(b"PK\x03\x04"):
            raise UploadValidationError(
                "File does not have a valid DOCX/ZIP signature.",
                status_code=422,
                code="INVALID_MAGIC_BYTES",
            )
        try:
            with zipfile.ZipFile(path, "r") as zf:
                names = set(zf.namelist())
                if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                    raise UploadValidationError(
                        "ZIP archive is missing required DOCX structure (word/document.xml).",
                        status_code=422,
                        code="CORRUPTED_DOCX",
                    )
        except zipfile.BadZipFile as exc:
            raise UploadValidationError(
                "Corrupted DOCX file: invalid ZIP container.",
                status_code=422,
                code="CORRUPTED_DOCX",
            ) from exc
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        image_signatures = {
            ".png": header.startswith(b"\x89PNG\r\n\x1a\n"),
            ".jpg": header.startswith(b"\xff\xd8\xff"),
            ".jpeg": header.startswith(b"\xff\xd8\xff"),
            ".webp": (
                len(header) >= 12
                and header[:4] == b"RIFF"
                and header[8:12] == b"WEBP"
            ),
        }
        if not image_signatures[ext]:
            raise UploadValidationError(
                f"File does not have a valid image signature for {ext}.",
                status_code=422,
                code="INVALID_MAGIC_BYTES",
            )
        return {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
        }[ext]

    if ext in {".txt", ".md", ".srt", ".vtt"}:
        if b"\x00" in header:
            raise UploadValidationError(
                f"Binary content is not allowed for {ext} text files.",
                status_code=422,
                code="INVALID_TEXT_FILE",
            )
        decoded = False
        for enc in ("utf-8-sig", "utf-8", "cp1252"):
            try:
                header.decode(enc)
                decoded = True
                break
            except UnicodeDecodeError:
                continue
        if not decoded:
            raise UploadValidationError(
                f"File could not be decoded as valid text ({ext}).",
                status_code=422,
                code="INVALID_TEXT_ENCODING",
            )
        if ext == ".srt":
            return "application/x-subrip"
        if ext == ".vtt":
            return "text/vtt"
        return "text/markdown" if ext == ".md" else "text/plain"

    if ext == ".wav":
        if len(header) < 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
            raise UploadValidationError(
                "File does not have a valid WAV (RIFF/WAVE) header.",
                status_code=422,
                code="INVALID_MAGIC_BYTES",
            )
        return "audio/wav"

    if ext == ".mp3":
        is_id3 = header.startswith(b"ID3")
        is_mpeg_sync = len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0
        if not (is_id3 or is_mpeg_sync):
            raise UploadValidationError(
                "File does not have a valid MP3 (ID3 or MPEG sync) header.",
                status_code=422,
                code="INVALID_MAGIC_BYTES",
            )
        return "audio/mpeg"

    if ext in {".mp4", ".m4a"}:
        if len(header) < 12 or b"ftyp" not in header[4:16]:
            raise UploadValidationError(
                f"File does not have a valid ISO BMFF ({ext}) ftyp header.",
                status_code=422,
                code="INVALID_MAGIC_BYTES",
            )
        return "audio/mp4" if ext == ".m4a" else "video/mp4"

    if ext in {".mkv", ".webm"}:
        if not header.startswith(b"\x1a\x45\xdf\xa3"):
            raise UploadValidationError(
                f"File does not have a valid EBML ({ext}) header.",
                status_code=422,
                code="INVALID_MAGIC_BYTES",
            )
        return "video/webm" if ext == ".webm" else "video/x-matroska"

    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or client_mime or "application/octet-stream"


def _stream_to_file_and_hash(
    stream: BinaryIO, dest: Path, max_bytes: int
) -> tuple[str, int]:
    hasher = hashlib.sha256()
    total_bytes = 0
    chunk_size = 65536
    with dest.open("wb") as out:
        while True:
            chunk = stream.read(chunk_size)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > max_bytes:
                raise UploadValidationError(
                    f"File exceeds maximum allowed size ({max_bytes // (1024 * 1024)} MB).",
                    status_code=413,
                    code="FILE_TOO_LARGE",
                )
            hasher.update(chunk)
            out.write(chunk)
    return hasher.hexdigest(), total_bytes


def validate_and_stage_upload(
    file_storage: FileStorage,
    course_id: int,
    upload_root: Path,
    max_upload_mb: int = 250,
) -> StagedUpload:
    """Validate uploaded file and write it safely to a UUID-prefixed course folder."""
    raw_name = (file_storage.filename or "").strip()
    if not raw_name:
        raise UploadValidationError(
            "No filename provided in upload.", status_code=400, code="MISSING_FILENAME"
        )

    # Strip any directory components from untrusted client filenames
    base_name = PurePath(raw_name.replace("\\", "/")).name
    if ".." in raw_name or base_name != raw_name.replace("\\", "/").split("/")[-1]:
        # Only allow clean base filename; still sanitize below
        pass

    ext = PurePath(base_name).suffix.lower()
    if ext not in EXTENSION_TO_MODALITY:
        supported = ", ".join(sorted(EXTENSION_TO_MODALITY.keys()))
        raise UploadValidationError(
            f"Unsupported file extension '{ext or '(none)'}'. Supported: {supported}",
            status_code=415,
            code="UNSUPPORTED_FILE_TYPE",
        )

    modality = EXTENSION_TO_MODALITY[ext]
    safe_name = secure_filename(base_name)
    if not safe_name or not safe_name.lower().endswith(ext):
        safe_name = f"upload{ext}"

    # Enforce strict MIME rejection only when client sent an obviously conflicting dangerous MIME
    client_mime = (file_storage.mimetype or "").lower().strip() or None
    if client_mime and client_mime in {
        "application/x-msdownload",
        "application/x-executable",
        "application/x-dosexec",
        "text/html",
        "application/javascript",
    }:
        raise UploadValidationError(
            f"Disallowed MIME type '{client_mime}'.",
            status_code=415,
            code="DISALLOWED_MIME_TYPE",
        )

    course_dir = (upload_root / f"course_{course_id}").resolve()
    root_resolved = upload_root.resolve()
    if not course_dir.is_relative_to(root_resolved):
        raise UploadValidationError(
            "Invalid storage path.", status_code=400, code="INVALID_STORAGE_PATH"
        )
    course_dir.mkdir(parents=True, exist_ok=True)

    unique_name = f"{uuid.uuid4().hex}_{safe_name}"
    target_path = (course_dir / unique_name).resolve()
    if not target_path.is_relative_to(course_dir):
        raise UploadValidationError(
            "Unsafe target filename rejected.", status_code=400, code="UNSAFE_PATH"
        )

    max_bytes = (
        min(DEFAULT_DOC_MAX_BYTES, max_upload_mb * 1024 * 1024)
        if modality in DOC_MODALITIES
        else max_upload_mb * 1024 * 1024
    )

    try:
        file_storage.stream.seek(0)
    except Exception:
        pass

    try:
        sha256_hex, size_bytes = _stream_to_file_and_hash(
            file_storage.stream, target_path, max_bytes=max_bytes
        )
        if size_bytes == 0:
            raise UploadValidationError(
                "Uploaded file is empty (0 bytes).", status_code=422, code="EMPTY_FILE"
            )
        verified_mime = _inspect_magic_bytes(target_path, ext, client_mime)
    except Exception:
        if target_path.exists():
            target_path.unlink(missing_ok=True)
        raise

    rel_path = target_path.relative_to(root_resolved).as_posix()
    return StagedUpload(
        original_filename=base_name[:255],
        safe_filename=safe_name,
        storage_rel_path=rel_path,
        absolute_path=target_path,
        sha256=sha256_hex,
        size_bytes=size_bytes,
        modality=modality,
        mime_type=verified_mime,
    )
