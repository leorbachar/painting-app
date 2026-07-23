"""Flask application factory."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Mapping
from typing import Any

from flask import Flask, Response, g, jsonify, request
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from painting_app.commands import register_commands
from painting_app.config import ConfigurationError, Settings
from painting_app.extensions import db, migrate
from painting_app.i18n import init_i18n
from painting_app.logging_config import configure_logging

LOGGER = logging.getLogger(__name__)


def create_app(
    config_overrides: Mapping[str, Any] | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> Flask:
    """Create and configure a painting application instance."""

    settings = Settings.from_environment(environment)
    settings.prepare_development_directories()
    app = Flask(__name__)
    app.config.from_mapping(settings.as_flask_config())
    if config_overrides:
        if settings.environment != "testing":
            raise ConfigurationError(
                "Programmatic configuration overrides are allowed only in tests"
            )
        app.config.from_mapping(config_overrides)

    configure_logging(str(app.config["LOG_LEVEL"]))
    db.init_app(app)
    migrate.init_app(app, db, compare_type=True)
    init_i18n(app)
    from painting_app import models

    del models
    _apply_proxy_fix(app)
    _register_request_logging(app)
    _register_routes(app)
    _register_error_handlers(app)
    register_commands(app)
    from painting_app.web import web

    app.register_blueprint(web)
    from painting_app.projects import projects

    app.register_blueprint(projects)
    return app


def _apply_proxy_fix(app: Flask) -> None:
    hops = int(app.config["TRUSTED_PROXY_HOPS"])
    if hops:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=hops,
            x_proto=hops,
            x_host=hops,
            x_port=hops,
            x_prefix=hops,
        )


def _register_request_logging(app: Flask) -> None:
    @app.before_request
    def begin_request() -> None:
        g.request_started = time.monotonic()
        request_id = request.headers.get("X-Request-ID", "")
        g.request_id = (
            request_id
            if _valid_request_id(request_id)
            else uuid.uuid4().hex
        )

    @app.after_request
    def finish_request(response: Response) -> Response:
        elapsed_ms = round((time.monotonic() - g.request_started) * 1000, 2)
        response.headers["X-Request-ID"] = g.request_id
        LOGGER.info(
            "request_complete",
            extra={
                "request_id": g.request_id,
                "method": request.method,
                "path": request.path,
                "status": response.status_code,
                "duration_ms": elapsed_ms,
                "remote_address": request.remote_addr,
            },
        )
        return response


def _register_routes(app: Flask) -> None:
    @app.get("/health")
    def health() -> tuple[Response, int]:
        return jsonify(
            {
                "status": "ok",
                "service": "painting-app",
                "schema_version": 1,
            }
        ), 200


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException) -> tuple[Response, int]:
        return jsonify(
            {
                "error": {
                    "code": error.name.lower().replace(" ", "_"),
                    "message": error.description,
                    "request_id": getattr(g, "request_id", None),
                }
            }
        ), error.code or 500

    @app.errorhandler(Exception)
    def handle_unexpected_error(error: Exception) -> tuple[Response, int]:
        LOGGER.exception(
            "unhandled_exception",
            extra={"request_id": getattr(g, "request_id", None)},
        )
        return jsonify(
            {
                "error": {
                    "code": "internal_server_error",
                    "message": "An unexpected error occurred.",
                    "request_id": getattr(g, "request_id", None),
                }
            }
        ), 500


def _valid_request_id(value: str) -> bool:
    return 0 < len(value) <= 128 and all(
        character.isalnum() or character in "-_."
        for character in value
    )
