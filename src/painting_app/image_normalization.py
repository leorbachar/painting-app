"""Safely normalize supported source images into deterministic PNG files."""

from __future__ import annotations

import hashlib
import io
import os
import tempfile
import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()

SUPPORTED_FORMATS = frozenset({"HEIF", "JPEG", "PNG", "WEBP"})
DEFAULT_MAX_FILE_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_PIXELS = 40_000_000
PNG_SAVE_OPTIONS = {
    "compress_level": 9,
    "optimize": False,
}


class ImageNormalizationError(ValueError):
    """Raised when an input image cannot be normalized safely."""


@dataclass(frozen=True, slots=True)
class NormalizationLimits:
    """Resource limits applied before fully decoding an image."""

    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES
    max_pixels: int = DEFAULT_MAX_PIXELS

    def __post_init__(self) -> None:
        if self.max_file_bytes <= 0:
            raise ValueError("max_file_bytes must be positive")
        if self.max_pixels <= 0:
            raise ValueError("max_pixels must be positive")


@dataclass(frozen=True, slots=True)
class NormalizationResult:
    """Metadata describing a normalized PNG."""

    source_format: str
    width: int
    height: int
    mode: str
    output_path: Path
    sha256: str


def normalize_to_png(
    source_path: str | Path,
    output_path: str | Path,
    *,
    limits: NormalizationLimits | None = None,
) -> NormalizationResult:
    """Decode a supported image and atomically write a metadata-free PNG."""

    source = Path(source_path)
    destination = Path(output_path)
    active_limits = limits or NormalizationLimits()

    _validate_source_file(source, active_limits)
    normalized, source_format = _decode_and_normalize(source, active_limits)
    png_bytes = _encode_png(normalized)
    _write_atomically(destination, png_bytes)

    return NormalizationResult(
        source_format=source_format,
        width=normalized.width,
        height=normalized.height,
        mode=normalized.mode,
        output_path=destination,
        sha256=hashlib.sha256(png_bytes).hexdigest(),
    )


def _validate_source_file(source: Path, limits: NormalizationLimits) -> None:
    if not source.is_file():
        raise ImageNormalizationError(f"Input file does not exist: {source}")

    try:
        size = source.stat().st_size
    except OSError as exc:
        raise ImageNormalizationError(f"Cannot inspect input file: {source}") from exc

    if size == 0:
        raise ImageNormalizationError("Input image is empty")
    if size > limits.max_file_bytes:
        raise ImageNormalizationError(
            f"Input image exceeds the {limits.max_file_bytes}-byte limit"
        )


def _decode_and_normalize(
    source: Path,
    limits: NormalizationLimits,
) -> tuple[Image.Image, str]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(source) as opened:
                source_format = (opened.format or "").upper()
                if source_format not in SUPPORTED_FORMATS:
                    supported = ", ".join(sorted(SUPPORTED_FORMATS))
                    raise ImageNormalizationError(
                        f"Unsupported image format {source_format or 'unknown'}; "
                        f"expected one of: {supported}"
                    )

                width, height = opened.size
                if width <= 0 or height <= 0:
                    raise ImageNormalizationError("Input image has invalid dimensions")
                if width * height > limits.max_pixels:
                    raise ImageNormalizationError(
                        f"Input image exceeds the {limits.max_pixels}-pixel limit"
                    )

                opened.load()
                oriented = ImageOps.exif_transpose(opened)
                normalized = _convert_to_srgb(oriented)
                normalized.load()
                return normalized.copy(), source_format
    except ImageNormalizationError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ImageNormalizationError("Input image exceeds safe decode limits") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ImageNormalizationError(
            "Input is not a valid supported image"
        ) from exc


def _convert_to_srgb(image: Image.Image) -> Image.Image:
    has_alpha = "A" in image.getbands() or "transparency" in image.info
    output_mode = "RGBA" if has_alpha else "RGB"
    icc_profile = image.info.get("icc_profile")

    if not icc_profile:
        return image.convert(output_mode)

    try:
        source_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc_profile))
        target_profile = ImageCms.createProfile("sRGB")
        if has_alpha:
            alpha = image.convert("RGBA").getchannel("A")
            rgb = image.convert("RGB")
            converted = ImageCms.profileToProfile(
                rgb,
                source_profile,
                target_profile,
                outputMode="RGB",
            )
            converted.putalpha(alpha)
            return converted

        return ImageCms.profileToProfile(
            image,
            source_profile,
            target_profile,
            outputMode="RGB",
        )
    except (ImageCms.PyCMSError, OSError, TypeError, ValueError) as exc:
        raise ImageNormalizationError(
            "Input image has an invalid color profile"
        ) from exc


def _encode_png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", **PNG_SAVE_OPTIONS)
    return buffer.getvalue()


def _write_atomically(destination: Path, content: bytes) -> None:
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        file_descriptor, temporary_name = tempfile.mkstemp(
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
        )
        try:
            with os.fdopen(file_descriptor, "wb") as temporary_file:
                temporary_file.write(content)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_name, destination)
        except BaseException:
            Path(temporary_name).unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise ImageNormalizationError(
            f"Cannot write normalized image: {destination}"
        ) from exc
