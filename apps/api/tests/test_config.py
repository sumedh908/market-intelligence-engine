from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from types import ModuleType

import pytest

from market_intelligence import config
from market_intelligence.config import (
    ConfigurationError,
    check_env,
    get_cors_origins,
    get_frontend_dist_dir,
    get_patentsview_api_key,
    parse_cors_origins,
    parse_positive_int_env,
)

__all__: list[str] = []

CONFIG_SOURCE = Path(config.__file__)
DEFAULT_SUBAGENT_TIMEOUT = 60
DEFAULT_PIPELINE_TIMEOUT = 150
DEFAULT_DEV_ORIGIN = "http://localhost:5173"
DEFAULT_FRONTEND_DIST = "frontend/dist"


def _import_fresh_config() -> ModuleType:
    """Execute config.py as a separate module so import-time parsing can be re-run."""
    spec = importlib.util.spec_from_file_location("config_under_test", CONFIG_SOURCE)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_subagent_timeout_env_set_uses_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUBAGENT_TIMEOUT_SECONDS", "30")
    fresh = _import_fresh_config()
    assert fresh.SUBAGENT_TIMEOUT_SECONDS == 30


def test_timeouts_unset_use_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SUBAGENT_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("PIPELINE_TIMEOUT_SECONDS", raising=False)
    fresh = _import_fresh_config()
    assert fresh.SUBAGENT_TIMEOUT_SECONDS == DEFAULT_SUBAGENT_TIMEOUT
    assert fresh.PIPELINE_TIMEOUT_SECONDS == DEFAULT_PIPELINE_TIMEOUT


def test_pipeline_timeout_env_set_uses_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIPELINE_TIMEOUT_SECONDS", "200")
    fresh = _import_fresh_config()
    assert fresh.PIPELINE_TIMEOUT_SECONDS == 200


@pytest.mark.parametrize("raw", ["abc", "", "1.5", "0", "-5"])
def test_import_with_invalid_timeout_falls_back_and_warns(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, raw: str
) -> None:
    monkeypatch.setenv("SUBAGENT_TIMEOUT_SECONDS", raw)
    with caplog.at_level(logging.WARNING):
        fresh = _import_fresh_config()
    assert fresh.SUBAGENT_TIMEOUT_SECONDS == DEFAULT_SUBAGENT_TIMEOUT
    assert "SUBAGENT_TIMEOUT_SECONDS" in caplog.text


def test_parse_positive_int_env_unset_returns_default_without_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("SOME_TIMEOUT", raising=False)
    with caplog.at_level(logging.WARNING):
        assert parse_positive_int_env("SOME_TIMEOUT", 7) == 7
    assert caplog.text == ""


def test_retry_policy_constants_match_plan() -> None:
    assert config.RETRY_MAX_ATTEMPTS == 2
    assert config.RETRY_INITIAL_DELAY_SECONDS == 1.0
    assert config.RETRY_MAX_DELAY_SECONDS == 10.0


def test_get_cors_origins_unset_returns_dev_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    assert get_cors_origins() == [DEFAULT_DEV_ORIGIN]


def test_get_cors_origins_reads_env_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://a.example,https://b.example")
    assert get_cors_origins() == ["https://a.example", "https://b.example"]


def test_get_cors_origins_wildcard_in_env_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "*")
    with pytest.raises(ConfigurationError, match="CORS_ALLOWED_ORIGINS"):
        get_cors_origins()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (" https://a.example , https://b.example ", ["https://a.example", "https://b.example"]),
        ("https://a.example,", ["https://a.example"]),
        ("https://a.example,, ,https://b.example", ["https://a.example", "https://b.example"]),
        ("", []),
        (" , ,", []),
    ],
)
def test_parse_cors_origins_cleans_entries(raw: str, expected: list[str]) -> None:
    assert parse_cors_origins(raw) == expected


@pytest.mark.parametrize("raw", ["*", " * ", "https://a.example,*"])
def test_parse_cors_origins_wildcard_raises_configuration_error(raw: str) -> None:
    with pytest.raises(ConfigurationError):
        parse_cors_origins(raw)


def test_get_frontend_dist_dir_unset_returns_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FRONTEND_DIST_DIR", raising=False)
    assert get_frontend_dist_dir() == Path(DEFAULT_FRONTEND_DIST)


def test_get_frontend_dist_dir_reads_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FRONTEND_DIST_DIR", str(tmp_path))
    assert get_frontend_dist_dir() == tmp_path


def test_get_patentsview_api_key_set_returns_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATENTSVIEW_API_KEY", "  secret-key ")
    assert get_patentsview_api_key() == "secret-key"


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_get_patentsview_api_key_unset_or_blank_returns_none(
    monkeypatch: pytest.MonkeyPatch, raw: str | None
) -> None:
    if raw is None:
        monkeypatch.delenv("PATENTSVIEW_API_KEY", raising=False)
    else:
        monkeypatch.setenv("PATENTSVIEW_API_KEY", raw)
    assert get_patentsview_api_key() is None


def test_check_env_missing_key_raises_error_naming_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ConfigurationError, match="ANTHROPIC_API_KEY"):
        check_env()


def test_check_env_key_present_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    check_env()


def test_configuration_error_is_runtime_error() -> None:
    """Existing callers catching RuntimeError keep working."""
    assert issubclass(ConfigurationError, RuntimeError)
