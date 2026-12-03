"""Database engine, SQLite pragmas, FTS5 helper, and session management."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config as AlembicConfig
from flask import Flask, g
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """Base declarative class for all LectureLens ORM models."""


def _apply_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.close()


def create_db_engine(database_uri: str) -> Engine:
    """Create a SQLAlchemy engine configured for SQLite WAL concurrency."""
    engine = create_engine(
        database_uri,
        future=True,
        connect_args={"check_same_thread": False, "timeout": 15},
    )
    event.listen(engine, "connect", _apply_sqlite_pragmas)
    return engine


def check_fts5_support(engine: Engine) -> bool:
    """Return True if the bundled SQLite build supports the FTS5 extension."""
    try:
        with engine.connect() as conn:
            options = {
                row[0] for row in conn.execute(text("PRAGMA compile_options;")).all()
            }
            if "ENABLE_FTS5" in options:
                return True
            conn.execute(
                text(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS _fts5_probe USING fts5(content);"
                )
            )
            conn.execute(text("DROP TABLE IF EXISTS _fts5_probe;"))
            conn.commit()
            return True
    except Exception:
        return False


def ensure_fts5_table(engine: Engine) -> bool:
    """Create the text_chunks_fts virtual table when FTS5 is supported."""
    if not check_fts5_support(engine):
        return False
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS text_chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    course_id UNINDEXED,
                    heading_path,
                    text,
                    tokenize='porter unicode61'
                );
                """
            )
        )
    return True


def run_alembic_upgrade(backend_dir: Path, database_uri: str) -> None:
    """Run Alembic migrations up to head against the configured SQLite URL."""
    alembic_ini = backend_dir / "alembic.ini"
    alembic_cfg = AlembicConfig(str(alembic_ini))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", database_uri)
    command.upgrade(alembic_cfg, "head")


def seed_default_learner(session_factory: sessionmaker[Session]) -> None:
    """Ensure at least one default learner profile exists."""
    from app.models.assessment import Learner

    with session_factory() as session:
        existing = session.query(Learner).first()
        if existing is None:
            session.add(Learner(name="Default Learner"))
            session.commit()


def get_db_session(app: Flask) -> Session:
    """Return a request-scoped SQLAlchemy Session."""
    if "db_session" not in g:
        session_factory: sessionmaker[Session] = app.extensions["session_factory"]
        g.db_session = session_factory()
    return g.db_session


def close_db_session(_exception: BaseException | None = None) -> None:
    """Close request-scoped SQLAlchemy Session at teardown."""
    session: Session | None = g.pop("db_session", None)
    if session is not None:
        session.close()
