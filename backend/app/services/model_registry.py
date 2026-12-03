"""Thread-safe lazy model registry with CPU-first defaults and memory release hooks."""

from __future__ import annotations

import gc
import threading
from typing import Any

from app.config import AppConfig


class ModelRegistry:
    """Lazily loads heavy ML models on demand and caches or releases them cleanly."""

    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._lock = threading.Lock()
        self._whisper_model: Any = None
        self._whisper_model_name: str | None = None

    def resolve_device(self) -> tuple[str, str]:
        """Return (device, compute_type) for CTranslate2/Whisper."""
        if self._config.device == "cuda":
            return "cuda", "float16"
        if self._config.device == "auto":
            try:
                import torch

                if torch.cuda.is_available():
                    return "cuda", "float16"
            except Exception:
                pass
        return "cpu", "int8"

    def get_whisper(self) -> Any:
        """Lazily load faster-whisper WhisperModel on first audio/video transcription."""
        model_name = self._config.whisper_model
        with self._lock:
            if self._whisper_model is not None and self._whisper_model_name == model_name:
                return self._whisper_model

            from faster_whisper import WhisperModel

            device, compute_type = self.resolve_device()
            self._whisper_model = WhisperModel(
                model_name,
                device=device,
                compute_type=compute_type,
            )
            self._whisper_model_name = model_name
            return self._whisper_model

    def unload_whisper(self) -> None:
        """Release Whisper model weights from memory after transcription completes."""
        with self._lock:
            if self._whisper_model is not None:
                self._whisper_model = None
                self._whisper_model_name = None
                gc.collect()
