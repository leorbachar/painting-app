"""Tests for hidden barrier and region-map generation."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from painting_app.region_processing import (
    RegionProcessingConfig,
    extract_regions,
    write_region_assets,
)


def _open_box_with_gap() -> Image.Image:
    image = Image.new("RGB", (32, 32), "white")
    draw = ImageDraw.Draw(image)
    draw.line([(6, 6), (14, 6)], fill="black", width=1)
    draw.line([(17, 6), (25, 6)], fill="black", width=1)
    draw.line([(6, 6), (6, 25)], fill="black", width=1)
    draw.line([(25, 6), (25, 25)], fill="black", width=1)
    draw.line([(6, 25), (25, 25)], fill="black", width=1)
    return image


def test_open_region_leaks_without_hidden_gap_closing() -> None:
    result = extract_regions(
        _open_box_with_gap(),
        config=RegionProcessingConfig(gap_close_radius=0),
    )

    assert result.regions == ()
    assert np.count_nonzero(result.region_map) == 0


def test_small_opening_is_closed_only_in_hidden_barrier() -> None:
    image = _open_box_with_gap()

    result = extract_regions(
        image,
        config=RegionProcessingConfig(gap_close_radius=2),
    )

    assert len(result.regions) == 1
    assert result.region_map[15, 15] == 1
    assert result.region_map[0, 0] == 0
    assert not result.visible_lines[6, 15]
    assert result.hidden_barriers[6, 15]
    assert image.getpixel((15, 6)) == (255, 255, 255)


def test_closed_regions_receive_stable_scan_order_ids() -> None:
    image = Image.new("RGB", (50, 30), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((3, 3, 15, 20), outline="black")
    draw.rectangle((25, 3, 45, 20), outline="black")

    first = extract_regions(image)
    second = extract_regions(image)

    assert [region.region_id for region in first.regions] == [1, 2]
    assert first.region_map[10, 10] == 1
    assert first.region_map[10, 30] == 2
    assert np.array_equal(first.region_map, second.region_map)


def test_small_regions_can_be_excluded() -> None:
    image = Image.new("RGB", (20, 20), "white")
    ImageDraw.Draw(image).rectangle((8, 8, 10, 10), outline="black")

    result = extract_regions(
        image,
        config=RegionProcessingConfig(min_region_pixels=2),
    )

    assert result.regions == ()


def test_writes_lossless_region_assets_and_manifest(tmp_path: Path) -> None:
    source = tmp_path / "normalized.png"
    output = tmp_path / "analysis"
    _open_box_with_gap().save(source)

    result = write_region_assets(source, output)

    expected_files = {
        "barrier-mask.png",
        "line-art.png",
        "region-map.png",
        "region-map-rgb.png",
        "regions-overlay.png",
        "regions.json",
        "visible-lines.png",
    }
    assert {path.name for path in output.iterdir()} == expected_files
    with Image.open(output / "region-map.png") as region_map:
        assert np.array_equal(np.asarray(region_map), result.region_map)
    manifest = json.loads((output / "regions.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    assert manifest["region_count"] == 1
    assert len(manifest["region_map_pixel_sha256"]) == 64

    with Image.open(output / "line-art.png") as line_art:
        line_pixels = np.asarray(line_art)
        assert line_art.mode == "RGBA"
        assert line_pixels[0, 0, 3] == 0
        assert line_pixels[6, 6, 3] == 255
    with Image.open(output / "region-map-rgb.png") as browser_map:
        browser_pixels = np.asarray(browser_map)
        decoded_ids = (
            browser_pixels[..., 0].astype(np.uint16)
            | (browser_pixels[..., 1].astype(np.uint16) << 8)
        )
        assert np.array_equal(decoded_ids, result.region_map)
