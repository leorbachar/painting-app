"""Validation for versioned editable painting documents."""

from __future__ import annotations

import math
import re
from typing import Any

from painting_app.models import PROJECT_DOCUMENT_SCHEMA_VERSION, SketchVersion

COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_COMMANDS = 5_000
MAX_POINTS = 100_000


class ProjectDocumentError(ValueError):
    """Raised when an editable painting document is malformed."""


def validate_project_document(
    value: Any,
    sketch_version: SketchVersion,
) -> dict[str, Any]:
    """Validate and normalize a painting document for one sketch version."""

    document = _require_dict(value, "document")
    _require_exact_keys(
        document,
        {"schema_version", "sketch_version_id", "commands", "viewport"},
        "document",
    )
    if document["schema_version"] != PROJECT_DOCUMENT_SCHEMA_VERSION:
        raise ProjectDocumentError("Unsupported project document schema")
    if document["sketch_version_id"] != sketch_version.id:
        raise ProjectDocumentError("Project document uses the wrong sketch version")

    commands = document["commands"]
    if not isinstance(commands, list):
        raise ProjectDocumentError("commands must be a list")
    if len(commands) > MAX_COMMANDS:
        raise ProjectDocumentError(f"commands cannot exceed {MAX_COMMANDS} entries")

    valid_region_ids = {
        region.region_id for region in sketch_version.regions if region.enabled
    }
    normalized_commands: list[dict[str, Any]] = []
    point_count = 0
    for index, command in enumerate(commands):
        normalized, added_points = _validate_command(
            command,
            index=index,
            valid_region_ids=valid_region_ids,
            width=sketch_version.width,
            height=sketch_version.height,
        )
        normalized_commands.append(normalized)
        point_count += added_points
        if point_count > MAX_POINTS:
            raise ProjectDocumentError(
                f"stroke points cannot exceed {MAX_POINTS} entries"
            )

    viewport = _validate_viewport(document["viewport"])
    return {
        "schema_version": PROJECT_DOCUMENT_SCHEMA_VERSION,
        "sketch_version_id": sketch_version.id,
        "commands": normalized_commands,
        "viewport": viewport,
    }


def _validate_command(
    value: Any,
    *,
    index: int,
    valid_region_ids: set[int],
    width: int,
    height: int,
) -> tuple[dict[str, Any], int]:
    command = _require_dict(value, f"commands[{index}]")
    command_type = command.get("type")
    if command_type == "clear":
        _require_exact_keys(command, {"type"}, f"commands[{index}]")
        return {"type": "clear"}, 0

    if command_type == "fill":
        _require_exact_keys(
            command,
            {"type", "regionId", "color"},
            f"commands[{index}]",
        )
        region_id = _require_integer(command["regionId"], "regionId")
        if region_id not in valid_region_ids:
            raise ProjectDocumentError(
                f"commands[{index}] references an invalid region"
            )
        return {
            "type": "fill",
            "regionId": region_id,
            "color": _require_color(command["color"]),
        }, 0

    if command_type not in {"stroke", "erase"}:
        raise ProjectDocumentError(f"commands[{index}] has an unsupported type")

    expected_keys = {"type", "width", "points"}
    if command_type == "stroke":
        expected_keys.add("color")
    if "clipRegionId" in command:
        expected_keys.add("clipRegionId")
    _require_exact_keys(command, expected_keys, f"commands[{index}]")
    stroke_width = _require_number(command["width"], "width")
    if stroke_width <= 0 or stroke_width > max(width, height) / 2:
        raise ProjectDocumentError(f"commands[{index}] has an invalid width")

    points = command["points"]
    if not isinstance(points, list) or not points:
        raise ProjectDocumentError(f"commands[{index}] must contain points")
    normalized_points = [
        _validate_point(point, width=width, height=height, index=index)
        for point in points
    ]
    normalized: dict[str, Any] = {
        "type": command_type,
        "width": stroke_width,
        "points": normalized_points,
    }
    if command_type == "stroke":
        normalized["color"] = _require_color(command["color"])
    if "clipRegionId" in command:
        clip_region_id = _require_integer(command["clipRegionId"], "clipRegionId")
        if clip_region_id not in valid_region_ids:
            raise ProjectDocumentError(
                f"commands[{index}] references an invalid region"
            )
        normalized["clipRegionId"] = clip_region_id
    return normalized, len(normalized_points)


def _validate_point(
    value: Any,
    *,
    width: int,
    height: int,
    index: int,
) -> dict[str, float]:
    point = _require_dict(value, f"commands[{index}].points")
    _require_exact_keys(point, {"x", "y"}, f"commands[{index}].points")
    x = _require_number(point["x"], "x")
    y = _require_number(point["y"], "y")
    if not 0 <= x <= width or not 0 <= y <= height:
        raise ProjectDocumentError(f"commands[{index}] has an out-of-bounds point")
    return {"x": x, "y": y}


def _validate_viewport(value: Any) -> dict[str, float]:
    viewport = _require_dict(value, "viewport")
    _require_exact_keys(viewport, {"zoom", "panX", "panY"}, "viewport")
    zoom = _require_number(viewport["zoom"], "zoom")
    pan_x = _require_number(viewport["panX"], "panX")
    pan_y = _require_number(viewport["panY"], "panY")
    if not 1 <= zoom <= 4:
        raise ProjectDocumentError("viewport zoom must be between 1 and 4")
    if abs(pan_x) > 100_000 or abs(pan_y) > 100_000:
        raise ProjectDocumentError("viewport pan is outside the supported range")
    return {"zoom": zoom, "panX": pan_x, "panY": pan_y}


def _require_dict(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ProjectDocumentError(f"{label} must be an object")
    return value


def _require_exact_keys(
    value: dict[str, Any],
    expected: set[str],
    label: str,
) -> None:
    if set(value) != expected:
        raise ProjectDocumentError(f"{label} has invalid fields")


def _require_integer(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProjectDocumentError(f"{label} must be an integer")
    return value


def _require_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProjectDocumentError(f"{label} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ProjectDocumentError(f"{label} must be finite")
    return number


def _require_color(value: Any) -> str:
    if not isinstance(value, str) or not COLOR_PATTERN.fullmatch(value):
        raise ProjectDocumentError("color must use #RRGGBB format")
    return value.lower()
