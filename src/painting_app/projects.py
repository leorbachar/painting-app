"""Session-owned project persistence API."""

from __future__ import annotations

import io
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, current_app, jsonify, request
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from painting_app.extensions import db
from painting_app.models import (
    PROJECT_DOCUMENT_SCHEMA_VERSION,
    Project,
    ProjectRevision,
    Sketch,
    SketchStatus,
)
from painting_app.project_documents import (
    ProjectDocumentError,
    validate_project_document,
)
from painting_app.security import owner_session_id, valid_csrf_request

projects = Blueprint("projects", __name__, url_prefix="/api/projects")
MAX_THUMBNAIL_BYTES = 2 * 1024 * 1024
MAX_THUMBNAIL_PIXELS = 1024 * 1024


@projects.get("")
def list_projects() -> tuple[Response, int]:
    """List the current browser session's projects, newest first."""

    owner_id = owner_session_id(create=False)
    if owner_id is None:
        return jsonify({"projects": []}), 200
    owned_projects = db.session.scalars(
        select(Project)
        .options(
            selectinload(Project.revisions),
            selectinload(Project.sketch_version),
        )
        .where(Project.owner_session_id == owner_id)
        .order_by(Project.updated_at.desc())
    ).all()
    return jsonify(
        {
            "projects": [
                _serialize_project(project, project.revisions[-1])
                for project in owned_projects
                if project.revisions
            ]
        }
    ), 200


@projects.post("")
def create_project() -> tuple[Response, int]:
    """Create a project and its first immutable revision."""

    if not valid_csrf_request():
        return _error("csrf_failed", "Request verification failed.", 403)
    payload = _json_payload()
    if payload is None:
        return _error("invalid_json", "A JSON request body is required.", 400)
    if set(payload) != {"sketch_slug", "document"}:
        return _error("invalid_request", "Request fields are invalid.", 400)

    sketch = db.session.scalar(
        select(Sketch)
        .options(selectinload(Sketch.published_version))
        .where(
            Sketch.slug == payload["sketch_slug"],
            Sketch.status == SketchStatus.PUBLISHED,
            Sketch.published_version_id.is_not(None),
        )
    )
    if sketch is None or sketch.published_version is None:
        return _error("sketch_not_found", "Published sketch was not found.", 404)

    try:
        document = validate_project_document(
            payload["document"],
            sketch.published_version,
        )
    except ProjectDocumentError as exc:
        return _error("invalid_document", str(exc), 400)

    project = Project(
        owner_session_id=owner_session_id(create=True),
        sketch_version=sketch.published_version,
        document_schema_version=PROJECT_DOCUMENT_SCHEMA_VERSION,
        current_revision_number=1,
    )
    revision = ProjectRevision(
        project=project,
        revision_number=1,
        document_schema_version=PROJECT_DOCUMENT_SCHEMA_VERSION,
        document=document,
    )
    db.session.add(revision)
    db.session.commit()
    return jsonify(_serialize_project(project, revision)), 201


@projects.get("/<project_id>")
def get_project(project_id: str) -> tuple[Response, int]:
    """Return the latest revision only to its owning browser session."""

    project = _owned_project(project_id)
    if project is None or not project.revisions:
        return _error("project_not_found", "Project was not found.", 404)
    return jsonify(_serialize_project(project, project.revisions[-1])), 200


@projects.put("/<project_id>")
def save_project(project_id: str) -> tuple[Response, int]:
    """Append a revision when the caller holds the current revision number."""

    if not valid_csrf_request():
        return _error("csrf_failed", "Request verification failed.", 403)
    project = _owned_project(project_id)
    if project is None:
        return _error("project_not_found", "Project was not found.", 404)
    payload = _json_payload()
    if payload is None or set(payload) != {"expected_revision", "document"}:
        return _error("invalid_request", "Request fields are invalid.", 400)
    expected_revision = payload["expected_revision"]
    if isinstance(expected_revision, bool) or not isinstance(expected_revision, int):
        return _error(
            "invalid_request",
            "expected_revision must be an integer.",
            400,
        )
    if expected_revision != project.current_revision_number:
        return _conflict(project.current_revision_number)

    try:
        document = validate_project_document(
            payload["document"],
            project.sketch_version,
        )
    except ProjectDocumentError as exc:
        return _error("invalid_document", str(exc), 400)

    next_revision = project.current_revision_number + 1
    revision = ProjectRevision(
        project=project,
        revision_number=next_revision,
        document_schema_version=PROJECT_DOCUMENT_SCHEMA_VERSION,
        document=document,
    )
    project.current_revision_number = next_revision
    db.session.add(revision)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        current = db.session.get(Project, project_id)
        return _conflict(current.current_revision_number if current else 0)
    return jsonify(_serialize_project(project, revision)), 200


