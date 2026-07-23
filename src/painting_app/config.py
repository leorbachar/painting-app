"""Validated environment configuration for the painting application."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url

ENV_PREFIX = "PAINTING_"
VALID_ENVIRONMENTS = frozenset({"development", "testing", "production"})
DEFAULT_MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class ConfigurationError(RuntimeError):
    """Raised when application configuration is unsafe or invalid."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Application settings after environment parsing and validation."""

    environment: str
    secret_key: str
    database_url: str
    asset_root: Path
    temporary_root: Path
    max_upload_bytes: int
    trusted_proxy_hops: int
    log_level: str

    @classmethod
    def from_environment(
        cls,
        environment: Mapping[str, str] | None = None,
    ) -> Settings:
        """Read settings from a mapping, normally the process environment."""

        values = os.environ if environment is None else environment
        profile = values.get(f"{ENV_PREFIX}ENV", "development").lower()
        default_data_root = Path.cwd() / "var"

        settings = cls(
            environment=profile,
            secret_key=values.get(
                f"{ENV_PREFIX}SECRET_KEY",
                "development-only-secret",
            ),
            database_url=values.get(
                f"{ENV_PREFIX}DATABASE_URL",
                f"sqlite:///{default_data_root / 'painting.sqlite3'}",
            ),
            asset_root=Path(
                values.get(
                    f"{ENV_PREFIX}ASSET_ROOT",
                    str(default_data_root / "assets"),
                )
            ),
            temporary_root=Path(
                values.get(
                    f"{ENV_PREFIX}TEMP_ROOT",
                    str(default_data_root / "tmp"),
                )
            ),
            max_upload_bytes=_parse_positive_int(
                values.get(
                    f"{ENV_PREFIX}MAX_UPLOAD_BYTES",
                    str(DEFAULT_MAX_UPLOAD_BYTES),
                ),
                f"{ENV_PREFIX}MAX_UPLOAD_BYTES",
            ),
            trusted_proxy_hops=_parse_nonnegative_int(
                values.get(f"{ENV_PREFIX}TRUSTED_PROXY_HOPS", "0"),
                f"{ENV_PREFIX}TRUSTED_PROXY_HOPS",
            ),
            log_level=values.get(f"{ENV_PREFIX}LOG_LEVEL", "INFO").upper(),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        """Fail early when settings are inconsistent or unsafe."""

        if self.environment not in VALID_ENVIRONMENTS:
            choices = ", ".join(sorted(VALID_ENVIRONMENTS))
            raise ConfigurationError(
                f"{ENV_PREFIX}ENV must be one of: {choices}"
            )
        if not self.database_url:
            raise ConfigurationError(f"{ENV_PREFIX}DATABASE_URL cannot be empty")
        if not self.asset_root.is_absolute():
            raise ConfigurationError(f"{ENV_PREFIX}ASSET_ROOT must be absolute")
        if not self.temporary_root.is_absolute():
            raise ConfigurationError(f"{ENV_PREFIX}TEMP_ROOT must be absolute")
        if self.asset_root == self.temporary_root:
            raise ConfigurationError("asset and temporary roots must differ")
        if self.trusted_proxy_hops > 1:
            raise ConfigurationError(
                f"{ENV_PREFIX}TRUSTED_PROXY_HOPS cannot exceed 1"
            )
        if self.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ConfigurationError(f"Unsupported log level: {self.log_level}")

        if self.environment == "production":
            if len(self.secret_key) < 32:
                raise ConfigurationError(
                    f"{ENV_PREFIX}SECRET_KEY must contain at least 32 characters "
                    "in production"
                )
            if self.secret_key == "development-only-secret":
                raise ConfigurationError(
                    f"{ENV_PREFIX}SECRET_KEY must be changed in production"
                )
            if self.trusted_proxy_hops != 1:
                raise ConfigurationError(
                    f"{ENV_PREFIX}TRUSTED_PROXY_HOPS must be 1 in production"
                )

    def as_flask_config(self) -> dict[str, Any]:
        """Convert validated settings into Flask configuration keys."""

        return {
            "APP_ENV": self.environment,
            "ASSET_ROOT": self.asset_root,
            "DATABASE_URL": self.database_url,
            "LOG_LEVEL": self.log_level,
            "MAX_CONTENT_LENGTH": self.max_upload_bytes,
            "SECRET_KEY": self.secret_key,
            "SESSION_COOKIE_HTTPONLY": True,
            "SESSION_COOKIE_SAMESITE": "Lax",
            "SESSION_COOKIE_SECURE": self.environment == "production",
            "SQLALCHEMY_DATABASE_URI": self.database_url,
            "SQLALCHEMY_TRACK_MODIFICATIONS": False,
            "TEMPORARY_ROOT": self.temporary_root,
            "TESTING": self.environment == "testing",
            "TRUSTED_PROXY_HOPS": self.trusted_proxy_hops,
        }

    def prepare_development_directories(self) -> None:
        """Create local writable directories for a clean development checkout."""

        if self.environment != "development":
            return

        directories = {self.asset_root, self.temporary_root}
        database_url = make_url(self.database_url)
        if (
            database_url.drivername == "sqlite"
            and database_url.database
            and database_url.database != ":memory:"
        ):
            directories.add(Path(database_url.database).parent)

        try:
            for directory in directories:
                directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ConfigurationError(
                f"Cannot create development directory: {directory}"
            ) from exc


def _parse_positive_int(value: str, name: str) -> int:
    parsed = _parse_integer(value, name)
    if parsed <= 0:
        raise ConfigurationError(f"{name} must be positive")
    return parsed


def _parse_nonnegative_int(value: str, name: str) -> int:
    parsed = _parse_integer(value, name)
    if parsed < 0:
        raise ConfigurationError(f"{name} cannot be negative")
    return parsed


def _parse_integer(value: str, name: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer") from exc
