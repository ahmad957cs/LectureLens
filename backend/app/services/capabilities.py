"""Runtime capability inspection for installed libraries and system binaries."""

from __future__ import annotations

import importlib.util
import platform
import shutil
import sqlite3
from typing import Any

from flask import current_app
from sqlalchemy import text

from app.config import AppConfig


def _has_module(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def _get_sqlite_diagnostics() -> dict[str, Any]:
    engine = current_app.extensions.get("db_engine")
    fts5_supported = bool(current_app.extensions.get("fts5_supported", False))
    journal_mode = "unknown"
    foreign_keys = False
    if engine is not None:
        with engine.connect() as conn:
            journal_mode = str(conn.execute(text("PRAGMA journal_mode;")).scalar() or "")
            foreign_keys = bool(conn.execute(text("PRAGMA foreign_keys;")).scalar())
    return {
        "version": sqlite3.sqlite_version,
        "journal_mode": journal_mode,
        "foreign_keys": foreign_keys,
        "fts5_supported": fts5_supported,
    }


def collect_capabilities(config: AppConfig) -> dict[str, Any]:
    """Inspect real installed Python modules, binaries, and DB capabilities."""
    ffmpeg_path = shutil.which("ffmpeg")
    tesseract_path = shutil.which("tesseract")
    nvidia_smi_path = shutil.which("nvidia-smi")

    cuda_available = False
    if (nvidia_smi_path is not None or config.device == "cuda") and _has_module("torch"):
        try:
            import torch

            cuda_available = bool(torch.cuda.is_available())
        except Exception:
            cuda_available = False

    return {
        "runtime": {
            "os": platform.system(),
            "os_release": platform.release(),
            "python_version": platform.python_version(),
            "device_mode": "cuda"
            if (config.device == "cuda" or (config.device == "auto" and cuda_available))
            else "cpu",
            "cuda_available": cuda_available,
        },
        "database": _get_sqlite_diagnostics(),
        "python_packages": {
            "pymupdf": _has_module("fitz"),
            "python_docx": _has_module("docx"),
            "faster_whisper": _has_module("faster_whisper"),
            "spacy": _has_module("spacy"),
            "nltk": _has_module("nltk"),
            "scikit_learn": _has_module("sklearn"),
            "sentence_transformers": _has_module("sentence_transformers"),
            "faiss": _has_module("faiss"),
            "pytesseract": _has_module("pytesseract"),
            "imageio_ffmpeg": _has_module("imageio_ffmpeg"),
        },
        "system_binaries": {
            "ffmpeg": ffmpeg_path is not None,
            "tesseract": tesseract_path is not None,
            "nvidia_smi": nvidia_smi_path is not None,
        },
        "feature_modes": {
            "ocr_mode": config.enable_ocr,
            "optional_llm": config.optional_llm,
            "whisper_model": config.whisper_model,
            "embed_model": config.embed_model,
        },
    }
