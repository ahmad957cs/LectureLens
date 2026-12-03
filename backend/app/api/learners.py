"""Learner profile endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app, request
from sqlalchemy import select

from app.api.errors import ApiError, success_response
from app.db import get_db_session
from app.models.assessment import Learner

learners_bp = Blueprint("learners", __name__, url_prefix="/api/learners")


@learners_bp.get("")
def list_learners() -> tuple[object, int]:
    session = get_db_session(current_app)
    learners = session.scalars(select(Learner).order_by(Learner.id.asc())).all()
    return success_response([learner.to_dict() for learner in learners])


@learners_bp.post("")
def create_learner() -> tuple[object, int]:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ApiError("Request body must be a JSON object.", status_code=400)

    name = str(payload.get("name", "")).strip()
    if not name:
        raise ApiError("Learner name is required.", status_code=422, code="VALIDATION_ERROR")
    if len(name) > 120:
        raise ApiError("Learner name must be 120 characters or fewer.", status_code=422, code="VALIDATION_ERROR")

    email_raw = payload.get("email")
    email = str(email_raw).strip() if email_raw is not None else None
    if email == "":
        email = None

    session = get_db_session(current_app)
    learner = Learner(name=name, email=email)
    session.add(learner)
    session.commit()
    session.refresh(learner)
    return success_response(learner.to_dict(), status_code=201)
