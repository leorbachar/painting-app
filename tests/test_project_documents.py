"""Tests for editable project-document validation."""

from pathlib import Path

import pytest
from flask import Flask

from painting_app import create_app
from painting_app.extensions import db
from painting_app.models import Region, Sketch, SketchVersion
from painting_app.project_documents import (
    ProjectDocumentError,
    validate_project_document,
)


@pytest.fixture
def document_app(tmp_path: Path) -> Flask:
    app = create_app(
        environment={
            "PAINTING_ENV": "testing",
            "PAINTING_DATABASE_URL": f"sqlite:///{tmp_path / 'documents.sqlite3'}",
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
        }
    )
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def _version() -> SketchVersion:
    sketch = Sketch(slug="document", title_en="Document")
    version = SketchVersion(
        sketch=sketch,
        version_number=1,
        width=100,
        height=80,
        source_sha256="a" * 64,
        normalized_path="document/v0001/normalized.png",
        line_art_path="document/v0001/line-art.png",
        region_map_path="document/v0001/region-map.png",
        processing_manifest_path="document/v0001/regions.json",
        processing_config={},
    )
    version.regions.append(
        Region(
            region_id=1,
            pixel_count=50,
            x=1,
            y=1,
            width=10,
            height=5,
        )
    )
    return version


def _document(version: SketchVersion) -> dict:
    return {
        "schema_version": 1,
        "sketch_version_id": version.id,
        "commands": [
            {"type": "fill", "regionId": 1, "color": "#FF0000"},
            {
                "type": "stroke",
                "color": "#00ff00",
                "width": 5,
                "clipRegionId": 1,
                "points": [{"x": 1, "y": 2}, {"x": 20.5, "y": 30}],
            },
            {
                "type": "erase",
                "width": 4,
                "points": [{"x": 2, "y": 3}],
            },
            {"type": "clear"},
        ],
        "viewport": {"zoom": 2, "panX": 10, "panY": -5},
    }


def test_accepts_and_normalizes_all_command_types(document_app: Flask) -> None:
    with document_app.app_context():
        version = _version()
        db.session.add(version)
        db.session.commit()

        normalized = validate_project_document(_document(version), version)

        assert normalized["commands"][0]["color"] == "#ff0000"
        assert normalized["commands"][1]["points"][1]["x"] == 20.5
        assert normalized["commands"][1]["clipRegionId"] == 1
        assert normalized["commands"][2]["type"] == "erase"
        assert normalized["commands"][3] == {"type": "clear"}
        assert normalized["viewport"]["zoom"] == 2.0


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda document: document["commands"][0].update(regionId=99),
            "invalid region",
        ),
        (
            lambda document: document["commands"][0].update(color="red"),
            "#RRGGBB",
        ),
        (
            lambda document: document["commands"][1]["points"][0].update(x=101),
            "out-of-bounds",
        ),
        (
            lambda document: document["commands"][1].update(clipRegionId=99),
            "invalid region",
        ),
        (
            lambda document: document["viewport"].update(zoom=5),
            "between 1 and 4",
        ),
        (
            lambda document: document.update(extra=True),
            "invalid fields",
        ),
    ],
)
def test_rejects_malformed_documents(
    document_app: Flask,
    mutate,
    message: str,
) -> None:
    with document_app.app_context():
        version = _version()
        db.session.add(version)
        db.session.commit()
        document = _document(version)
        mutate(document)

        with pytest.raises(ProjectDocumentError, match=message):
            validate_project_document(document, version)
