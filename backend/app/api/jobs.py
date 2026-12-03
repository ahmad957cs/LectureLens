"""Background ingestion job polling and retry endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app

from app.api.errors import ApiError, success_response
from app.api.materials import _serialize_job
from app.db import get_db_session
from app.models.course import IngestionJob, Material

jobs_bp = Blueprint("jobs", __name__, url_prefix="/api/jobs")


@jobs_bp.get("/<int:job_id>")
def get_job(job_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    job = session.get(IngestionJob, job_id)
    if job is None:
        raise ApiError(f"Job {job_id} not found.", status_code=404, code="NOT_FOUND")
    return success_response(_serialize_job(job))


@jobs_bp.post("/<int:job_id>/retry")
def retry_job(job_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    job = session.get(IngestionJob, job_id)
    if job is None:
        raise ApiError(f"Job {job_id} not found.", status_code=404, code="NOT_FOUND")
    if job.status not in {"failed", "completed"}:
        raise ApiError(
            f"Job {job_id} cannot be retried while in '{job.status}' state.",
            status_code=409,
            code="JOB_ACTIVE",
        )

    job.status = "queued"
    job.current_stage = "queued"
    job.progress_pct = 0
    job.retry_count = 0
    job.error_message = None
    job.finished_at = None
    if job.material_id is not None:
        mat = session.get(Material, job.material_id)
        if mat is not None:
            mat.status = "pending"
            mat.error_message = None
    session.commit()
    session.refresh(job)

    current_app.extensions["job_runner"].enqueue(job.id)
    return success_response(_serialize_job(job), status_code=202)
