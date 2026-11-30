"""Typed, environment-driven settings.

Every value is read from ``os.environ`` at call time (no new dependencies), so tests patch the
environment rather than this module. ``config.py`` re-exports the public names for existing
callers.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

__all__ = [
    "MODEL",
    "ConfigurationError",
    "Settings",
    "check_env",
    "get_cors_origins",
    "get_frontend_dist_dir",
    "get_patentsview_api_key",
    "get_pipeline_timeout_seconds",
    "get_subagent_timeout_seconds",
    "load_settings",
    "parse_cors_origins",
    "parse_positive_int_env",
]

logger = logging.getLogger(__name__)

MODEL: Final = "claude-sonnet-4-6"

DEFAULT_SUBAGENT_TIMEOUT_SECONDS: Final = 60
DEFAULT_PIPELINE_TIMEOUT_SECONDS: Final = 150
DEFAULT_CORS_ORIGINS: Final = "http://localhost:5173"
WILDCARD_ORIGIN: Final = "*"

ANTHROPIC_API_KEY_ENV: Final = "ANTHROPIC_API_KEY"
PATENTSVIEW_API_KEY_ENV: Final = "PATENTSVIEW_API_KEY"
CORS_ORIGINS_ENV: Final = "CORS_ALLOWED_ORIGINS"
FRONTEND_DIST_ENV: Final = "FRONTEND_DIST_DIR"
SUBAGENT_TIMEOUT_ENV: Final = "SUBAGENT_TIMEOUT_SECONDS"
PIPELINE_TIMEOUT_ENV: Final = "PIPELINE_TIMEOUT_SECONDS"

# Development fallback for the built frontend, relative to a checkout root.
FRONTEND_DIST_CHECKOUT_PARTS: Final = ("apps", "web", "dist")
SOURCE_LAYOUT_DIR: Final = "src"
PROJECT_MARKER_FILE: Final = "pyproject.toml"

PACKAGE_DIR: Final = Path(__file__).resolve().parent


class ConfigurationError(RuntimeError):
    """Raised when required configuration is missing or unsafe."""


def parse_positive_int_env(name: str, default: int) -> int:
    """Read an environment variable as a positive integer, never raising.

    Args:
        name: Environment variable to read.
        default: Value returned when the variable is unset, non-integer, zero or negative.

    Returns:
        The parsed positive integer, or ``default`` (with a logged warning) when the value is
        invalid. Safe to call at import time.
    """
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning("%s=%r is not an integer; falling back to %d", name, raw, default)
        return default
    if value <= 0:
        logger.warning("%s=%d must be positive; falling back to %d", name, value, default)
        return default
    return value


def get_subagent_timeout_seconds() -> int:
    """Return the per-subagent timeout in seconds (``SUBAGENT_TIMEOUT_SECONDS``, default 60)."""
    return parse_positive_int_env(SUBAGENT_TIMEOUT_ENV, DEFAULT_SUBAGENT_TIMEOUT_SECONDS)


def get_pipeline_timeout_seconds() -> int:
    """Return the whole-pipeline timeout in seconds (``PIPELINE_TIMEOUT_SECONDS``, default 150)."""
    return parse_positive_int_env(PIPELINE_TIMEOUT_ENV, DEFAULT_PIPELINE_TIMEOUT_SECONDS)


def parse_cors_origins(raw: str) -> list[str]:
    """Split a comma-separated origin list, trimming spaces and dropping empty entries.

    Args:
        raw: Comma-separated origins, e.g. ``"http://a.com, http://b.com,"``.

    Returns:
        The cleaned list of origins (empty when ``raw`` holds no origins).

    Raises:
        ConfigurationError: If the wildcard ``*`` is present.
    """
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    if WILDCARD_ORIGIN in origins:
        raise ConfigurationError(
            f"{CORS_ORIGINS_ENV} must list explicit origins; the wildcard '*' is not allowed."
        )
    return origins


def get_cors_origins() -> list[str]:
    """Return the allowed CORS origins from the environment.

    Defaults to the local dev origin when the variable is unset; a set-but-empty value yields
    no allowed origins.

    Raises:
        ConfigurationError: If the configured list contains ``*``.
    """
    return parse_cors_origins(os.environ.get(CORS_ORIGINS_ENV, DEFAULT_CORS_ORIGINS))


def _find_development_frontend_dist(package_dir: Path) -> Path | None:
    """Locate ``apps/web/dist`` for an editable install, or return None.

    Only a source checkout qualifies: ``package_dir`` must sit in a ``src`` directory next to a
    ``pyproject.toml``. A regular install (e.g. in ``site-packages``) never matches, so no path
    is guessed there. The checkout is then walked upwards for ``apps/web/dist``.
    """
    source_dir = package_dir.parent
    project_root = source_dir.parent
    if source_dir.name != SOURCE_LAYOUT_DIR or not (project_root / PROJECT_MARKER_FILE).is_file():
        return None
    for ancestor in project_root.parents:
        candidate = ancestor.joinpath(*FRONTEND_DIST_CHECKOUT_PARTS)
        if candidate.is_dir():
            return candidate
    return None


def get_frontend_dist_dir() -> Path | None:
    """Return the directory holding the built frontend, or None when it cannot be resolved.

    ``FRONTEND_DIST_DIR`` is authoritative when set and non-blank (containers must set it).
    Otherwise, for an editable install only, the ``apps/web/dist`` directory found by walking up
    from the package file is used, independent of the current working directory. The directory's
    contents are not validated here.
    """
    configured = os.environ.get(FRONTEND_DIST_ENV, "").strip()
    if configured:
        return Path(configured)
    return _find_development_frontend_dist(PACKAGE_DIR)


def get_patentsview_api_key() -> str | None:
    """Return the optional PatentsView API key, or None when unset or blank."""
    key = os.environ.get(PATENTSVIEW_API_KEY_ENV, "").strip()
    return key or None


def check_env() -> None:
    """Validate required environment configuration.

    Raises:
        ConfigurationError: If ANTHROPIC_API_KEY is missing.
    """
    if not os.environ.get(ANTHROPIC_API_KEY_ENV):
        raise ConfigurationError(
            f"{ANTHROPIC_API_KEY_ENV} not set in environment. "
            "Set it or run inside a Claude Code session."
        )


@dataclass(frozen=True)
class Settings:
    """Immutable snapshot of the application settings."""

    model: str
    subagent_timeout_seconds: int
    pipeline_timeout_seconds: int
    cors_allowed_origins: tuple[str, ...]
    frontend_dist_dir: Path | None
    patentsview_api_key: str | None = field(repr=False)


def load_settings() -> Settings:
    """Read the current environment into a :class:`Settings` snapshot.

    Does not require ``ANTHROPIC_API_KEY``; call :func:`check_env` for that.

    Raises:
        ConfigurationError: If ``CORS_ALLOWED_ORIGINS`` contains the wildcard ``*``.
    """
    return Settings(
        model=MODEL,
        subagent_timeout_seconds=get_subagent_timeout_seconds(),
        pipeline_timeout_seconds=get_pipeline_timeout_seconds(),
        cors_allowed_origins=tuple(get_cors_origins()),
        frontend_dist_dir=get_frontend_dist_dir(),
        patentsview_api_key=get_patentsview_api_key(),
    )
