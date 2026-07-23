"""Tests for end-to-end versioned sketch imports."""

from __future__ import annotations

from pathlib import Path

import pytest
from flask import Flask
from PIL import Image, ImageDraw

from painting_app import create_app
from painting_app.extensions import db
from painting_app.image_normalization import ImageNormalizationError
from painting_app.models import Region, Sketch, SketchStatus, SketchVersion
from painting_app.sketch_import import SketchImportError, import_sketch


@pytest.fixture
def import_app(tmp_path: Path) -> Flask:
    app = create_app(
        environment={
            "PAINTING_ENV": "testing",
            "PAINTING_DATABASE_URL": f"sqlite:///{tmp_path / 'import.sqlite3'}",
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
        }
    )
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def _source_image(path: Path, color: str = "white") -> None:
    image = Image.new("RGB", (40, 40), color)
    ImageDraw.Draw(image).rectangle((5, 5, 34, 34), outline="black")
    image.save(path)


def test_import_publishes_assets_and_database_records(
    import_app: Flask,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.png"
    _source_image(source)

    with import_app.app_context():
        result = import_sketch(
            source,
            slug="friendly-dragon",
            title_en="Friendly dragon",
            title_he="דרקון ידידותי",
        )

        sketch = db.session.get(Sketch, result.sketch_id)
        version = db.session.get(SketchVersion, result.sketch_version_id)
        assert sketch is not None
        assert version is not None
        assert sketch.status is SketchStatus.DRAFT
        assert sketch.title_he == "דרקון ידידותי"
        assert result.version_number == 1
        assert result.region_count == 1
        assert len(version.regions) == 1
        assert version.processing_config["normalization"]["source_format"] == "PNG"

    assert result.asset_directory.name == "v0001"
    assert {path.name for path in result.asset_directory.iterdir()} == {
        "barrier-mask.png",
        "line-art.png",
        "normalized.png",
        "region-map.png",
        "region-map-rgb.png",
        "regions-overlay.png",
        "regions.json",
        "visible-lines.png",
    }


def test_reimport_creates_next_immutable_version(
    import_app: Flask,
    tmp_path: Path,
) -> None:
    first_source = tmp_path / "first.png"
    second_source = tmp_path / "second.png"
    _source_image(first_source)
    _source_image(second_source, color="#fefefe")

    with import_app.app_context():
        first = import_sketch(
            first_source,
            slug="sample",
            title_en="Sample",
        )
        second = import_sketch(
            second_source,
            slug="sample",
            title_en="Updated sample",
        )

        sketch = db.session.get(Sketch, first.sketch_id)
        assert sketch is not None
        assert [version.version_number for version in sketch.versions] == [1, 2]
        assert sketch.title_en == "Updated sample"
        assert first.asset_directory.is_dir()
        assert second.asset_directory.is_dir()


def test_invalid_source_rolls_back_database_and_assets(
    import_app: Flask,
    tmp_path: Path,
) -> None:
    source = tmp_path / "invalid.png"
    source.write_bytes(b"not an image")

    with import_app.app_context():
        with pytest.raises(ImageNormalizationError):
            import_sketch(source, slug="invalid", title_en="Invalid")

        assert db.session.scalar(db.select(Sketch)) is None
        assert not (Path(import_app.config["ASSET_ROOT"]) / "invalid").exists()


def test_rejects_unsafe_slug_before_processing(
    import_app: Flask,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.png"
    _source_image(source)

    with import_app.app_context():
        with pytest.raises(SketchImportError, match="Slug"):
            import_sketch(source, slug="../unsafe", title_en="Unsafe")

        assert db.session.scalar(db.select(SketchVersion)) is None
        assert db.session.scalar(db.select(Region)) is None


def test_import_sketch_cli_command(
    import_app: Flask,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.png"
    _source_image(source)

    result = import_app.test_cli_runner().invoke(
        args=[
            "import-sketch",
            str(source),
            "--slug",
            "cli-sample",
            "--title-en",
            "CLI sample",
            "--title-he",
            "דוגמת שורת פקודה",
        ]
    )

    assert result.exit_code == 0, result.output
    assert "Imported cli-sample version 1 with 1 regions" in result.output
    with import_app.app_context():
        sketch = db.session.scalar(
            db.select(Sketch).where(Sketch.slug == "cli-sample")
        )
        assert sketch is not None
        assert sketch.title_he == "דוגמת שורת פקודה"
