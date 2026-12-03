"""Course CRUD REST endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app, request
from sqlalchemy import select

from app.api.errors import ApiError, success_response
from app.db import get_db_session
from app.models.course import Course

courses_bp = Blueprint("courses", __name__, url_prefix="/api/courses")


def _get_json_body() -> dict:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ApiError("Request body must be a JSON object.", status_code=400)
    return payload


@courses_bp.get("")
def list_courses() -> tuple[object, int]:
    session = get_db_session(current_app)
    courses = session.scalars(select(Course).order_by(Course.created_at.desc(), Course.id.desc())).all()
    return success_response([course.to_dict(include_lectures=True) for course in courses])


@courses_bp.post("")
def create_course() -> tuple[object, int]:
    payload = _get_json_body()
    title = str(payload.get("title", "")).strip()
    if not title:
        raise ApiError("Course title is required.", status_code=422, code="VALIDATION_ERROR")
    if len(title) > 200:
        raise ApiError("Course title must be 200 characters or fewer.", status_code=422, code="VALIDATION_ERROR")

    code_raw = payload.get("code")
    code = str(code_raw).strip() if code_raw is not None else None
    if code == "":
        code = None
    if code is not None and len(code) > 40:
        raise ApiError("Course code must be 40 characters or fewer.", status_code=422, code="VALIDATION_ERROR")

    desc_raw = payload.get("description")
    description = str(desc_raw).strip() if desc_raw is not None else None
    if description == "":
        description = None

    session = get_db_session(current_app)
    course = Course(title=title, code=code, description=description)
    session.add(course)
    session.commit()
    session.refresh(course)
    return success_response(course.to_dict(include_lectures=True), status_code=201)


@courses_bp.get("/<int:course_id>")
def get_course(course_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    course = session.get(Course, course_id)
    if course is None:
        raise ApiError(f"Course {course_id} not found.", status_code=404, code="NOT_FOUND")
    return success_response(course.to_dict(include_lectures=True))


@courses_bp.patch("/<int:course_id>")
def update_course(course_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    course = session.get(Course, course_id)
    if course is None:
        raise ApiError(f"Course {course_id} not found.", status_code=404, code="NOT_FOUND")

    payload = _get_json_body()
    if "title" in payload:
        title = str(payload["title"] or "").strip()
        if not title:
            raise ApiError("Course title cannot be empty.", status_code=422, code="VALIDATION_ERROR")
        if len(title) > 200:
            raise ApiError("Course title must be 200 characters or fewer.", status_code=422, code="VALIDATION_ERROR")
        course.title = title

    if "code" in payload:
        code = str(payload["code"]).strip() if payload["code"] is not None else None
        if code and len(code) > 40:
            raise ApiError("Course code must be 40 characters or fewer.", status_code=422, code="VALIDATION_ERROR")
        course.code = code or None

    if "description" in payload:
        desc = str(payload["description"]).strip() if payload["description"] is not None else None
        course.description = desc or None

    session.commit()
    session.refresh(course)
    return success_response(course.to_dict(include_lectures=True))


@courses_bp.delete("/<int:course_id>")
def delete_course(course_id: int) -> tuple[object, int]:
    session = get_db_session(current_app)
    course = session.get(Course, course_id)
    if course is None:
        raise ApiError(f"Course {course_id} not found.", status_code=404, code="NOT_FOUND")
    session.delete(course)
    session.commit()
    return success_response({"deleted": True, "id": course_id})
