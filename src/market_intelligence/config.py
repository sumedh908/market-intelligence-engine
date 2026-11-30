from __future__ import annotations

import logging
import os
from pathlib import Path

__all__ = [
    "MODEL",
    "SUBAGENT_TIMEOUT_SECONDS",
    "PIPELINE_TIMEOUT_SECONDS",
    "RETRY_MAX_ATTEMPTS",
    "RETRY_INITIAL_DELAY_SECONDS",
    "RETRY_MAX_DELAY_SECONDS",
    "ARXIV_MIN_INTERVAL_SECONDS",
    "WEB_SEARCH_MAX_USES",
    "WEB_SEARCH_MAX_CONTINUATIONS",
    "ConfigurationError",
    "check_env",
    "get_cors_origins",
    "get_frontend_dist_dir",
    "get_patentsview_api_key",
    "parse_cors_origins",
    "parse_positive_int_env",
]

logger = logging.getLogger(__name__)

MODEL = "claude-sonnet-4-6"

DEFAULT_SUBAGENT_TIMEOUT_SECONDS = 60
DEFAULT_PIPELINE_TIMEOUT_SECONDS = 150
DEFAULT_CORS_ORIGINS = "http://localhost:5173"
WILDCARD_ORIGIN = "*"
DEFAULT_FRONTEND_DIST = "frontend/dist"

ANTHROPIC_API_KEY_ENV = "ANTHROPIC_API_KEY"
PATENTSVIEW_API_KEY_ENV = "PATENTSVIEW_API_KEY"
CORS_ORIGINS_ENV = "CORS_ALLOWED_ORIGINS"
FRONTEND_DIST_ENV = "FRONTEND_DIST_DIR"

# Retry policy: attempts is the total number of tries, including the first one.
RETRY_MAX_ATTEMPTS = 2
RETRY_INITIAL_DELAY_SECONDS = 1.0
RETRY_MAX_DELAY_SECONDS = 10.0

# arXiv asks API clients to make at most one request every three seconds.
ARXIV_MIN_INTERVAL_SECONDS = 3.0

# Web search tool budget: searches per request, and how many times a paused
# (stop_reason == "pause_turn") server-tool turn is resumed before giving up.
WEB_SEARCH_MAX_USES = 5
WEB_SEARCH_MAX_CONTINUATIONS = 2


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


SUBAGENT_TIMEOUT_SECONDS: int = parse_positive_int_env(
    "SUBAGENT_TIMEOUT_SECONDS", DEFAULT_SUBAGENT_TIMEOUT_SECONDS
)
PIPELINE_TIMEOUT_SECONDS: int = parse_positive_int_env(
    "PIPELINE_TIMEOUT_SECONDS", DEFAULT_PIPELINE_TIMEOUT_SECONDS
)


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


def get_frontend_dist_dir() -> Path:
    """Return the directory holding the built frontend.

    Read from ``FRONTEND_DIST_DIR``; defaults to ``frontend/dist`` when the variable is unset.
    The directory is not checked for existence here.
    """
    return Path(os.environ.get(FRONTEND_DIST_ENV, DEFAULT_FRONTEND_DIST))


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
