"""Local startup entrypoint using Waitress (Windows-friendly) or Flask dev server."""

from __future__ import annotations

from waitress import serve

from app import create_app

app = create_app()

if __name__ == "__main__":
    cfg = app.extensions["lecturelens_config"]
    print(f"LectureLens backend running on http://{cfg.host}:{cfg.port}")
    serve(app, host=cfg.host, port=cfg.port, threads=4)
