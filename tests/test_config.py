"""Tests for validated environment configuration."""

from pathlib import Path

import pytest

from painting_app import create_app
from painting_app.config import ConfigurationError, Settings


def test_testing_configuration_uses_explicit_paths(tmp_path: Path) -> None:
    settings = Settings.from_environment(
        {
            "PAINTING_ENV": "testing",
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
            "PAINTING_MAX_UPLOAD_BYTES": "1024",
        }
    )

    assert settings.environment == "testing"
    assert settings.max_upload_bytes == 1024
    assert settings.asset_root == tmp_path / "assets"


def test_rejects_relative_writable_path() -> None:
    with pytest.raises(ConfigurationError, match="ASSET_ROOT must be absolute"):
        Settings.from_environment({"PAINTING_ASSET_ROOT": "relative/assets"})


def test_rejects_invalid_numeric_limit(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="must be positive"):
        Settings.from_environment(
            {
                "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
                "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
                "PAINTING_MAX_UPLOAD_BYTES": "0",
            }
        )


def test_production_requires_strong_secret_and_one_proxy(tmp_path: Path) -> None:
    common = {
        "PAINTING_ENV": "production",
        "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
        "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
    }

    with pytest.raises(ConfigurationError, match="at least 32 characters"):
        Settings.from_environment(common)

    with pytest.raises(ConfigurationError, match="TRUSTED_PROXY_HOPS must be 1"):
        Settings.from_environment(
            {
                **common,
                "PAINTING_SECRET_KEY": "x" * 32,
            }
        )


def test_production_configuration_is_accepted(tmp_path: Path) -> None:
    settings = Settings.from_environment(
        {
            "PAINTING_ENV": "production",
            "PAINTING_SECRET_KEY": "x" * 32,
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
            "PAINTING_TRUSTED_PROXY_HOPS": "1",
        }
    )

    assert settings.environment == "production"
    assert settings.trusted_proxy_hops == 1


def test_runtime_overrides_are_rejected_outside_tests(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="allowed only in tests"):
        create_app(
            {"SECRET_KEY": "bypassed"},
            environment={
                "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
                "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
            },
        )


def test_development_creates_local_runtime_directories(tmp_path: Path) -> None:
    settings = Settings.from_environment(
        {
            "PAINTING_ENV": "development",
            "PAINTING_DATABASE_URL": (
                f"sqlite:///{tmp_path / 'data' / 'painting.sqlite3'}"
            ),
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
        }
    )

    settings.prepare_development_directories()

    assert (tmp_path / "data").is_dir()
    assert (tmp_path / "assets").is_dir()
    assert (tmp_path / "tmp").is_dir()
