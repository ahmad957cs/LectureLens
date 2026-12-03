"""Shared pytest fixtures for LectureLens backend tests."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app


@pytest.fixture()
def app(tmp_path: Path) -> Iterator[Flask]:
    db_file = tmp_path / "test_lecturelens.db"
    application = create_app(
        {
            "testing": True,
            "db_path": db_file,
            "upload_dir": tmp_path / "uploads",
            "index_dir": tmp_path / "indexes",
            "log_dir": tmp_path / "logs",
        }
    )
    yield application
    job_runner = application.extensions.get("job_runner")
    if job_runner is not None:
        job_runner.shutdown(wait=True)
    engine = application.extensions.get("db_engine")
    if engine is not None:
        engine.dispose()


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    return app.test_client()
