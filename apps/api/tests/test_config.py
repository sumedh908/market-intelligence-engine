from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from types import ModuleType

import pytest

from market_intelligence import config, settings

__all__: list[str] = []

CONFIG_SOURCE = Path(config.__file__)
FRESH_MODULE_NAME = "market_intelligence._config_under_test"
DEFAULT_SUBAGENT_TIMEOUT = 60
DEFAULT_PIPELINE_TIMEOUT = 150


def _import_fresh_config() -> ModuleType:
    """Execute config.py as a separate module so import-time parsing can be re-run.

    The module name sits inside the package so relative imports resolve, and the module is not
    registered in ``sys.modules``, so the real ``config`` module is left untouched.
    """
    spec = importlib.util.spec_from_file_location(FRESH_MODULE_NAME, CONFIG_SOURCE)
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


def test_retry_policy_constants_match_plan() -> None:
    assert config.RETRY_MAX_ATTEMPTS == 2
    assert config.RETRY_INITIAL_DELAY_SECONDS == 1.0
    assert config.RETRY_MAX_DELAY_SECONDS == 10.0


def test_model_is_pinned() -> None:
    assert config.MODEL == "claude-sonnet-4-6"


@pytest.mark.parametrize(
    "name",
    [
        "MODEL",
        "ConfigurationError",
        "check_env",
        "get_cors_origins",
        "get_frontend_dist_dir",
        "get_patentsview_api_key",
        "parse_cors_origins",
        "parse_positive_int_env",
    ],
)
def test_reexported_names_are_the_settings_objects(name: str) -> None:
    """Existing callers importing from config get the very same objects as settings."""
    assert getattr(config, name) is getattr(settings, name)
    assert name in config.__all__


def test_configuration_error_is_runtime_error() -> None:
    """Existing callers catching RuntimeError keep working."""
    assert issubclass(config.ConfigurationError, RuntimeError)
