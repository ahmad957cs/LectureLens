"""Background SQLite-backed ingestion job runner with retry and failure tracking."""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import AppConfig
from app.models.content import DocumentSegment, TextChunk
from app.models.course import IngestionJob, Material
from app.services.ingestion.exceptions import (
    CorruptedMediaError,
    TransientIngestionError,
    UnsupportedFormatError,
)
from app.services.ingestion.extractors import get_extractor_for_modality
from app.services.model_registry import ModelRegistry
from app.services.nlp.concept_persistence import persist_concepts
from app.services.nlp.relation_persistence import persist_relations
from app.services.nlp.text_chunker import TextChunker

logger = logging.getLogger("lecturelens.worker")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _append_log(existing_json: str | None, event_entry: dict[str, Any]) -> str:
    try:
        data = json.loads(existing_json) if existing_json else {}
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    events = data.get("events", [])
    if not isinstance(events, list):
        events = []
    events.append({"timestamp": utcnow().isoformat(), **event_entry})
    data["events"] = events
    return json.dumps(data)


class IngestionJobRunner:
    """Single-worker ThreadPoolExecutor running SQLite-tracked ingestion jobs."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        config: AppConfig,
        model_registry: ModelRegistry,
        retry_backoff_sec: float | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._config = config
        self._registry = model_registry
        self._retry_backoff_sec = (
            0.05 if config.testing else 1.5
        ) if retry_backoff_sec is None else retry_backoff_sec
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="lecturelens-ingest"
        )
        self._futures: dict[int, Future[None]] = {}

    def recover_stale_jobs(self) -> int:
        """Mark any interrupted running/retrying jobs from a prior process as failed."""
        with self._session_factory() as session:
            stale = session.scalars(
                select(IngestionJob).where(IngestionJob.status.in_(["running", "retrying"]))
            ).all()
            for job in stale:
                job.status = "failed"
                job.current_stage = "failed"
                job.error_message = "Job interrupted by server restart. Use Retry to re-run."
                job.finished_at = utcnow()
                if job.material_id:
                    mat = session.get(Material, job.material_id)
                    if mat:
                        mat.status = "failed"
                        mat.error_message = job.error_message
            session.commit()
            return len(stale)

    def enqueue(self, job_id: int) -> Future[None]:
        """Submit an IngestionJob ID to the background worker pool."""
        future = self._executor.submit(self.run_job, job_id)
        self._futures[job_id] = future
        return future

    def wait_for_job(self, job_id: int, timeout: float = 15.0) -> None:
        """Wait for a submitted job future (primarily for deterministic testing)."""
        future = self._futures.get(job_id)
        if future is not None:
            future.result(timeout=timeout)

    def shutdown(self, wait: bool = True) -> None:
        self._executor.shutdown(wait=wait)

    def run_job(self, job_id: int) -> None:
        """Execute a material ingestion job with transient retry support."""
        while True:
            with self._session_factory() as session:
                job = session.get(IngestionJob, job_id)
                if job is None or job.material_id is None:
                    return
                material = session.get(Material, job.material_id)
                if material is None:
                    job.status = "failed"
                    job.current_stage = "failed"
                    job.error_message = "Referenced material no longer exists."
                    job.finished_at = utcnow()
                    session.commit()
                    return

                job.status = "running"
                job.current_stage = "extracting"
                job.progress_pct = 20
                job.error_message = None
                if job.started_at is None:
                    job.started_at = utcnow()
                job.log_json = _append_log(
                    job.log_json,
                    {
                        "stage": "extracting",
                        "attempt": job.retry_count + 1,
                        "modality": material.modality,
                    },
                )
                material.status = "processing"
                material.error_message = None
                session.commit()

                modality = material.modality
                file_path = (self._config.upload_dir / material.storage_path).resolve()

            try:
                if not file_path.is_file():
                    raise CorruptedMediaError(
                        f"Stored file is missing on disk: {material.storage_path}"
                    )

                extractor = get_extractor_for_modality(modality, self._registry)
                result = extractor.extract(file_path, self._config)

                with self._session_factory() as session:
                    job = session.get(IngestionJob, job_id)
                    material = session.get(Material, job.material_id) if job else None
                    if job is None or material is None:
                        return

                    # Clear prior segments on retry/reprocess.
                    # DocumentSegment relationship cascade also removes its old chunks.
                    existing_segments = session.scalars(
                        select(DocumentSegment).where(
                            DocumentSegment.material_id == material.id
                        )
                    ).all()
                    for seg in existing_segments:
                        session.delete(seg)
                    session.flush()

                    # Create sentence-aware chunks from every extracted segment.
                    chunker = TextChunker()
                    chunk_count = 0
                    for seg in result.segments:
                        segment = DocumentSegment(
                            material_id=material.id,
                            segment_index=seg.segment_index,
                            page_number=seg.page_number,
                            section_path=seg.section_path,
                            paragraph_index=seg.paragraph_index,
                            start_time_sec=seg.start_time_sec,
                            end_time_sec=seg.end_time_sec,
                            extraction_method=seg.extraction_method,
                            needs_ocr=seg.needs_ocr,
                            confidence=seg.confidence,
                            raw_text=seg.raw_text,
                        )
                        session.add(segment)
                        session.flush()
                        for chunk in chunker.chunk(seg.raw_text):
                            session.add(
                                TextChunk(
                                    course_id=job.course_id,
                                    lecture_id=material.lecture_id,
                                    material_id=material.id,
                                    segment_id=segment.id,
                                    chunk_index=chunk.chunk_index,
                                    heading_path=seg.section_path,
                                    page_number=seg.page_number,
                                    paragraph_index=seg.paragraph_index,
                                    start_time_sec=seg.start_time_sec,
                                    end_time_sec=seg.end_time_sec,
                                    char_start=chunk.char_start,
                                    char_end=chunk.char_end,
                                    token_count=chunk.token_count,
                                    text=chunk.text,
                                )
                            )
                            chunk_count += 1

                    session.flush()

                    # Extract and persist concepts from this material's newly created chunks.
                    material_chunks = session.scalars(
                        select(TextChunk)
                        .where(TextChunk.material_id == material.id)
                        .order_by(TextChunk.chunk_index)
                    ).all()
                    concept_count = persist_concepts(
                        session=session,
                        course_id=job.course_id,
                        lecture_id=material.lecture_id,
                        chunks=material_chunks,
                    )

                    # Rebuild the complete course relationship graph.
                    relation_count = persist_relations(
                        session=session,
                        course_id=job.course_id,
                    )

                    meta_payload = {
                        **result.metadata,
                        "warnings": result.warnings,
                        "segment_count": len(result.segments),
                        "chunk_count": chunk_count,
                        "concept_count": concept_count,
                        "relation_count": relation_count,
                    }
                    material.status = "ready"
                    material.error_message = None
                    material.metadata_json = json.dumps(meta_payload)

                    job.status = "completed"
                    job.current_stage = "completed"
                    job.progress_pct = 100
                    job.finished_at = utcnow()
                    job.log_json = _append_log(
                        job.log_json,
                        {
                            "stage": "completed",
                            "segment_count": len(result.segments),
                            "chunk_count": chunk_count,
                            "concept_count": concept_count,
                            "relation_count": relation_count,
                            "warnings": result.warnings,
                        },
                    )
                    session.commit()
                    logger.info(
                        "Ingestion job %s completed (%s segments, %s warnings)",
                        job_id,
                        len(result.segments),
                        len(result.warnings),
                    )
                    return

            except TransientIngestionError as exc:
                logger.warning("Transient error in job %s: %s", job_id, exc)
                should_retry = False
                backoff = self._retry_backoff_sec
                with self._session_factory() as session:
                    job = session.get(IngestionJob, job_id)
                    if job is None:
                        return
                    if job.retry_count < job.max_retries:
                        job.retry_count += 1
                        job.status = "retrying"
                        job.current_stage = "retrying"
                        job.error_message = str(exc)
                        job.log_json = _append_log(
                            job.log_json,
                            {
                                "stage": "retrying",
                                "retry_count": job.retry_count,
                                "error": str(exc),
                            },
                        )
                        session.commit()
                        should_retry = True
                        backoff = self._retry_backoff_sec * job.retry_count
                    else:
                        self._mark_failed(session, job, str(exc))
                        return
                if should_retry:
                    time.sleep(backoff)
                    continue

            except (CorruptedMediaError, UnsupportedFormatError, Exception) as exc:
                logger.error("Ingestion job %s failed: %s", job_id, exc)
                with self._session_factory() as session:
                    job = session.get(IngestionJob, job_id)
                    if job is not None:
                        self._mark_failed(session, job, str(exc))
                return

    @staticmethod
    def _mark_failed(session: Session, job: IngestionJob, message: str) -> None:
        job.status = "failed"
        job.current_stage = "failed"
        job.error_message = message
        job.finished_at = utcnow()
        job.log_json = _append_log(job.log_json, {"stage": "failed", "error": message})
        if job.material_id is not None:
            material = session.get(Material, job.material_id)
            if material is not None:
                material.status = "failed"
                material.error_message = message
        session.commit()
