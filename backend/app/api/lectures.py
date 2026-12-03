"""Lecture CRUD REST endpoints scoped to Courses."""

from __future__ import annotations

from flask import Blueprint, current_app, request
from sqlalchemy import func, select

from app.api.errors import ApiError, success_response
from app.db import get_db_session
from app.models.course import Course, Lecture

lectures_bp = Blueprint("lectures", __name__, url_prefix="/api")


def _get_json_body() -> dict:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ApiError("Request body must be a JSON object.", status_code=400)
    return payload


@lectures_bp.get("/courses/<int:course_id>/lectures")
def list_lectures(course_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    course = session.get(Course, course_id)
    if course is None:
        raise ApiError(f"Course {course_id} not found.", status_code=404, code="NOT_FOUND")
    lectures = session.scalars(
        select(Lecture)
        .where(Lecture.course_id == course_id)
        .order_by(Lecture.order_index.asc(), Lecture.id.asc())
    ).all()
    return success_response([lecture.to_dict() for lecture in lectures])


@lectures_bp.post("/courses/<int:course_id>/lectures")
def create_lecture(course_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    course = session.get(Course, course_id)
    if course is None:
        raise ApiError(f"Course {course_id} not found.", status_code=404, code="NOT_FOUND")

    payload = _get_json_body()
    title = str(payload.get("title", "")).strip()
    if not title:
        raise ApiError("Lecture title is required.", status_code=422, code="VALIDATION_ERROR")
    if len(title) > 200:
        raise ApiError("Lecture title must be 200 characters or fewer.", status_code=422, code="VALIDATION_ERROR")

    if "order_index" in payload and payload["order_index"] is not None:
        try:
            order_index = int(payload["order_index"])
        except (TypeError, ValueError) as exc:
            raise ApiError("order_index must be an integer.", status_code=422, code="VALIDATION_ERROR") from exc
        if order_index < 1:
            raise ApiError("order_index must be >= 1.", status_code=422, code="VALIDATION_ERROR")
    else:
        max_order = session.scalar(
            select(func.max(Lecture.order_index)).where(Lecture.course_id == course_id)
        )
        order_index = (max_order or 0) + 1

    desc_raw = payload.get("description")
    description = str(desc_raw).strip() if desc_raw is not None else None
    if description == "":
        description = None

    lecture = Lecture(
        course_id=course_id,
        title=title,
        order_index=order_index,
        description=description,
    )
    session.add(lecture)
    session.commit()
    session.refresh(lecture)
    return success_response(lecture.to_dict(), status_code=201)


@lectures_bp.get("/lectures/<int:lecture_id>")
def get_lecture(lecture_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    lecture = session.get(Lecture, lecture_id)
    if lecture is None:
        raise ApiError(f"Lecture {lecture_id} not found.", status_code=404, code="NOT_FOUND")
    return success_response(lecture.to_dict())


@lectures_bp.patch("/lectures/<int:lecture_id>")
def update_lecture(lecture_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    lecture = session.get(Lecture, lecture_id)
    if lecture is None:
        raise ApiError(f"Lecture {lecture_id} not found.", status_code=404, code="NOT_FOUND")

    payload = _get_json_body()
    if "title" in payload:
        title = str(payload["title"] or "").strip()
        if not title:
            raise ApiError("Lecture title cannot be empty.", status_code=422, code="VALIDATION_ERROR")
        if len(title) > 200:
            raise ApiError("Lecture title must be 200 characters or fewer.", status_code=422, code="VALIDATION_ERROR")
        lecture.title = title

    if "order_index" in payload and payload["order_index"] is not None:
        try:
            order_index = int(payload["order_index"])
        except (TypeError, ValueError) as exc:
            raise ApiError("order_index must be an integer.", status_code=422, code="VALIDATION_ERROR") from exc
        if order_index < 1:
            raise ApiError("order_index must be >= 1.", status_code=422, code="VALIDATION_ERROR")
        lecture.order_index = order_index

    if "description" in payload:
        desc = str(payload["description"]).strip() if payload["description"] is not None else None
        lecture.description = desc or None

    session.commit()
    session.refresh(lecture)
    return success_response(lecture.to_dict())


@lectures_bp.delete("/lectures/<int:lecture_id>")
def delete_lecture(lecture_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    lecture = session.get(Lecture, lecture_id)
    if lecture is None:
        raise ApiError(f"Lecture {lecture_id} not found.", status_code=404, code="NOT_FOUND")
    session.delete(lecture)
    session.commit()
    return success_response({"deleted": True, "id": lecture_id})
