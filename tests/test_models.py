"""Tests for the initial persistent domain model."""

from __future__ import annotations

from pathlib import Path

import pytest
from flask import Flask
from sqlalchemy.exc import IntegrityError

from painting_app import create_app
from painting_app.extensions import db
from painting_app.models import (
    ASSET_SCHEMA_VERSION,
    PROJECT_DOCUMENT_SCHEMA_VERSION,
    Project,
    ProjectRevision,
    Region,
    Sketch,
    SketchStatus,
    SketchVersion,
)


@pytest.fixture
def database_app(tmp_path: Path) -> Flask:
    app = create_app(
        environment={
            "PAINTING_ENV": "testing",
            "PAINTING_DATABASE_URL": f"sqlite:///{tmp_path / 'test.sqlite3'}",
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
        }
    )
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def _sketch_version() -> SketchVersion:
    sketch = Sketch(
        slug="sample",
        title_en="Sample",
        title_he="דוגמה",
        status=SketchStatus.DRAFT,
    )
    version = SketchVersion(
        sketch=sketch,
        version_number=1,
        width=100,
        height=80,
        source_sha256="a" * 64,
        normalized_path="sample/1/normalized.png",
        line_art_path="sample/1/visible-lines.png",
        region_map_path="sample/1/region-map.png",
        processing_manifest_path="sample/1/regions.json",
        processing_config={"line_threshold": 180},
    )
    return version


def test_sketch_version_and_region_relationships(database_app: Flask) -> None:
    with database_app.app_context():
        version = _sketch_version()
        version.regions.append(
            Region(
                region_id=1,
                pixel_count=500,
                x=2,
                y=3,
                width=20,
                height=25,
                name_en="Hat",
                name_he="כובע",
            )
        )
        db.session.add(version)
        db.session.commit()

        stored = db.session.get(SketchVersion, version.id)
        assert stored is not None
        assert stored.asset_schema_version == ASSET_SCHEMA_VERSION
        assert stored.sketch.title_he == "דוגמה"
        assert stored.regions[0].region_id == 1
        assert stored.regions[0].enabled is True


def test_project_revisions_store_versioned_editable_documents(
    database_app: Flask,
) -> None:
    with database_app.app_context():
        version = _sketch_version()
        project = Project(
            owner_session_id="opaque-session-id",
            sketch_version=version,
            title="My painting",
            current_revision_number=1,
        )
        project.revisions.append(
            ProjectRevision(
                revision_number=1,
                document={
                    "schema_version": PROJECT_DOCUMENT_SCHEMA_VERSION,
                    "region_colors": {"1": "#ff0000"},
                    "strokes": [],
                },
            )
        )
        db.session.add(project)
        db.session.commit()

        stored = db.session.get(Project, project.id)
        assert stored is not None
        assert stored.document_schema_version == PROJECT_DOCUMENT_SCHEMA_VERSION
        assert stored.revisions[0].document["region_colors"]["1"] == "#ff0000"
        assert stored.sketch_version.version_number == 1


def test_region_id_is_unique_within_sketch_version(
    database_app: Flask,
) -> None:
    with database_app.app_context():
        version = _sketch_version()
        for _ in range(2):
            version.regions.append(
                Region(
                    region_id=1,
                    pixel_count=10,
                    x=0,
                    y=0,
                    width=2,
                    height=5,
                )
            )
        db.session.add(version)

        with pytest.raises(IntegrityError):
            db.session.commit()


def test_revision_number_is_unique_within_project(
    database_app: Flask,
) -> None:
    with database_app.app_context():
        project = Project(
            owner_session_id="opaque-session-id",
            sketch_version=_sketch_version(),
        )
        project.revisions.extend(
            [
                ProjectRevision(revision_number=1, document={}),
                ProjectRevision(revision_number=1, document={}),
            ]
        )
        db.session.add(project)

        with pytest.raises(IntegrityError):
            db.session.commit()


def test_deleting_sketch_cascades_to_versions_and_regions(
    database_app: Flask,
) -> None:
    with database_app.app_context():
        version = _sketch_version()
        version.regions.append(
            Region(
                region_id=1,
                pixel_count=10,
                x=0,
                y=0,
                width=2,
                height=5,
            )
        )
        sketch = version.sketch
        db.session.add(sketch)
        db.session.commit()
        version_id = version.id
        region_id = version.regions[0].id

        db.session.delete(sketch)
        db.session.commit()

        assert db.session.get(SketchVersion, version_id) is None
        assert db.session.get(Region, region_id) is None
