"""Verify processed assets and publish an approved sketch version."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from flask import current_app
from PIL import Image
from sqlalchemy import select

from painting_app.extensions import db
from painting_app.models import Region, Sketch, SketchStatus, SketchVersion


class PublicationError(ValueError):
    """Raised when a sketch version is missing or fails integrity checks."""


@dataclass(frozen=True, slots=True)
class PublicationAudit:
    """Verified publication facts for one immutable sketch version."""

    slug: str
    version_number: int
    region_count: int
    width: int
    height: int


def publish_sketch(
    slug: str,
    *,
    version_number: int | None = None,
) -> PublicationAudit:
    """Audit and publish one explicit version of a draft sketch."""

    sketch = db.session.scalar(select(Sketch).where(Sketch.slug == slug))
    if sketch is None:
        raise PublicationError(f"Unknown sketch slug: {slug}")

    version = _select_version(sketch, version_number)
    audit = audit_sketch_version(version)
    sketch.published_version = version
    sketch.status = SketchStatus.PUBLISHED
    db.session.commit()
    return audit


def audit_sketch_version(version: SketchVersion) -> PublicationAudit:
    """Verify database region metadata against immutable stored assets."""

    asset_root = Path(current_app.config["ASSET_ROOT"]).resolve()
    normalized_path = _resolve_asset(asset_root, version.normalized_path)
    line_art_path = _resolve_asset(asset_root, version.line_art_path)
    region_map_path = _resolve_asset(asset_root, version.region_map_path)
    manifest_path = _resolve_asset(
        asset_root,
        version.processing_manifest_path,
    )
    for sibling in (
        "barrier-mask.png",
        "region-map-rgb.png",
        "regions-overlay.png",
        "visible-lines.png",
    ):
        _resolve_asset(asset_root, str(manifest_path.parent / sibling))

    normalization = version.processing_config.get("normalization", {})
    expected_normalized_hash = normalization.get("sha256")
    if (
        not isinstance(expected_normalized_hash, str)
        or _sha256_file(normalized_path) != expected_normalized_hash
    ):
        raise PublicationError("Normalized PNG integrity check failed")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PublicationError("Processing manifest is invalid") from exc

    _validate_manifest(version, manifest)
    database_regions = sorted(version.regions, key=lambda region: region.region_id)
    if not database_regions:
        raise PublicationError("A sketch without paintable regions cannot be published")
    _validate_regions(database_regions, manifest)
    _validate_region_map(version, region_map_path, manifest)
    _validate_browser_region_map(
        version,
        region_map_path,
        manifest_path.parent / "region-map-rgb.png",
    )

    try:
        with Image.open(line_art_path) as line_art:
            if line_art.format != "PNG" or line_art.size != (
                version.width,
                version.height,
            ):
                raise PublicationError("Visible line asset dimensions are invalid")
    except OSError as exc:
        raise PublicationError("Visible line asset cannot be decoded") from exc

    return PublicationAudit(
        slug=version.sketch.slug,
        version_number=version.version_number,
        region_count=len(database_regions),
        width=version.width,
        height=version.height,
    )


def public_asset_path(version: SketchVersion, filename: str) -> Path:
    """Resolve an allowlisted public asset for an approved version."""

    if filename not in {
        "line-art.png",
        "normalized.png",
        "region-map-rgb.png",
    }:
        raise PublicationError("Asset is not public")
    if (
        version.sketch.status is not SketchStatus.PUBLISHED
        or version.sketch.published_version_id != version.id
    ):
        raise PublicationError("Sketch version is not published")

    if filename == "normalized.png":
        relative_path = version.normalized_path
    elif filename == "line-art.png":
        relative_path = version.line_art_path
    else:
        relative_path = str(
            Path(version.region_map_path).parent / "region-map-rgb.png"
        )
    return _resolve_asset(
        Path(current_app.config["ASSET_ROOT"]).resolve(),
        relative_path,
    )


def _select_version(
    sketch: Sketch,
    version_number: int | None,
) -> SketchVersion:
    if version_number is None:
        if not sketch.versions:
            raise PublicationError(f"Sketch {sketch.slug} has no versions")
        return sketch.versions[-1]

    for version in sketch.versions:
        if version.version_number == version_number:
            return version
    raise PublicationError(
        f"Sketch {sketch.slug} has no version {version_number}"
    )


def _resolve_asset(asset_root: Path, relative_path: str) -> Path:
    candidate_input = Path(relative_path)
    candidate = (
        candidate_input
        if candidate_input.is_absolute()
        else asset_root / candidate_input
    ).resolve()
    if not candidate.is_relative_to(asset_root) or not candidate.is_file():
        raise PublicationError(f"Required asset is missing: {relative_path}")
    return candidate


def _validate_manifest(
    version: SketchVersion,
    manifest: dict[str, Any],
) -> None:
    if manifest.get("schema_version") != 1:
        raise PublicationError("Unsupported processing manifest schema")
    if (manifest.get("width"), manifest.get("height")) != (
        version.width,
        version.height,
    ):
        raise PublicationError("Manifest dimensions do not match the database")
    if manifest.get("region_count") != len(version.regions):
        raise PublicationError("Manifest region count does not match the database")


def _validate_regions(
    database_regions: list[Region],
    manifest: dict[str, Any],
) -> None:
    manifest_regions = manifest.get("regions")
    if not isinstance(manifest_regions, list):
        raise PublicationError("Manifest regions are invalid")

    expected = [
        {
            "region_id": region.region_id,
            "pixel_count": region.pixel_count,
            "x": region.x,
            "y": region.y,
            "width": region.width,
            "height": region.height,
        }
        for region in database_regions
    ]
    actual = [
        {
            key: entry.get(key)
            for key in (
                "region_id",
                "pixel_count",
                "x",
                "y",
                "width",
                "height",
            )
        }
        for entry in manifest_regions
        if isinstance(entry, dict)
    ]
    if actual != expected:
        raise PublicationError("Manifest region geometry does not match the database")


def _validate_region_map(
    version: SketchVersion,
    region_map_path: Path,
    manifest: dict[str, Any],
) -> None:
    try:
        with Image.open(region_map_path) as opened:
            pixels = np.asarray(opened)
    except OSError as exc:
        raise PublicationError("Region map cannot be decoded") from exc

    if pixels.shape != (version.height, version.width):
        raise PublicationError("Region map dimensions do not match the database")
    if pixels.dtype.kind not in {"u", "i"}:
        raise PublicationError("Region map does not contain integer IDs")
    normalized_pixels = pixels.astype("<u2", copy=False)
    pixel_hash = hashlib.sha256(normalized_pixels.tobytes()).hexdigest()
    if pixel_hash != manifest.get("region_map_pixel_sha256"):
        raise PublicationError("Region map integrity check failed")

    expected_ids = {region.region_id for region in version.regions}
    actual_ids = {int(value) for value in np.unique(pixels) if value}
    if actual_ids != expected_ids:
        raise PublicationError("Region map IDs do not match the database")


def _validate_browser_region_map(
    version: SketchVersion,
    region_map_path: Path,
    browser_map_path: Path,
) -> None:
    try:
        with Image.open(region_map_path) as opened:
            region_ids = np.asarray(opened).astype(np.uint16, copy=False)
        with Image.open(browser_map_path) as opened:
            browser_pixels = np.asarray(opened.convert("RGB"))
    except OSError as exc:
        raise PublicationError("Browser region map cannot be decoded") from exc

    if browser_pixels.shape != (version.height, version.width, 3):
        raise PublicationError("Browser region map dimensions are invalid")
    decoded = (
        browser_pixels[..., 0].astype(np.uint16)
        | (browser_pixels[..., 1].astype(np.uint16) << 8)
    )
    if not np.array_equal(decoded, region_ids):
        raise PublicationError("Browser region map IDs are invalid")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise PublicationError(f"Cannot read asset: {path.name}") from exc
    return digest.hexdigest()