@projects.put("/<project_id>/thumbnail")
def save_thumbnail(project_id: str) -> tuple[Response, int]:
    """Store a small metadata-free PNG preview for an owned project."""

    if not valid_csrf_request():
        return _error("csrf_failed", "Request verification failed.", 403)
    project = _owned_project(project_id)
    if project is None:
        return _error("project_not_found", "Project was not found.", 404)
    if request.mimetype != "image/png":
        return _error("invalid_thumbnail", "Thumbnail must be a PNG.", 400)
    if (
        request.content_length is not None
        and request.content_length > MAX_THUMBNAIL_BYTES
    ):
        return _error("invalid_thumbnail", "Thumbnail is too large.", 400)
    content = request.get_data(cache=False)
    if not content or len(content) > MAX_THUMBNAIL_BYTES:
        return _error("invalid_thumbnail", "Thumbnail is too large.", 400)

    try:
        with Image.open(io.BytesIO(content)) as opened:
            if (
                opened.format != "PNG"
                or opened.width * opened.height > MAX_THUMBNAIL_PIXELS
                or opened.width <= 0
                or opened.height <= 0
            ):
                raise ValueError
            opened.load()
            thumbnail = opened.convert(
                "RGBA" if "A" in opened.getbands() else "RGB"
            )
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        return _error("invalid_thumbnail", "Thumbnail PNG is invalid.", 400)

    buffer = io.BytesIO()
    thumbnail.save(buffer, format="PNG", compress_level=9, optimize=False)
    relative_path = (
        Path("project-thumbnails")
        / project.id[:2]
        / f"{project.id}.png"
    )
    try:
        _write_atomically(
            Path(current_app.config["ASSET_ROOT"]) / relative_path,
            buffer.getvalue(),
        )
    except OSError:
        return _error("thumbnail_failed", "Thumbnail could not be stored.", 500)
    project.thumbnail_path = relative_path.as_posix()
    db.session.commit()
    return jsonify({"thumbnail": "saved"}), 200


@projects.delete("/<project_id>")
def delete_project(project_id: str) -> tuple[Response, int] | Response:
    """Delete an owned project and its private thumbnail."""

    if not valid_csrf_request():
        return _error("csrf_failed", "Request verification failed.", 403)
    project = _owned_project(project_id)
    if project is None:
        return _error("project_not_found", "Project was not found.", 404)
    thumbnail_path = project.thumbnail_path
    db.session.delete(project)
    db.session.commit()
    if thumbnail_path:
        _remove_private_asset(thumbnail_path)
    return Response(status=204)


def _owned_project(project_id: str) -> Project | None:
    owner_id = owner_session_id(create=False)
    if owner_id is None:
        return None
    return db.session.scalar(
        select(Project)
        .options(
            selectinload(Project.revisions),
            selectinload(Project.sketch_version),
        )
        .where(
            Project.id == project_id,
            Project.owner_session_id == owner_id,
        )
    )


def _serialize_project(
    project: Project,
    revision: ProjectRevision,
) -> dict[str, Any]:
    return {
        "id": project.id,
        "revision": revision.revision_number,
        "document_schema_version": project.document_schema_version,
        "sketch_version_id": project.sketch_version_id,
        "document": revision.document,
        "created_at": _isoformat(project.created_at),
        "updated_at": _isoformat(project.updated_at),
    }


def _isoformat(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _json_payload() -> dict[str, Any] | None:
    if not request.is_json:
        return None
    value = request.get_json(silent=True)
    return value if isinstance(value, dict) else None


def _error(code: str, message: str, status: int) -> tuple[Response, int]:
    return jsonify({"error": {"code": code, "message": message}}), status


def _conflict(current_revision: int) -> tuple[Response, int]:
    return jsonify(
        {
            "error": {
                "code": "revision_conflict",
                "message": "A newer project revision already exists.",
                "current_revision": current_revision,
            }
        }
    ), 409


def _write_atomically(destination: Path, content: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=destination.parent,
        prefix=f".{destination.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(descriptor, "wb") as temporary_file:
            temporary_file.write(content)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_name, destination)
    except BaseException:
        Path(temporary_name).unlink(missing_ok=True)
        raise


def _remove_private_asset(relative_path: str) -> None:
    asset_root = Path(current_app.config["ASSET_ROOT"]).resolve()
    candidate = (asset_root / relative_path).resolve()
    if candidate.is_relative_to(asset_root):
        try:
            candidate.unlink(missing_ok=True)
        except OSError:
            pass
