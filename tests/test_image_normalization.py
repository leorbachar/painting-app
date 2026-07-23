"""Tests for safe image normalization."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from PIL import Image

from painting_app.image_normalization import (
    ImageNormalizationError,
    NormalizationLimits,
    normalize_to_png,
)


@pytest.mark.parametrize(
    ("source_format", "suffix"),
    [
        ("HEIF", ".heic"),
        ("JPEG", ".jpg"),
        ("PNG", ".png"),
        ("WEBP", ".webp"),
    ],
)
def test_normalizes_supported_raster_formats(
    tmp_path: Path,
    source_format: str,
    suffix: str,
) -> None:
    source = tmp_path / f"source{suffix}"
    destination = tmp_path / "normalized.png"
    Image.new("RGB", (4, 3), (20, 40, 60)).save(source, format=source_format)

    result = normalize_to_png(source, destination)

    assert result.source_format == source_format
    assert result.width == 4
    assert result.height == 3
    assert result.mode == "RGB"
    assert result.sha256 == hashlib.sha256(destination.read_bytes()).hexdigest()
    with Image.open(destination) as normalized:
        assert normalized.format == "PNG"
        assert normalized.mode == "RGB"
        assert normalized.size == (4, 3)


def test_preserves_transparency_and_strips_metadata(tmp_path: Path) -> None:
    source = tmp_path / "source.png"
    destination = tmp_path / "normalized.png"
    image = Image.new("RGBA", (2, 2), (10, 20, 30, 40))
    image.save(source, format="PNG", author="private", comment="remove me")

    result = normalize_to_png(source, destination)

    assert result.mode == "RGBA"
    with Image.open(destination) as normalized:
        assert normalized.getpixel((0, 0)) == (10, 20, 30, 40)
        assert normalized.info == {}


def test_applies_exif_orientation(tmp_path: Path) -> None:
    source = tmp_path / "rotated.jpg"
    destination = tmp_path / "normalized.png"
    image = Image.new("RGB", (3, 2), "red")
    exif = Image.Exif()
    exif[274] = 6
    image.save(source, format="JPEG", exif=exif)

    result = normalize_to_png(source, destination)

    assert (result.width, result.height) == (2, 3)


def test_same_input_produces_identical_png_bytes(tmp_path: Path) -> None:
    source = tmp_path / "source.png"
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    Image.new("RGB", (5, 5), (1, 2, 3)).save(source)

    first_result = normalize_to_png(source, first)
    second_result = normalize_to_png(source, second)

    assert first.read_bytes() == second.read_bytes()
    assert first_result.sha256 == second_result.sha256


def test_detects_format_from_content_not_extension(tmp_path: Path) -> None:
    source = tmp_path / "misleading.txt"
    destination = tmp_path / "normalized.png"
    Image.new("RGB", (2, 2), "blue").save(source, format="PNG")

    result = normalize_to_png(source, destination)

    assert result.source_format == "PNG"


def test_rejects_invalid_content(tmp_path: Path) -> None:
    source = tmp_path / "fake.png"
    source.write_bytes(b"not an image")

    with pytest.raises(ImageNormalizationError, match="valid supported image"):
        normalize_to_png(source, tmp_path / "output.png")


def test_rejects_file_over_compressed_size_limit(tmp_path: Path) -> None:
    source = tmp_path / "source.png"
    source.write_bytes(b"x" * 11)
    limits = NormalizationLimits(max_file_bytes=10)

    with pytest.raises(ImageNormalizationError, match="10-byte limit"):
        normalize_to_png(source, tmp_path / "output.png", limits=limits)


def test_rejects_image_over_pixel_limit(tmp_path: Path) -> None:
    source = tmp_path / "source.png"
    Image.new("RGB", (4, 3), "green").save(source)
    limits = NormalizationLimits(max_pixels=11)

    with pytest.raises(ImageNormalizationError, match="11-pixel limit"):
        normalize_to_png(source, tmp_path / "output.png", limits=limits)


def test_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ImageNormalizationError, match="does not exist"):
        normalize_to_png(tmp_path / "missing.png", tmp_path / "output.png")
