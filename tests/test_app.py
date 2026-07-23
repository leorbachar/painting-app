"""Service and route tests for the Flask application."""

from pathlib import Path
from typing import Any

import pytest
from flask import Flask, request

from painting_app import create_app


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    return create_app(
        environment={
            "PAINTING_ENV": "testing",
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
        }
    )


def test_health_endpoint(app: Flask) -> None:
    response = app.test_client().get("/health")

    assert response.status_code == 200
    assert response.json == {
        "schema_version": 1,
        "service": "painting-app",
        "status": "ok",
    }
    assert response.headers["X-Request-ID"]
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert app.config["SESSION_COOKIE_SECURE"] is False


def test_preserves_valid_request_id(app: Flask) -> None:
    response = app.test_client().get(
        "/health",
        headers={"X-Request-ID": "test-request_123"},
    )

    assert response.headers["X-Request-ID"] == "test-request_123"


def test_replaces_unsafe_request_id(app: Flask) -> None:
    response = app.test_client().get(
        "/health",
        headers={"X-Request-ID": "unsafe request id"},
    )

    assert response.headers["X-Request-ID"] != "unsafe request id"


def test_not_found_is_json(app: Flask) -> None:
    response = app.test_client().get("/missing")

    assert response.status_code == 404
    assert response.json["error"]["code"] == "not_found"
    assert response.json["error"]["request_id"]


def test_upload_limit_returns_json(app: Flask) -> None:
    app.config["MAX_CONTENT_LENGTH"] = 4

    @app.post("/test-upload")
    def test_upload() -> dict[str, Any]:
        return {"size": len(request.get_data())}

    response = app.test_client().post(
        "/test-upload",
        data=b"12345",
        content_type="application/octet-stream",
    )

    assert response.status_code == 413
    assert response.json["error"]["code"] == "request_entity_too_large"


def test_proxy_headers_are_ignored_without_trust(app: Flask) -> None:
    @app.get("/test-request")
    def inspect_request() -> dict[str, str | None]:
        return {
            "host": request.host,
            "remote_address": request.remote_addr,
            "scheme": request.scheme,
        }

    response = app.test_client().get(
        "/test-request",
        headers={
            "X-Forwarded-For": "203.0.113.10",
            "X-Forwarded-Host": "paint.example",
            "X-Forwarded-Proto": "https",
        },
    )

    assert response.json == {
        "host": "localhost",
        "remote_address": "127.0.0.1",
        "scheme": "http",
    }


def test_one_trusted_proxy_hop_is_applied(tmp_path: Path) -> None:
    app = create_app(
        environment={
            "PAINTING_ENV": "testing",
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
            "PAINTING_TRUSTED_PROXY_HOPS": "1",
        }
    )

    @app.get("/test-request")
    def inspect_request() -> dict[str, str | None]:
        return {
            "host": request.host,
            "remote_address": request.remote_addr,
            "scheme": request.scheme,
        }

    response = app.test_client().get(
        "/test-request",
        headers={
            "X-Forwarded-For": "203.0.113.10",
            "X-Forwarded-Host": "paint.example",
            "X-Forwarded-Proto": "https",
        },
    )

    assert response.json == {
        "host": "paint.example",
        "remote_address": "203.0.113.10",
        "scheme": "https",
    }
