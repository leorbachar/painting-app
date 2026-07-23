"""Extract hidden paint regions from normalized line-art images."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

MAX_REGION_ID = 65_535


class RegionProcessingError(ValueError):
    """Raised when region assets cannot be generated safely."""


@dataclass(frozen=True, slots=True)
class RegionProcessingConfig:
    """Thresholds controlling line extraction and hidden barrier repair."""

    line_threshold: int = 180
    gap_close_radius: int = 2
    min_region_pixels: int = 16
    exclude_edge_regions: bool = True

    def __post_init__(self) -> None:
        if not 0 <= self.line_threshold <= 255:
            raise ValueError("line_threshold must be between 0 and 255")
        if not 0 <= self.gap_close_radius <= 25:
            raise ValueError("gap_close_radius must be between 0 and 25")
        if self.min_region_pixels <= 0:
            raise ValueError("min_region_pixels must be positive")


@dataclass(frozen=True, slots=True)
class RegionInfo:
    """Geometry and review signals for one paintable region."""

    region_id: int
    pixel_count: int
    x: int
    y: int
    width: int
    height: int
    touches_edge: bool


@dataclass(frozen=True, slots=True)
class RegionProcessingResult:
    """Generated region data and its review metadata."""

    visible_lines: np.ndarray
    hidden_barriers: np.ndarray
    region_map: np.ndarray
    regions: tuple[RegionInfo, ...]


def extract_regions(
    image: Image.Image,
    *,
    config: RegionProcessingConfig | None = None,
) -> RegionProcessingResult:
    """Extract visible lines, repaired barriers, and deterministic region IDs."""

    active_config = config or RegionProcessingConfig()
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    grayscale = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    visible_lines = grayscale <= active_config.line_threshold
    hidden_barriers = _close_line_gaps(
        visible_lines,
        active_config.gap_close_radius,
    )

    paintable = (~hidden_barriers).astype(np.uint8)
    label_count, labels, stats, _ = cv2.connectedComponentsWithStats(
        paintable,
        connectivity=4,
        ltype=cv2.CV_32S,
    )

    candidates: list[tuple[int, int, int, RegionInfo]] = []
    image_height, image_width = labels.shape
    for source_label in range(1, label_count):
        x, y, width, height, pixel_count = (
            int(value) for value in stats[source_label]
        )
        touches_edge = (
            x == 0
            or y == 0
            or x + width == image_width
            or y + height == image_height
        )
        if pixel_count < active_config.min_region_pixels:
            continue
        if active_config.exclude_edge_regions and touches_edge:
            continue
        candidates.append(
            (
                y,
                x,
                source_label,
                RegionInfo(
                    region_id=0,
                    pixel_count=pixel_count,
                    x=x,
                    y=y,
                    width=width,
                    height=height,
                    touches_edge=touches_edge,
                ),
            )
        )

    candidates.sort()
    if len(candidates) > MAX_REGION_ID:
        raise RegionProcessingError(
            f"Image contains more than {MAX_REGION_ID} paintable regions"
        )

    region_map = np.zeros(labels.shape, dtype=np.uint16)
    regions: list[RegionInfo] = []
    for region_id, (_, _, source_label, candidate) in enumerate(
        candidates,
        start=1,
    ):
        region_map[labels == source_label] = region_id
        regions.append(
            RegionInfo(
                region_id=region_id,
                pixel_count=candidate.pixel_count,
                x=candidate.x,
                y=candidate.y,
                width=candidate.width,
                height=candidate.height,
                touches_edge=candidate.touches_edge,
            )
        )

    return RegionProcessingResult(
        visible_lines=visible_lines,
        hidden_barriers=hidden_barriers,
        region_map=region_map,
        regions=tuple(regions),
    )


def write_region_assets(
    normalized_path: str | Path,
    output_directory: str | Path,
    *,
    config: RegionProcessingConfig | None = None,
) -> RegionProcessingResult:
    """Analyze a normalized PNG and write lossless assets and diagnostics."""

    source = Path(normalized_path)
    destination = Path(output_directory)
    active_config = config or RegionProcessingConfig()

    try:
        with Image.open(source) as opened:
            if opened.format != "PNG":
                raise RegionProcessingError("Region analysis requires a normalized PNG")
            image = opened.convert("RGBA")
    except RegionProcessingError:
        raise
    except (OSError, ValueError) as exc:
        raise RegionProcessingError("Cannot decode normalized PNG") from exc

    result = extract_regions(image, config=active_config)
    destination.mkdir(parents=True, exist_ok=True)

    line_art = np.where(result.visible_lines, 0, 255).astype(np.uint8)
    barrier_mask = np.where(result.hidden_barriers, 0, 255).astype(np.uint8)
    Image.fromarray(line_art).save(destination / "visible-lines.png")
    Image.fromarray(_transparent_line_art(result.visible_lines)).save(
        destination / "line-art.png"
    )
    Image.fromarray(barrier_mask).save(destination / "barrier-mask.png")
    Image.fromarray(result.region_map).save(destination / "region-map.png")
    Image.fromarray(_browser_region_map(result.region_map)).save(
        destination / "region-map-rgb.png"
    )
    _diagnostic_overlay(image, result).save(destination / "regions-overlay.png")

    region_map_bytes = result.region_map.astype("<u2", copy=False).tobytes()
    manifest = {
        "schema_version": 1,
        "source": source.name,
        "width": image.width,
        "height": image.height,
        "config": asdict(active_config),
        "region_count": len(result.regions),
        "regions": [asdict(region) for region in result.regions],
        "region_map_pixel_sha256": hashlib.sha256(region_map_bytes).hexdigest(),
    }
    (destination / "regions.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return result


def _close_line_gaps(lines: np.ndarray, radius: int) -> np.ndarray:
    if radius == 0:
        return lines.copy()

    diameter = radius * 2 + 1
    kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT,
        (diameter, diameter),
    )
    closed = cv2.morphologyEx(
        lines.astype(np.uint8),
        cv2.MORPH_CLOSE,
        kernel,
        borderType=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    return closed.astype(bool)


def _diagnostic_overlay(
    source: Image.Image,
    result: RegionProcessingResult,
) -> Image.Image:
    pixels = np.asarray(source.convert("RGBA"), dtype=np.uint8).copy()
    for region in result.regions:
        mask = result.region_map == region.region_id
        color = _region_color(region.region_id)
        pixels[mask, :3] = (
            pixels[mask, :3].astype(np.uint16) * 2 + np.asarray(color)
        ) // 3
    inferred_only = result.hidden_barriers & ~result.visible_lines
    pixels[inferred_only] = np.array([255, 32, 32, 255], dtype=np.uint8)
    return Image.fromarray(pixels)


def _region_color(region_id: int) -> tuple[int, int, int]:
    return (
        48 + (region_id * 67) % 176,
        48 + (region_id * 113) % 176,
        48 + (region_id * 157) % 176,
    )


def _transparent_line_art(visible_lines: np.ndarray) -> np.ndarray:
    line_art = np.zeros((*visible_lines.shape, 4), dtype=np.uint8)
    line_art[visible_lines, 3] = 255
    return line_art


def _browser_region_map(region_map: np.ndarray) -> np.ndarray:
    browser_map = np.zeros((*region_map.shape, 3), dtype=np.uint8)
    browser_map[..., 0] = (region_map & 0xFF).astype(np.uint8)
    browser_map[..., 1] = ((region_map >> 8) & 0xFF).astype(np.uint8)
    return browser_map
