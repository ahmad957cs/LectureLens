"""Phase 1 unit tests: SQLite WAL, FTS5, Alembic migrations, and schema integrity."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from flask import Flask
from sqlalchemy import create_engine, inspect, text

from app.config import BASE_DIR
from app.db import check_fts5_support


def test_sqlite_wal_and_foreign_keys_enabled(app: Flask) -> None:
    engine = app.extensions["db_engine"]
    with engine.connect() as conn:
        journal_mode = conn.execute(text("PRAGMA journal_mode;")).scalar()
        foreign_keys = conn.execute(text("PRAGMA foreign_keys;")).scalar()
        busy_timeout = conn.execute(text("PRAGMA busy_timeout;")).scalar()

    assert str(journal_mode).lower() == "wal"
    assert bool(foreign_keys) is True
    assert int(busy_timeout) == 5000


def test_all_expected_tables_created_by_alembic(app: Flask) -> None:
    engine = app.extensions["db_engine"]
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    expected_tables = {
        "alembic_version",
        "courses",
        "lectures",
        "materials",
        "ingestion_jobs",
        "document_segments",
        "text_chunks",
        "generated_notes",
        "concepts",
        "concept_mentions",
        "concept_edges",
        "learners",
        "quizzes",
        "questions",
        "quiz_attempts",
        "question_responses",
        "learner_concept_states",
        "chunk_exposures",
    }
    assert expected_tables.issubset(table_names)


def test_fts5_virtual_table_matches_support(app: Flask) -> None:
    engine = app.extensions["db_engine"]
    supported = check_fts5_support(engine)
    assert supported == bool(app.extensions["fts5_supported"])
    if supported:
        inspector = inspect(engine)
        assert "text_chunks_fts" in inspector.get_table_names()


def test_alembic_upgrade_is_idempotent_and_preserves_data(tmp_path: Path) -> None:
    db_file = tmp_path / "migration_preserve.db"
    db_uri = f"sqlite:///{db_file.as_posix()}"

    alembic_cfg = AlembicConfig(str(BASE_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_uri)

    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_uri, future=True)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO courses (title, code, description, created_at, updated_at) "
                "VALUES ('Operating Systems', 'CS301', 'Core OS', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);"
            )
        )
    engine.dispose()

    # Re-running upgrade head must succeed cleanly and preserve existing rows
    command.upgrade(alembic_cfg, "head")

    verify_engine = create_engine(db_uri, future=True)
    with verify_engine.connect() as conn:
        titles = conn.execute(text("SELECT title FROM courses;")).scalars().all()
    verify_engine.dispose()

    assert titles == ["Operating Systems"]
