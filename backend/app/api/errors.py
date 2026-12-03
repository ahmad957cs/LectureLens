"""Shared API error types and consistent JSON response envelopes."""

from __future__ import annotations

from typing import Any

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException


class ApiError(Exception):
    """Structured HTTP error raised by route handlers."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        code: str = "BAD_REQUEST",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


def success_response(
    data: Any, status_code: int = 200, meta: dict[str, Any] | None = None
) -> tuple[Any, int]:
    body: dict[str, Any] = {"data": data}
    if meta is not None:
        body["meta"] = meta
    return jsonify(body), status_code


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def handle_api_error(err: ApiError) -> tuple[Any, int]:
        payload: dict[str, Any] = {
            "error": {"code": err.code, "message": err.message}
        }
        if err.details is not None:
            payload["error"]["details"] = err.details
        return jsonify(payload), err.status_code

    @app.errorhandler(HTTPException)
    def handle_http_exception(err: HTTPException) -> tuple[Any, int]:
        return (
            jsonify(
                {
                    "error": {
                        "code": err.name.upper().replace(" ", "_"),
                        "message": err.description or err.name,
                    }
                }
            ),
            err.code or 500,
        )

    @app.errorhandler(Exception)
    def handle_unexpected_error(err: Exception) -> tuple[Any, int]:
        app.logger.exception("Unhandled server exception: %s", err)
        return (
            jsonify(
                {
                    "error": {
                        "code": "INTERNAL_SERVER_ERROR",
                        "message": "An unexpected internal error occurred.",
                    }
                }
            ),
            500,
        )
