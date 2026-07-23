"""Import source images as durable, versioned sketch assets."""

from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from flask import current_app
from sqlalchemy import func, select

from painting_app.extensions import db
from painting_app.image_normalization import (
    ImageNormalizationError,
    NormalizationLimits,
    normalize_to_png,
)
from painting_app.models import Region, Sketch, SketchStatus, SketchVersion
from painting_app.region_processing import (
    RegionProcessingConfig,
    RegionProcessingError,
    write_region_assets,
)

SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class SketchImportError(ValueError):
    """Raised when a sketch cannot be imported safely."""


@dataclass(frozen=True, slots=True)
class SketchImportResult:
    """Identifiers and asset details produced by a successful import."""

    sketch_id: str
    sketch_version_id: str
    slug: str
    version_number: int
    region_count: int
    asset_directory: Path


def import_sketch(
    source_path: str | Path,
    *,
    slug: str,
    title_en: str,
    title_he: str | None = None,
    processing_config: RegionProcessingConfig | None = None,
) -> SketchImportResult:
    """Normalize, analyze, publish, and persist one sketch version."""

    source = Path(source_path)
    clean_slug = slug.strip()
    clean_title_en = title_en.strip()
    clean_title_he = title_he.strip() if title_he else None
    _validate_metadata(clean_slug, clean_title_en, clean_title_he)

    asset_root = Path(current_app.config["ASSET_ROOT"])
    temporary_root = Path(current_app.config["TEMPORARY_ROOT"])
    _ensure_directory(asset_root, "asset root")
    _ensure_directory(temporary_root, "temporary root")

    active_config = processing_config or RegionProcessingConfig()
    max_upload_bytes = int(current_app.config["MAX_CONTENT_LENGTH"])
    normalization_limits = NormalizationLimits(
        max_file_bytes=max_upload_bytes,
    )
    sketch = db.session.scalar(select(Sketch).where(Sketch.slug == clean_slug))
    if sketch is None:
        sketch = Sketch(
            slug=clean_slug,
            title_en=clean_title_en,
            title_he=clean_title_he,
            status=SketchStatus.DRAFT,
        )
        db.session.add(sketch)
    else:
        sketch.title_en = clean_title_en
        sketch.title_he = clean_title_he

    version_number = _next_version_number(sketch)
    relative_directory = Path(clean_slug) / f"v{version_number:04d}"
    final_directory = asset_root / relative_directory
    if final_directory.exists():
        db.session.rollback()
        raise SketchImportError(
            f"Asset directory already exists: {final_directory}"
        )

    published_directory: Path | None = None
    created_slug_directory = False
    try:
        with tempfile.TemporaryDirectory(
            dir=temporary_root,
            prefix=f"{clean_slug}-",
        ) as working_name:
            working_directory = Path(working_name)
            normalized_path = working_directory / "normalized.png"
            analysis_directory = working_directory / "analysis"

            normalization = normalize_to_png(
                source,
                normalized_path,
                limits=normalization_limits,
            )
            source_sha256 = _sha256_file(source)
            analysis = write_region_assets(
                normalized_path,
                analysis_directory,
                config=active_config,
            )

            version = SketchVersion(
                sketch=sketch,
                version_number=version_number,
                width=normalization.width,
                height=normalization.height,
                source_sha256=source_sha256,
                normalized_path=(
                    relative_directory / "normalized.png"
                ).as_posix(),
                line_art_path=(
                    relative_directory / "line-art.png"
                ).as_posix(),
                region_map_path=(
                    relative_directory / "region-map.png"
                ).as_posix(),
                processing_manifest_path=(
                    relative_directory / "regions.json"
                ).as_posix(),
                processing_config={
                    "normalization": {
                        "source_format": normalization.source_format,
                        "output_mode": normalization.mode,
                        "sha256": normalization.sha256,
                    },
                    "regions": asdict(active_config),
                },
            )
            version.regions.extend(
                Region(
                    region_id=region.region_id,
                    pixel_count=region.pixel_count,
                    x=region.x,
                    y=region.y,
                    width=region.width,
                    height=region.height,
                )
                for region in analysis.regions
            )
            db.session.add(version)
            db.session.flush()

            if not final_directory.parent.exists():
                final_directory.parent.mkdir(parents=True)
                created_slug_directory = True
            staging_directory = Path(
                tempfile.mkdtemp(
                    dir=final_directory.parent,
                    prefix=f".v{version_number:04d}-",
                )
            )
            try:
                shutil.copy2(normalized_path, staging_directory / "normalized.png")
                for artifact in analysis_directory.iterdir():
                    shutil.copy2(artifact, staging_directory / artifact.name)
                staging_directory.rename(final_directory)
                published_directory = final_directory
            except BaseException:
                shutil.rmtree(staging_directory, ignore_errors=True)
                raise

            db.session.commit()
            return SketchImportResult(
                sketch_id=sketch.id,
                sketch_version_id=version.id,
                slug=clean_slug,
                version_number=version_number,
                region_count=len(version.regions),
                asset_directory=final_directory,
            )
    except (
        ImageNormalizationError,
        RegionProcessingError,
        SketchImportError,
        OSError,
    ):
        db.session.rollback()
        if published_directory is not None:
            shutil.rmtree(published_directory, ignore_errors=True)
        if created_slug_directory:
            _remove_empty_directory(final_directory.parent)
        raise
    except BaseException:
        db.session.rollback()
        if published_directory is not None:
            shutil.rmtree(published_directory, ignore_errors=True)
        if created_slug_directory:
            _remove_empty_directory(final_directory.parent)
        raise


def _validate_metadata(
    slug: str,
    title_en: str,
    title_he: str | None,
) -> None:
    if not SLUG_PATTERN.fullmatch(slug) or len(slug) > 120:
        raise SketchImportError(
            "Slug must contain only lowercase letters, numbers, and single hyphens"
        )
    if not title_en:
        raise SketchImportError("English title cannot be empty")
    if len(title_en) > 200:
        raise SketchImportError("English title cannot exceed 200 characters")
    if title_he is not None and len(title_he) > 200:
        raise SketchImportError("Hebrew title cannot exceed 200 characters")


def _ensure_directory(path: Path, label: str) -> None:
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise SketchImportError(f"Cannot create {label}: {path}") from exc
    if not path.is_dir():
        raise SketchImportError(f"Configured {label} is not a directory: {path}")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise SketchImportError(f"Cannot read source image: {path}") from exc
    return digest.hexdigest()


def _next_version_number(sketch: Sketch) -> int:
    if sketch.id is None:
        return 1
    latest = db.session.scalar(
        select(func.max(SketchVersion.version_number)).where(
            SketchVersion.sketch_id == sketch.id
        )
    )
    return int(latest or 0) + 1


def _remove_empty_directory(path: Path) -> None:
    try:
        path.rmdir()
    except OSError:
        pass
