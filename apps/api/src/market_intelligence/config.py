from __future__ import annotations

from .settings import (
    MODEL,
    ConfigurationError,
    check_env,
    get_cors_origins,
    get_frontend_dist_dir,
    get_patentsview_api_key,
    get_pipeline_timeout_seconds,
    get_subagent_timeout_seconds,
    parse_cors_origins,
    parse_positive_int_env,
)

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

# Import-time snapshots of the timeouts; agents import these names and tests patch them.
SUBAGENT_TIMEOUT_SECONDS: int = get_subagent_timeout_seconds()
PIPELINE_TIMEOUT_SECONDS: int = get_pipeline_timeout_seconds()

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
