"""Flask application factory for LectureLens."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import Flask, send_from_directory
from flask_cors import CORS
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401 - register ORM models before migrations/metadata checks
from app.api import register_blueprints
from app.api.errors import register_error_handlers
from app.config import BASE_DIR, PROJECT_ROOT, AppConfig
from app.db import (
    close_db_session,
    create_db_engine,
    ensure_fts5_table,
    run_alembic_upgrade,
    seed_default_learner,
)
from app.logging_config import configure_logging
from app.services.model_registry import ModelRegistry
from app.workers.job_runner import IngestionJobRunner


def create_app(config_overrides: dict[str, Any] | None = None) -> Flask:
    """Create and configure a LectureLens Flask application instance."""
    config = AppConfig.from_overrides(config_overrides)
    config.ensure_directories()

    frontend_dist = PROJECT_ROOT / "frontend" / "dist"
    app = Flask(__name__, static_folder=None)
    app.config["TESTING"] = config.testing
    app.config["MAX_CONTENT_LENGTH"] = config.max_upload_mb * 1024 * 1024

    logger = configure_logging(config.log_dir, testing=config.testing)
    app.logger.handlers = logger.handlers
    app.logger.setLevel(logger.level)

    CORS(app, resources={r"/api/*": {"origins": "*"}})

    engine = create_db_engine(config.sqlalchemy_database_uri)
    if config.auto_migrate:
        run_alembic_upgrade(BASE_DIR, config.sqlalchemy_database_uri)
    fts5_supported = ensure_fts5_table(engine)

    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    seed_default_learner(session_factory)

    model_registry = ModelRegistry(config)
    job_runner = IngestionJobRunner(
        session_factory=session_factory,
        config=config,
        model_registry=model_registry,
    )
    job_runner.recover_stale_jobs()

    app.extensions["lecturelens_config"] = config
    app.extensions["db_engine"] = engine
    app.extensions["session_factory"] = session_factory
    app.extensions["fts5_supported"] = fts5_supported
    app.extensions["model_registry"] = model_registry
    app.extensions["job_runner"] = job_runner

    app.teardown_appcontext(close_db_session)
    register_error_handlers(app)
    register_blueprints(app)

    if frontend_dist.exists():
        _register_spa_serving(app, frontend_dist)

    app.logger.info(
        "LectureLens backend initialized (db=%s, fts5=%s)",
        config.db_path,
        fts5_supported,
    )
    return app


def _register_spa_serving(app: Flask, dist_dir: Path) -> None:
    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def serve_frontend(path: str):
        if path.startswith("api/"):
            return {"error": {"code": "NOT_FOUND", "message": "API endpoint not found."}}, 404
        candidate = (dist_dir / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(dist_dir.resolve()):
            return send_from_directory(dist_dir, path)
        return send_from_directory(dist_dir, "index.html")
