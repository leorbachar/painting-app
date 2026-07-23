"""Command-line tools for the painting application."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from painting_app.image_normalization import (
    ImageNormalizationError,
    NormalizationLimits,
    normalize_to_png,
)
from painting_app.region_processing import (
    RegionProcessingConfig,
    RegionProcessingError,
    write_region_assets,
)


def build_parser() -> argparse.ArgumentParser:
    """Build the application command-line parser."""

    parser = argparse.ArgumentParser(prog="painting-app")
    subparsers = parser.add_subparsers(dest="command", required=True)

    normalize_parser = subparsers.add_parser(
        "normalize-image",
        help="convert a supported source image to a normalized PNG",
    )
    normalize_parser.add_argument("source", type=Path)
    normalize_parser.add_argument("output", type=Path)
    normalize_parser.add_argument(
        "--max-file-mib",
        type=int,
        default=50,
        help="maximum compressed input size in MiB (default: 50)",
    )
    normalize_parser.add_argument(
        "--max-pixels",
        type=int,
        default=40_000_000,
        help="maximum decoded pixel count (default: 40000000)",
    )

    analyze_parser = subparsers.add_parser(
        "analyze-regions",
        help="extract hidden barriers and paint regions from a normalized PNG",
    )
    analyze_parser.add_argument("source", type=Path)
    analyze_parser.add_argument("output_directory", type=Path)
    analyze_parser.add_argument("--line-threshold", type=int, default=180)
    analyze_parser.add_argument("--gap-close-radius", type=int, default=2)
    analyze_parser.add_argument("--min-region-pixels", type=int, default=16)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run a painting application command."""

    parser = build_parser()
    arguments = parser.parse_args(argv)

    if arguments.command == "normalize-image":
        if arguments.max_file_mib <= 0 or arguments.max_pixels <= 0:
            parser.error("resource limits must be positive")
        limits = NormalizationLimits(
            max_file_bytes=arguments.max_file_mib * 1024 * 1024,
            max_pixels=arguments.max_pixels,
        )
        try:
            result = normalize_to_png(
                arguments.source,
                arguments.output,
                limits=limits,
            )
        except ImageNormalizationError as exc:
            parser.exit(1, f"error: {exc}\n")
        print(
            f"Normalized {result.source_format} to {result.output_path} "
            f"({result.width}x{result.height}, {result.mode}, "
            f"sha256={result.sha256})"
        )
        return 0

    try:
        config = RegionProcessingConfig(
            line_threshold=arguments.line_threshold,
            gap_close_radius=arguments.gap_close_radius,
            min_region_pixels=arguments.min_region_pixels,
        )
        result = write_region_assets(
            arguments.source,
            arguments.output_directory,
            config=config,
        )
    except (RegionProcessingError, ValueError) as exc:
        parser.exit(1, f"error: {exc}\n")
    print(
        f"Found {len(result.regions)} paintable regions; "
        f"assets written to {arguments.output_directory}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
