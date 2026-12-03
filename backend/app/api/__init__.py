"""Flask Blueprint registration."""

from __future__ import annotations

from flask import Flask

from app.api.courses import courses_bp
from app.api.jobs import jobs_bp
from app.api.knowledge import knowledge_bp
from app.api.learners import learners_bp
from app.api.lectures import lectures_bp
from app.api.materials import materials_bp
from app.api.system import system_bp


def register_blueprints(app: Flask) -> None:
    app.register_blueprint(system_bp)
    app.register_blueprint(courses_bp)
    app.register_blueprint(lectures_bp)
    app.register_blueprint(materials_bp)
    app.register_blueprint(jobs_bp)
    app.register_blueprint(learners_bp)
    app.register_blueprint(knowledge_bp)
