"""Material upload, listing, provenance segment viewing, and deletion endpoints."""

from __future__ import annotations

import json
from typing import Any

from flask import Blueprint, current_app, request
from sqlalchemy import select

from app.api.errors import ApiError, success_response
from app.db import get_db_session
from app.models.content import DocumentSegment
from app.models.course import IngestionJob, Lecture, Material
from app.services.ingestion.exceptions import UploadValidationError
from app.services.ingestion.validation import validate_and_stage_upload

materials_bp = Blueprint("materials", __name__, url_prefix="/api")


def _serialize_job(job: IngestionJob | None) -> dict[str, Any] | None:
    if job is None:
        return None
    log_data: dict[str, Any] = {}
    if job.log_json:
        try:
            log_data = json.loads(job.log_json)
        except Exception:
            log_data = {}
    return {
        "id": job.id,
        "course_id": job.course_id,
        "material_id": job.material_id,
        "job_type": job.job_type,
        "status": job.status,
        "current_stage": job.current_stage,
        "progress_pct": job.progress_pct,
        "retry_count": job.retry_count,
        "max_retries": job.max_retries,
        "log": log_data,
        "error_message": job.error_message,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }


def _serialize_material(
    material: Material, latest_job: IngestionJob | None = None
) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    if material.metadata_json:
        try:
            metadata = json.loads(material.metadata_json)
        except Exception:
            metadata = {}
    return {
        "id": material.id,
        "lecture_id": material.lecture_id,
        "filename": material.filename,
        "file_sha256": material.file_sha256,
        "file_size_bytes": material.file_size_bytes,
        "modality": material.modality,
        "mime_type": material.mime_type,
        "status": material.status,
        "error_message": material.error_message,
        "metadata": metadata,
        "latest_job": _serialize_job(latest_job),
        "created_at": material.created_at.isoformat() if material.created_at else None,
    }


def _serialize_segment(seg: DocumentSegment) -> dict[str, Any]:
    return {
        "id": seg.id,
        "material_id": seg.material_id,
        "segment_index": seg.segment_index,
        "page_number": seg.page_number,
        "section_path": seg.section_path,
        "paragraph_index": seg.paragraph_index,
        "start_time_sec": seg.start_time_sec,
        "end_time_sec": seg.end_time_sec,
        "extraction_method": seg.extraction_method,
        "needs_ocr": seg.needs_ocr,
        "confidence": seg.confidence,
        "raw_text": seg.raw_text,
    }


@materials_bp.get("/lectures/<int:lecture_id>/materials")
def list_materials(lecture_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    lecture = session.get(Lecture, lecture_id)
    if lecture is None:
        raise ApiError(f"Lecture {lecture_id} not found.", status_code=404, code="NOT_FOUND")

    materials = session.scalars(
        select(Material)
        .where(Material.lecture_id == lecture_id)
        .order_by(Material.created_at.desc(), Material.id.desc())
    ).all()

    items: list[dict[str, Any]] = []
    for mat in materials:
        latest_job = session.scalar(
            select(IngestionJob)
            .where(IngestionJob.material_id == mat.id)
            .order_by(IngestionJob.id.desc())
        )
        items.append(_serialize_material(mat, latest_job=latest_job))

    return success_response(items)


@materials_bp.post("/lectures/<int:lecture_id>/materials")
def upload_material(lecture_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    lecture = session.get(Lecture, lecture_id)
    if lecture is None:
        raise ApiError(f"Lecture {lecture_id} not found.", status_code=404, code="NOT_FOUND")

    if "file" not in request.files:
        raise ApiError(
            "Multipart form-data must include a 'file' field.",
            status_code=400,
            code="MISSING_FILE",
        )

    file_storage = request.files["file"]
    config = current_app.extensions["lecturelens_config"]

    try:
        staged = validate_and_stage_upload(
            file_storage=file_storage,
            course_id=lecture.course_id,
            upload_root=config.upload_dir,
            max_upload_mb=config.max_upload_mb,
        )
    except UploadValidationError as exc:
        raise ApiError(
            exc.message, status_code=exc.status_code, code=exc.code, details=exc.details
        ) from exc

    # Check SHA-256 duplicate within the same lecture (excluding failed prior attempts)
    duplicate = session.scalar(
        select(Material).where(
            Material.lecture_id == lecture_id,
            Material.file_sha256 == staged.sha256,
            Material.status != "failed",
        )
    )
    if duplicate is not None:
        staged.absolute_path.unlink(missing_ok=True)
        raise ApiError(
            f"Duplicate file detected: '{duplicate.filename}' with identical SHA-256 already exists in this lecture.",
            status_code=409,
            code="DUPLICATE_MATERIAL",
            details={
                "existing_material_id": duplicate.id,
                "existing_filename": duplicate.filename,
                "file_sha256": staged.sha256,
            },
        )

    material = Material(
        lecture_id=lecture_id,
        filename=staged.original_filename,
        storage_path=staged.storage_rel_path,
        file_sha256=staged.sha256,
        file_size_bytes=staged.size_bytes,
        modality=staged.modality,
        mime_type=staged.mime_type,
        status="pending",
    )
    session.add(material)
    session.flush()

    job = IngestionJob(
        course_id=lecture.course_id,
        material_id=material.id,
        job_type="ingest_material",
        status="queued",
        current_stage="queued",
        progress_pct=0,
    )
    session.add(job)
    session.commit()
    session.refresh(material)
    session.refresh(job)

    job_runner = current_app.extensions["job_runner"]
    job_runner.enqueue(job.id)

    return success_response(
        {"material": _serialize_material(material, latest_job=job), "job": _serialize_job(job)},
        status_code=202,
    )


@materials_bp.get("/materials/<int:material_id>")
def get_material(material_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    material = session.get(Material, material_id)
    if material is None:
        raise ApiError(f"Material {material_id} not found.", status_code=404, code="NOT_FOUND")
    latest_job = session.scalar(
        select(IngestionJob)
        .where(IngestionJob.material_id == material.id)
        .order_by(IngestionJob.id.desc())
    )
    return success_response(_serialize_material(material, latest_job=latest_job))


@materials_bp.get("/materials/<int:material_id>/segments")
def list_material_segments(material_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    material = session.get(Material, material_id)
    if material is None:
        raise ApiError(f"Material {material_id} not found.", status_code=404, code="NOT_FOUND")

    segments = session.scalars(
        select(DocumentSegment)
        .where(DocumentSegment.material_id == material_id)
        .order_by(DocumentSegment.segment_index.asc())
    ).all()

    return success_response(
        [_serialize_segment(seg) for seg in segments],
        meta={"material_id": material_id, "count": len(segments)},
    )


@materials_bp.delete("/materials/<int:material_id>")
def delete_material(material_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    material = session.get(Material, material_id)
    if material is None:
        raise ApiError(f"Material {material_id} not found.", status_code=404, code="NOT_FOUND")

    config = current_app.extensions["lecturelens_config"]
    stored_path = (config.upload_dir / material.storage_path).resolve()
    upload_root = config.upload_dir.resolve()

    session.delete(material)
    session.commit()

    if stored_path.is_file() and stored_path.is_relative_to(upload_root):
        stored_path.unlink(missing_ok=True)

    return success_response({"deleted": True, "id": material_id})
