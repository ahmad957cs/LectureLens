"""System health and runtime capability inspection endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app
from sqlalchemy import text

from app.api.errors import success_response
from app.db import get_db_session
from app.services.capabilities import collect_capabilities

system_bp = Blueprint("system", __name__, url_prefix="/api")


@system_bp.get("/health")
def health() -> tuple[object, int]:
    """Return service liveness and database connectivity check."""
    session = get_db_session(current_app)
    session.execute(text("SELECT 1;"))
    return success_response(
        {
            "status": "ok",
            "service": "lecturelens-backend",
            "phase": 2,
            "fts5_supported": bool(current_app.extensions.get("fts5_supported", False)),
        }
    )


@system_bp.get("/capabilities")
def capabilities() -> tuple[object, int]:
    """Return real runtime environment, database, and ML/NLP library availability."""
    config = current_app.extensions["lecturelens_config"]
    return success_response(collect_capabilities(config))
