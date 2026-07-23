"""Tests for session-owned project creation, loading, and revision saves."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from flask import Flask
from PIL import Image, ImageDraw

from painting_app import create_app
from painting_app.extensions import db
from painting_app.models import Project, ProjectRevision
from painting_app.publication import publish_sketch
from painting_app.security import CSRF_SESSION_KEY
from painting_app.sketch_import import import_sketch


@pytest.fixture
def projects_app(tmp_path: Path) -> Flask:
    app = create_app(
        environment={
            "PAINTING_ENV": "testing",
            "PAINTING_DATABASE_URL": f"sqlite:///{tmp_path / 'projects.sqlite3'}",
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
        }
    )
    source = tmp_path / "source.png"
    image = Image.new("RGB", (40, 40), "white")
    ImageDraw.Draw(image).rectangle((5, 5, 34, 34), outline="black")
    image.save(source)
    with app.app_context():
        db.create_all()
        imported = import_sketch(source, slug="project-sketch", title_en="Project")
        publish_sketch("project-sketch")
        app.config["TEST_SKETCH_VERSION_ID"] = imported.sketch_version_id
        yield app
        db.session.remove()
        db.drop_all()


def _document(app: Flask, color: str = "#ff0000") -> dict:
    return {
        "schema_version": 1,
        "sketch_version_id": app.config["TEST_SKETCH_VERSION_ID"],
        "commands": [{"type": "fill", "regionId": 1, "color": color}],
        "viewport": {"zoom": 1, "panX": 0, "panY": 0},
    }


def _csrf(client, app: Flask) -> str:
    client.get("/paint/project-sketch")
    with client.session_transaction() as session:
        return session[CSRF_SESSION_KEY]


def _thumbnail_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (160, 120), "#abcdef").save(buffer, format="PNG")
    return buffer.getvalue()


def test_create_load_and_append_immutable_revision(projects_app: Flask) -> None:
    client = projects_app.test_client()
    token = _csrf(client, projects_app)

    created = client.post(
        "/api/projects",
        json={"sketch_slug": "project-sketch", "document": _document(projects_app)},
        headers={"X-CSRF-Token": token},
    )
    project_id = created.json["id"]
    loaded = client.get(f"/api/projects/{project_id}")
    saved = client.put(
        f"/api/projects/{project_id}",
        json={
            "expected_revision": 1,
            "document": _document(projects_app, "#00ff00"),
        },
        headers={"X-CSRF-Token": token},
    )

    assert created.status_code == 201
    assert created.json["revision"] == 1
    assert loaded.status_code == 200
    assert loaded.json["document"]["commands"][0]["color"] == "#ff0000"
    assert saved.status_code == 200
    assert saved.json["revision"] == 2
    assert saved.json["document"]["commands"][0]["color"] == "#00ff00"
    with projects_app.app_context():
        assert db.session.get(Project, project_id).current_revision_number == 2
        assert db.session.query(ProjectRevision).count() == 2


def test_mutations_require_csrf_token(projects_app: Flask) -> None:
    response = projects_app.test_client().post(
        "/api/projects",
        json={"sketch_slug": "project-sketch", "document": _document(projects_app)},
    )

    assert response.status_code == 403
    assert response.json["error"]["code"] == "csrf_failed"


def test_project_is_hidden_from_another_session(projects_app: Flask) -> None:
    owner = projects_app.test_client()
    token = _csrf(owner, projects_app)
    created = owner.post(
        "/api/projects",
        json={"sketch_slug": "project-sketch", "document": _document(projects_app)},
        headers={"X-CSRF-Token": token},
    )

    stranger = projects_app.test_client()
    response = stranger.get(f"/api/projects/{created.json['id']}")

    assert response.status_code == 404
    assert response.json["error"]["code"] == "project_not_found"


def test_stale_revision_cannot_replace_newer_work(projects_app: Flask) -> None:
    client = projects_app.test_client()
    token = _csrf(client, projects_app)
    created = client.post(
        "/api/projects",
        json={"sketch_slug": "project-sketch", "document": _document(projects_app)},
        headers={"X-CSRF-Token": token},
    )
    project_id = created.json["id"]
    first_save = client.put(
        f"/api/projects/{project_id}",
        json={"expected_revision": 1, "document": _document(projects_app)},
        headers={"X-CSRF-Token": token},
    )
    stale_save = client.put(
        f"/api/projects/{project_id}",
        json={"expected_revision": 1, "document": _document(projects_app)},
        headers={"X-CSRF-Token": token},
    )

    assert first_save.status_code == 200
    assert stale_save.status_code == 409
    assert stale_save.json["error"]["code"] == "revision_conflict"
    assert stale_save.json["error"]["current_revision"] == 2


def test_invalid_document_is_not_persisted(projects_app: Flask) -> None:
    client = projects_app.test_client()
    token = _csrf(client, projects_app)
    document = _document(projects_app)
    document["commands"][0]["regionId"] = 999

    response = client.post(
        "/api/projects",
        json={"sketch_slug": "project-sketch", "document": document},
        headers={"X-CSRF-Token": token},
    )

    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_document"
    with projects_app.app_context():
        assert db.session.query(Project).count() == 0


def test_list_thumbnail_resume_and_delete_owned_project(
    projects_app: Flask,
) -> None:
    client = projects_app.test_client()
    token = _csrf(client, projects_app)
    created = client.post(
        "/api/projects",
        json={"sketch_slug": "project-sketch", "document": _document(projects_app)},
        headers={"X-CSRF-Token": token},
    )
    project_id = created.json["id"]

    thumbnail = client.put(
        f"/api/projects/{project_id}/thumbnail",
        data=_thumbnail_bytes(),
        content_type="image/png",
        headers={"X-CSRF-Token": token},
    )
    listing = client.get("/api/projects")
    page = client.get("/my-paintings")
    resume = client.get(f"/paint/project-sketch?project={project_id}")
    private_thumbnail = client.get(f"/projects/{project_id}/thumbnail.png")

    assert thumbnail.status_code == 200
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json["projects"]] == [project_id]
    assert page.status_code == 200
    assert f"/paint/project-sketch?project={project_id}".encode() in page.data
    assert f"/projects/{project_id}/thumbnail.png".encode() in page.data
    assert resume.status_code == 200
    assert (
        f"/projects/{project_id}/assets/background.png".encode()
        in resume.data
    )
    assert (
        client.get(f"/projects/{project_id}/assets/region-map.png").status_code
        == 200
    )
    assert private_thumbnail.status_code == 200
    assert private_thumbnail.mimetype == "image/png"

    stranger = projects_app.test_client()
    assert stranger.get("/api/projects").json == {"projects": []}
    assert stranger.get(f"/projects/{project_id}/thumbnail.png").status_code == 404
    assert (
        stranger.get(f"/paint/project-sketch?project={project_id}").status_code
        == 404
    )

    with projects_app.app_context():
        project = db.session.get(Project, project_id)
        thumbnail_path = (
            Path(projects_app.config["ASSET_ROOT"]) / project.thumbnail_path
        )
        assert thumbnail_path.is_file()

    deleted = client.delete(
        f"/api/projects/{project_id}",
        headers={"X-CSRF-Token": token},
    )

    assert deleted.status_code == 204
    assert not thumbnail_path.exists()
    with projects_app.app_context():
        assert db.session.get(Project, project_id) is None
        assert db.session.query(ProjectRevision).count() == 0


def test_rejects_invalid_thumbnail(projects_app: Flask) -> None:
    client = projects_app.test_client()
    token = _csrf(client, projects_app)
    created = client.post(
        "/api/projects",
        json={"sketch_slug": "project-sketch", "document": _document(projects_app)},
        headers={"X-CSRF-Token": token},
    )

    response = client.put(
        f"/api/projects/{created.json['id']}/thumbnail",
        data=b"not a png",
        content_type="image/png",
        headers={"X-CSRF-Token": token},
    )

    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_thumbnail"
