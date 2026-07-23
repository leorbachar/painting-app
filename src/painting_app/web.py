"""Painter-facing HTML routes."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from sqlalchemy.orm import selectinload

from painting_app.extensions import db
from painting_app.i18n import SUPPORTED_LOCALES
from painting_app.models import Project, Sketch, SketchStatus, SketchVersion
from painting_app.publication import PublicationError, public_asset_path
from painting_app.security import csrf_token, owner_session_id

web = Blueprint("web", __name__)


@web.get("/")
def gallery() -> str:
    """Display the published sketch gallery."""

    sketches = db.session.scalars(
        db.select(Sketch)
        .options(selectinload(Sketch.published_version))
        .where(
            Sketch.status == SketchStatus.PUBLISHED,
            Sketch.published_version_id.is_not(None),
        )
        .order_by(Sketch.created_at.desc())
    ).all()
    return render_template("gallery.html", sketches=sketches)


@web.get("/my-paintings")
def my_paintings() -> str:
    """List resumable projects owned by the current browser session."""

    owner_id = owner_session_id(create=False)
    owned_projects = []
    if owner_id is not None:
        owned_projects = db.session.scalars(
            db.select(Project)
            .options(
                selectinload(Project.sketch_version).selectinload(
                    SketchVersion.sketch
                )
            )
            .where(Project.owner_session_id == owner_id)
            .order_by(Project.updated_at.desc())
        ).all()
    return render_template(
        "my_paintings.html",
        projects=owned_projects,
        csrf_token=csrf_token(),
    )


@web.get("/projects/<project_id>/thumbnail.png")
def project_thumbnail(project_id: str):
    """Serve a private project thumbnail only to its owning session."""

    owner_id = owner_session_id(create=False)
    if owner_id is None:
        abort(404)
    project = db.session.scalar(
        db.select(Project).where(
            Project.id == project_id,
            Project.owner_session_id == owner_id,
        )
    )
    if project is None or not project.thumbnail_path:
        abort(404)
    asset_root = Path(current_app.config["ASSET_ROOT"]).resolve()
    thumbnail = (asset_root / project.thumbnail_path).resolve()
    if not thumbnail.is_relative_to(asset_root) or not thumbnail.is_file():
        abort(404)
    return send_file(
        thumbnail,
        mimetype="image/png",
        conditional=True,
        max_age=0,
    )


@web.get("/projects/<project_id>/assets/<asset_name>.png")
def project_paint_asset(project_id: str, asset_name: str):
    """Serve immutable painting assets for an owned project's exact version."""

    if asset_name not in {"background", "line-art", "region-map"}:
        abort(404)
    project = _owned_project_for_web(project_id)
    if project is None:
        abort(404)
    version = project.sketch_version
    relative_path = {
        "background": version.normalized_path,
        "line-art": version.line_art_path,
        "region-map": str(
            Path(version.region_map_path).parent / "region-map-rgb.png"
        ),
    }[asset_name]
    asset_root = Path(current_app.config["ASSET_ROOT"]).resolve()
    asset = (asset_root / relative_path).resolve()
    if not asset.is_relative_to(asset_root) or not asset.is_file():
        abort(404)
    return send_file(
        asset,
        mimetype="image/png",
        conditional=True,
        max_age=3600,
    )


@web.get("/sketches/<slug>/preview.png")
def sketch_preview(slug: str):
    """Serve only the normalized preview of an explicitly published version."""

    return _send_published_asset(slug, "normalized.png")


@web.get("/sketches/<slug>/line-art.png")
def sketch_line_art(slug: str):
    """Serve the transparent line-art overlay for a published sketch."""

    return _send_published_asset(slug, "line-art.png")


@web.get("/sketches/<slug>/region-map.png")
def sketch_region_map(slug: str):
    """Serve the browser-safe RGB region-ID map for smart fill."""

    return _send_published_asset(slug, "region-map-rgb.png")


@web.get("/paint/<slug>")
def paint(slug: str) -> str:
    """Display the layered smart-fill workspace for an approved sketch."""

    project_id = request.args.get("project", "")
    if project_id:
        project = _owned_project_for_web(project_id)
        if project is None or project.sketch_version.sketch.slug != slug:
            abort(404)
        sketch = project.sketch_version.sketch
        version = project.sketch_version
        background_url = url_for(
            "web.project_paint_asset",
            project_id=project.id,
            asset_name="background",
        )
        line_art_url = url_for(
            "web.project_paint_asset",
            project_id=project.id,
            asset_name="line-art",
        )
        region_map_url = url_for(
            "web.project_paint_asset",
            project_id=project.id,
            asset_name="region-map",
        )
    else:
        sketch = _published_sketch(slug)
        if sketch is None or sketch.published_version is None:
            abort(404)
        version = sketch.published_version
        background_url = url_for("web.sketch_preview", slug=sketch.slug)
        line_art_url = url_for("web.sketch_line_art", slug=sketch.slug)
        region_map_url = url_for("web.sketch_region_map", slug=sketch.slug)
    return render_template(
        "paint.html",
        sketch=sketch,
        version=version,
        csrf_token=csrf_token(),
        project_id=project_id,
        background_url=background_url,
        line_art_url=line_art_url,
        region_map_url=region_map_url,
    )


def _send_published_asset(slug: str, filename: str):
    sketch = _published_sketch(slug)
    if sketch is None or sketch.published_version is None:
        abort(404)
    try:
        path = public_asset_path(sketch.published_version, filename)
    except PublicationError:
        abort(404)
    return send_file(
        path,
        mimetype="image/png",
        conditional=True,
        max_age=3600,
    )


def _published_sketch(slug: str) -> Sketch | None:
    return db.session.scalar(
        db.select(Sketch)
        .options(selectinload(Sketch.published_version))
        .where(
            Sketch.slug == slug,
            Sketch.status == SketchStatus.PUBLISHED,
            Sketch.published_version_id.is_not(None),
        )
    )


def _owned_project_for_web(project_id: str) -> Project | None:
    owner_id = owner_session_id(create=False)
    if owner_id is None:
        return None
    return db.session.scalar(
        db.select(Project)
        .options(
            selectinload(Project.sketch_version).selectinload(
                SketchVersion.sketch
            )
        )
        .where(
            Project.id == project_id,
            Project.owner_session_id == owner_id,
        )
    )


@web.get("/locale/<locale>")
def change_locale(locale: str):
    """Remember a supported locale and return to a safe local page."""

    if locale not in SUPPORTED_LOCALES:
        abort(404)
    session["locale"] = locale
    destination = request.args.get("next", "")
    if not _safe_local_path(destination):
        destination = url_for("web.gallery")
    return redirect(destination)


def _safe_local_path(destination: str) -> bool:
    if not destination:
        return False
    parsed = urlsplit(destination)
    return (
        not parsed.scheme
        and not parsed.netloc
        and destination.startswith("/")
        and not destination.startswith("//")
    )
