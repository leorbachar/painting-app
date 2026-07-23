"""Application management commands."""

from __future__ import annotations

from pathlib import Path

import click
from flask import Flask
from flask.cli import with_appcontext

from painting_app.image_normalization import ImageNormalizationError
from painting_app.publication import PublicationError, publish_sketch
from painting_app.region_processing import (
    RegionProcessingConfig,
    RegionProcessingError,
)
from painting_app.sketch_import import SketchImportError, import_sketch


def register_commands(app: Flask) -> None:
    """Register application management commands."""

    app.cli.add_command(import_sketch_command)
    app.cli.add_command(publish_sketch_command)


@click.command("import-sketch")
@click.argument(
    "source",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
)
@click.option("--slug", required=True, help="stable lowercase catalog slug")
@click.option("--title-en", required=True, help="English sketch title")
@click.option("--title-he", help="Hebrew sketch title")
@click.option("--line-threshold", type=click.IntRange(0, 255), default=180)
@click.option("--gap-close-radius", type=click.IntRange(0, 25), default=2)
@click.option("--min-region-pixels", type=click.IntRange(min=1), default=16)
@with_appcontext
def import_sketch_command(
    source: Path,
    slug: str,
    title_en: str,
    title_he: str | None,
    line_threshold: int,
    gap_close_radius: int,
    min_region_pixels: int,
) -> None:
    """Import SOURCE as a new versioned draft sketch."""

    try:
        result = import_sketch(
            source,
            slug=slug,
            title_en=title_en,
            title_he=title_he,
            processing_config=RegionProcessingConfig(
                line_threshold=line_threshold,
                gap_close_radius=gap_close_radius,
                min_region_pixels=min_region_pixels,
            ),
        )
    except (
        ImageNormalizationError,
        RegionProcessingError,
        SketchImportError,
        OSError,
    ) as exc:
        raise click.ClickException(str(exc)) from exc

    click.echo(
        f"Imported {result.slug} version {result.version_number} "
        f"with {result.region_count} regions into {result.asset_directory}"
    )


@click.command("publish-sketch")
@click.argument("slug")
@click.option(
    "--version",
    "version_number",
    type=click.IntRange(min=1),
    help="version to approve; defaults to the latest",
)
@with_appcontext
def publish_sketch_command(
    slug: str,
    version_number: int | None,
) -> None:
    """Audit and publish one imported sketch version."""

    try:
        audit = publish_sketch(slug, version_number=version_number)
    except PublicationError as exc:
        raise click.ClickException(str(exc)) from exc

    click.echo(
        f"Published {audit.slug} version {audit.version_number} "
        f"({audit.region_count} regions, {audit.width}x{audit.height})"
    )
