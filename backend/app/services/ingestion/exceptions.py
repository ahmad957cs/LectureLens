"""Typed exceptions for upload validation and multimodal ingestion."""

from __future__ import annotations

from typing import Any


class UploadValidationError(Exception):
    """Raised when an uploaded file fails extension, size, path, MIME, or magic-byte checks."""

    def __init__(
        self,
        message: str,
        status_code: int = 422,
        code: str = "INVALID_UPLOAD",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


class UnsupportedFormatError(Exception):
    """Raised when an ingestion extractor encounters an unsupported format or codec."""


class CorruptedMediaError(Exception):
    """Raised when a file is corrupted, unreadable, encrypted, or yields no valid content."""


class TransientIngestionError(Exception):
    """Raised on transient errors (e.g., temporary lock or network fetch) eligible for retry."""
