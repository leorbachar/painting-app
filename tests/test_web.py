"""Tests for bilingual painter-facing pages."""

from __future__ import annotations

from pathlib import Path

import pytest
from flask import Flask

from painting_app import create_app
from painting_app.extensions import db
from painting_app.models import Sketch, SketchStatus, SketchVersion


@pytest.fixture
def web_app(tmp_path: Path) -> Flask:
    app = create_app(
        environment={
            "PAINTING_ENV": "testing",
            "PAINTING_DATABASE_URL": f"sqlite:///{tmp_path / 'web.sqlite3'}",
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
        }
    )
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def test_gallery_defaults_to_english_ltr(web_app: Flask) -> None:
    response = web_app.test_client().get("/")

    assert response.status_code == 200
    assert b'<html lang="en" dir="ltr">' in response.data
    assert b"Choose a picture to paint" in response.data
    assert b'href="#main-content"' in response.data
    assert b'<main id="main-content"' in response.data


def test_browser_preference_selects_hebrew_rtl(web_app: Flask) -> None:
    response = web_app.test_client().get(
        "/",
        headers={"Accept-Language": "he-IL,he;q=0.9,en;q=0.8"},
    )

    assert response.status_code == 200
    assert b'<html lang="he" dir="rtl">' in response.data
    assert "בחרו ציור לצביעה".encode() in response.data
    assert 'aria-label="שפה"'.encode() in response.data


def test_language_switch_is_remembered_and_preserves_local_path(
    web_app: Flask,
) -> None:
    client = web_app.test_client()

    switched = client.get("/locale/he?next=/", follow_redirects=True)
    later = client.get("/", headers={"Accept-Language": "en"})

    assert switched.request.path == "/"
    assert b'<html lang="he" dir="rtl">' in switched.data
    assert b'<html lang="he" dir="rtl">' in later.data


def test_language_switch_rejects_external_redirect(web_app: Flask) -> None:
    response = web_app.test_client().get(
        "/locale/he?next=https://evil.example/",
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/"


def test_unsupported_locale_returns_json_not_found(web_app: Flask) -> None:
    response = web_app.test_client().get("/locale/it")

    assert response.status_code == 404
    assert response.json["error"]["code"] == "not_found"


def test_gallery_shows_only_published_sketches_with_locale_fallback(
    web_app: Flask,
) -> None:
    with web_app.app_context():
        published = Sketch(
            slug="published",
            title_en="Friendly dragon",
            title_he="דרקון ידידותי",
            status=SketchStatus.PUBLISHED,
        )
        published.versions.append(_version(published, 1))
        fallback = Sketch(
            slug="fallback",
            title_en="Happy robot",
            status=SketchStatus.PUBLISHED,
        )
        fallback.versions.append(_version(fallback, 1))
        draft = Sketch(
            slug="draft",
            title_en="Hidden draft",
            title_he="טיוטה מוסתרת",
            status=SketchStatus.DRAFT,
        )
        db.session.add_all([published, fallback, draft])
        db.session.flush()
        published.published_version = published.versions[0]
        fallback.published_version = fallback.versions[0]
        db.session.commit()

    client = web_app.test_client()
    client.get("/locale/he")
    response = client.get("/")

    assert "דרקון ידידותי".encode() in response.data
    assert b"Happy robot" in response.data
    assert b"Hidden draft" not in response.data
    assert "טיוטה מוסתרת".encode() not in response.data


def test_styles_use_direction_aware_logical_properties(web_app: Flask) -> None:
    response = web_app.test_client().get("/static/styles/app.css")
    stylesheet = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "margin-inline" in stylesheet
    assert "padding-inline" in stylesheet
    assert "inset-inline-start" in stylesheet
    assert "margin-left" not in stylesheet
    assert "margin-right" not in stylesheet


def test_painting_script_contains_region_fill_and_history_contract(
    web_app: Flask,
) -> None:
    response = web_app.test_client().get("/static/scripts/painting.js")
    script = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "regionPixels[pixelIndex + 1] << 8" in script
    assert 'type: "fill"' in script
    assert 'type: "clear"' in script
    assert '"destination-out"' in script
    assert '"destination-in"' in script
    assert "clipRegionId" in script
    assert 'type: activeTool === "eraser" ? "erase" : "stroke"' in script
    assert 'addEventListener("pointerdown"' in script
    assert 'addEventListener("pointermove"' in script
    assert "getCoalescedEvents" in script
    assert 'addEventListener("keydown"' in script
    assert "event.metaKey" in script
    assert "setPointerCapture" in script
    assert "zoom = Math.min(4" in script
    assert "panX" in script
    assert "panY" in script
    assert "undoStack" in script
    assert "redoStack" in script
    assert "window.confirm" in script
    assert "window.localStorage.setItem" in script
    assert "painting-recovery:" in script
    assert "expected_revision" in script
    assert '"X-CSRF-Token"' in script
    assert "window.setTimeout(persistProject, 1200)" in script
    assert "window.history.replaceState" in script
    assert 'thumbnail.toBlob(' in script
    assert "}/thumbnail`" in script


def test_projects_script_requires_confirmation_and_csrf(web_app: Flask) -> None:
    response = web_app.test_client().get("/static/scripts/projects.js")
    script = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "window.confirm" in script
    assert 'method: "DELETE"' in script
    assert '"X-CSRF-Token"' in script


def _version(sketch: Sketch, version_number: int) -> SketchVersion:
    return SketchVersion(
        sketch=sketch,
        version_number=version_number,
        width=10,
        height=10,
        source_sha256="a" * 64,
        normalized_path=f"{sketch.slug}/v0001/normalized.png",
        line_art_path=f"{sketch.slug}/v0001/visible-lines.png",
        region_map_path=f"{sketch.slug}/v0001/region-map.png",
        processing_manifest_path=f"{sketch.slug}/v0001/regions.json",
        processing_config={},
    )
