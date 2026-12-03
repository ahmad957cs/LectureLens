"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

load_dotenv(BASE_DIR / ".env")


def _resolve_path(raw: str | None, default_rel: str) -> Path:
    value = raw or default_rel
    path = Path(value)
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    return path


@dataclass
class AppConfig:
    """Runtime configuration for LectureLens backend."""

    env: str = field(default_factory=lambda: os.getenv("FLASK_ENV", "development"))
    testing: bool = False
    host: str = field(default_factory=lambda: os.getenv("LECTURELENS_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.getenv("LECTURELENS_PORT", "5000")))
    db_path: Path = field(
        default_factory=lambda: _resolve_path(
            os.getenv("LECTURELENS_DB_PATH"), "backend/data/lecturelens.db"
        )
    )
    upload_dir: Path = field(
        default_factory=lambda: _resolve_path(
            os.getenv("LECTURELENS_UPLOAD_DIR"), "backend/data/uploads"
        )
    )
    index_dir: Path = field(
        default_factory=lambda: _resolve_path(
            os.getenv("LECTURELENS_INDEX_DIR"), "backend/data/indexes"
        )
    )
    log_dir: Path = field(
        default_factory=lambda: _resolve_path(
            os.getenv("LECTURELENS_LOG_DIR"), "backend/data/logs"
        )
    )
    max_upload_mb: int = field(
        default_factory=lambda: int(os.getenv("LECTURELENS_MAX_UPLOAD_MB", "250"))
    )
    device: str = field(default_factory=lambda: os.getenv("LECTURELENS_DEVICE", "auto"))
    whisper_model: str = field(
        default_factory=lambda: os.getenv("LECTURELENS_WHISPER_MODEL", "base.en")
    )
    embed_model: str = field(
        default_factory=lambda: os.getenv(
            "LECTURELENS_EMBED_MODEL", "BAAI/bge-small-en-v1.5"
        )
    )
    enable_ocr: str = field(
        default_factory=lambda: os.getenv("LECTURELENS_ENABLE_OCR", "auto")
    )
    optional_llm: str = field(
        default_factory=lambda: os.getenv("LECTURELENS_OPTIONAL_LLM", "off")
    )
    auto_migrate: bool = True

    @property
    def sqlalchemy_database_uri(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"

    def ensure_directories(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_overrides(cls, overrides: dict[str, Any] | None = None) -> "AppConfig":
        cfg = cls()
        if not overrides:
            return cfg
        for key, value in overrides.items():
            lower_key = key.lower()
            if lower_key == "database_path" and value is not None:
                cfg.db_path = Path(value).resolve()
            elif hasattr(cfg, lower_key):
                if lower_key.endswith("_dir") or lower_key == "db_path":
                    setattr(cfg, lower_key, Path(value).resolve())
                else:
                    setattr(cfg, lower_key, value)
        return cfg
