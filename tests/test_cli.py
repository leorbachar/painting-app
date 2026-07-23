"""Tests for the image-normalization command."""

from pathlib import Path

from PIL import Image, ImageDraw

from painting_app.cli import main


def test_normalize_image_command(tmp_path: Path, capsys: object) -> None:
    source = tmp_path / "source.jpg"
    output = tmp_path / "output.png"
    Image.new("RGB", (3, 2), "purple").save(source)

    exit_code = main(["normalize-image", str(source), str(output)])

    assert exit_code == 0
    assert output.is_file()
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "Normalized JPEG" in captured.out
    assert "3x2" in captured.out


def test_analyze_regions_command(tmp_path: Path, capsys: object) -> None:
    source = tmp_path / "source.png"
    output = tmp_path / "analysis"
    image = Image.new("RGB", (20, 20), "white")
    ImageDraw.Draw(image).rectangle((3, 3, 16, 16), outline="black")
    image.save(source)

    exit_code = main(["analyze-regions", str(source), str(output)])

    assert exit_code == 0
    assert (output / "region-map.png").is_file()
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "Found 1 paintable regions" in captured.out
