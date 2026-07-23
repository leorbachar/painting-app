"""Tests for audited sketch publication and public asset visibility."""

from __future__ import annotations

from pathlib import Path

import pytest
from flask import Flask
from PIL import Image, ImageDraw

from painting_app import create_app
from painting_app.extensions import db
from painting_app.models import Sketch, SketchStatus
from painting_app.publication import PublicationError, publish_sketch
from painting_app.sketch_import import import_sketch


@pytest.fixture
def publication_app(tmp_path: Path) -> Flask:
    app = create_app(
        environment={
            "PAINTING_ENV": "testing",
            "PAINTING_DATABASE_URL": (
                f"sqlite:///{tmp_path / 'publication.sqlite3'}"
            ),
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
        }
    )
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def _source_image(path: Path, inset: int = 5) -> None:
    image = Image.new("RGB", (40, 40), "white")
    ImageDraw.Draw(image).rectangle(
        (inset, inset, 39 - inset, 39 - inset),
        outline="black",
    )
    image.save(path)


def test_audited_version_becomes_visible_with_real_preview(
    publication_app: Flask,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.png"
    _source_image(source)
    with publication_app.app_context():
        imported = import_sketch(
            source,
            slug="publishable",
            title_en="Publishable",
            title_he="מוכן לצביעה",
        )
        audit = publish_sketch("publishable", version_number=1)

        sketch = db.session.get(Sketch, imported.sketch_id)
        assert sketch is not None
        assert sketch.status is SketchStatus.PUBLISHED
        assert sketch.published_version_id == imported.sketch_version_id
        assert audit.region_count == 1

    client = publication_app.test_client()
    gallery = client.get("/")
    preview = client.get("/sketches/publishable/preview.png")
    region_map = client.get("/sketches/publishable/region-map.png")
    painting_page = client.get("/paint/publishable")

    assert b"Publishable" in gallery.data
    assert b"/sketches/publishable/preview.png" in gallery.data
    assert preview.status_code == 200
    assert preview.mimetype == "image/png"
    assert preview.data == (imported.asset_directory / "normalized.png").read_bytes()
    assert region_map.status_code == 200
    assert region_map.data == (
        imported.asset_directory / "region-map-rgb.png"
    ).read_bytes()
    assert painting_page.status_code == 200
    assert b'id="background-canvas"' in painting_page.data
    assert b'id="paint-canvas"' in painting_page.data
    assert b'id="line-art-canvas"' in painting_page.data
    assert b'data-tool="brush"' in painting_page.data
    assert b'data-tool="eraser"' in painting_page.data
    assert b'data-tool="pan"' in painting_page.data
    assert b'data-size="small"' in painting_page.data
    assert b'data-size="medium"' in painting_page.data
    assert b'data-size="large"' in painting_page.data
    assert b'data-brush-mode="bounded"' in painting_page.data
    assert b'data-brush-mode="free"' in painting_page.data
    assert b'id="zoom-in-button"' in painting_page.data
    assert b'id="zoom-out-button"' in painting_page.data
    assert b'data-region-map-url="/sketches/publishable/region-map.png"' in (
        painting_page.data
    )

    client.get("/locale/he")
    hebrew_page = client.get("/paint/publishable")
    assert b'<html lang="he" dir="rtl">' in hebrew_page.data
    assert "מוכן לצביעה".encode() in hebrew_page.data


def test_draft_preview_is_not_public(
    publication_app: Flask,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.png"
    _source_image(source)
    with publication_app.app_context():
        import_sketch(source, slug="draft-only", title_en="Draft only")

    response = publication_app.test_client().get(
        "/sketches/draft-only/preview.png"
    )

    assert response.status_code == 404


def test_tampered_region_map_blocks_publication(
    publication_app: Flask,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.png"
    _source_image(source)
    with publication_app.app_context():
        imported = import_sketch(
            source,
            slug="tampered",
            title_en="Tampered",
        )
        (imported.asset_directory / "region-map.png").write_bytes(
            b"not a region map"
        )

        with pytest.raises(PublicationError, match="cannot be decoded"):
            publish_sketch("tampered")

        sketch = db.session.get(Sketch, imported.sketch_id)
        assert sketch is not None
        assert sketch.status is SketchStatus.DRAFT
        assert sketch.published_version_id is None


def test_tampered_browser_region_map_blocks_publication(
    publication_app: Flask,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.png"
    _source_image(source)
    with publication_app.app_context():
        imported = import_sketch(
            source,
            slug="browser-map-tampered",
            title_en="Browser map tampered",
        )
        browser_map_path = imported.asset_directory / "region-map-rgb.png"
        with Image.open(browser_map_path) as opened:
            pixels = opened.convert("RGB")
        pixels.putpixel((10, 10), (255, 255, 0))
        pixels.save(browser_map_path)

        with pytest.raises(PublicationError, match="Browser region map IDs"):
            publish_sketch("browser-map-tampered")


def test_can_publish_an_explicit_older_version(
    publication_app: Flask,
    tmp_path: Path,
) -> None:
    first_source = tmp_path / "first.png"
    second_source = tmp_path / "second.png"
    _source_image(first_source, inset=5)
    _source_image(second_source, inset=7)
    with publication_app.app_context():
        first = import_sketch(first_source, slug="versioned", title_en="Versioned")
        import_sketch(second_source, slug="versioned", title_en="Versioned")

        audit = publish_sketch("versioned", version_number=1)

        sketch = db.session.get(Sketch, first.sketch_id)
        assert sketch is not None
        assert audit.version_number == 1
        assert sketch.published_version_id == first.sketch_version_id


def test_publish_sketch_command(
    publication_app: Flask,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.png"
    _source_image(source)
    with publication_app.app_context():
        import_sketch(source, slug="cli-publish", title_en="CLI publish")

    result = publication_app.test_cli_runner().invoke(
        args=["publish-sketch", "cli-publish", "--version", "1"]
    )

    assert result.exit_code == 0, result.output
    assert "Published cli-publish version 1 (1 regions, 40x40)" in result.output
