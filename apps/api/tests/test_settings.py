from __future__ import annotations

import dataclasses
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from market_intelligence import settings
from market_intelligence.api import create_app
from market_intelligence.settings import (
    ConfigurationError,
    Settings,
    check_env,
    get_cors_origins,
    get_frontend_dist_dir,
    get_patentsview_api_key,
    get_pipeline_timeout_seconds,
    get_subagent_timeout_seconds,
    load_settings,
    parse_cors_origins,
    parse_positive_int_env,
)

__all__: list[str] = []

DEFAULT_SUBAGENT_TIMEOUT = 60
DEFAULT_PIPELINE_TIMEOUT = 150
DEFAULT_DEV_ORIGIN = "http://localhost:5173"
PINNED_MODEL = "claude-sonnet-4-6"
INDEX_MARKER = "spa-index-marker"
ENV_NAMES = (
    "SUBAGENT_TIMEOUT_SECONDS",
    "PIPELINE_TIMEOUT_SECONDS",
    "CORS_ALLOWED_ORIGINS",
    "FRONTEND_DIST_DIR",
    "PATENTSVIEW_API_KEY",
)


@pytest.fixture()
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Remove every setting variable so tests start from the defaults."""
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.fixture()
def checkout(tmp_path: Path) -> Path:
    """A fake source checkout: apps/api (editable layout) next to a built apps/web/dist."""
    package_dir = tmp_path / "apps" / "api" / "src" / "market_intelligence"
    package_dir.mkdir(parents=True)
    (tmp_path / "apps" / "api" / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    dist = tmp_path / "apps" / "web" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text(f"<html>{INDEX_MARKER}</html>", encoding="utf-8")
    return package_dir


def _checkout_dist(checkout: Path) -> Path:
    return checkout.parents[2] / "web" / "dist"


# --- defaults and the settings object -------------------------------------------------------


def test_load_settings_defaults_match_previous_values(
    clean_env: pytest.MonkeyPatch, checkout: Path
) -> None:
    clean_env.setattr(settings, "PACKAGE_DIR", checkout)
    assert load_settings() == Settings(
        model=PINNED_MODEL,
        subagent_timeout_seconds=DEFAULT_SUBAGENT_TIMEOUT,
        pipeline_timeout_seconds=DEFAULT_PIPELINE_TIMEOUT,
        cors_allowed_origins=(DEFAULT_DEV_ORIGIN,),
        frontend_dist_dir=_checkout_dist(checkout),
        patentsview_api_key=None,
    )


def test_load_settings_reads_environment(clean_env: pytest.MonkeyPatch, tmp_path: Path) -> None:
    clean_env.setenv("SUBAGENT_TIMEOUT_SECONDS", "30")
    clean_env.setenv("PIPELINE_TIMEOUT_SECONDS", "90")
    clean_env.setenv("CORS_ALLOWED_ORIGINS", "https://a.example, https://b.example")
    clean_env.setenv("FRONTEND_DIST_DIR", str(tmp_path))
    clean_env.setenv("PATENTSVIEW_API_KEY", "secret-key")
    loaded = load_settings()
    assert loaded.subagent_timeout_seconds == 30
    assert loaded.pipeline_timeout_seconds == 90
    assert loaded.cors_allowed_origins == ("https://a.example", "https://b.example")
    assert loaded.frontend_dist_dir == tmp_path
    assert loaded.patentsview_api_key == "secret-key"


def test_settings_repr_does_not_leak_api_key(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("PATENTSVIEW_API_KEY", "secret-key")
    assert "secret-key" not in repr(load_settings())


def test_settings_is_immutable(clean_env: pytest.MonkeyPatch) -> None:
    loaded = load_settings()
    with pytest.raises(dataclasses.FrozenInstanceError):
        loaded.model = "other"  # type: ignore[misc]


def test_load_settings_wildcard_cors_raises(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("CORS_ALLOWED_ORIGINS", "*")
    with pytest.raises(ConfigurationError, match="CORS_ALLOWED_ORIGINS"):
        load_settings()


# --- timeouts -------------------------------------------------------------------------------


def test_timeouts_unset_use_defaults(clean_env: pytest.MonkeyPatch) -> None:
    assert get_subagent_timeout_seconds() == DEFAULT_SUBAGENT_TIMEOUT
    assert get_pipeline_timeout_seconds() == DEFAULT_PIPELINE_TIMEOUT


@pytest.mark.parametrize("raw", ["abc", "", "1.5", "0", "-5"])
def test_invalid_timeout_falls_back_and_warns(
    clean_env: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, raw: str
) -> None:
    clean_env.setenv("PIPELINE_TIMEOUT_SECONDS", raw)
    with caplog.at_level(logging.WARNING):
        assert get_pipeline_timeout_seconds() == DEFAULT_PIPELINE_TIMEOUT
    assert "PIPELINE_TIMEOUT_SECONDS" in caplog.text


def test_parse_positive_int_env_unset_returns_default_without_warning(
    clean_env: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    clean_env.delenv("SOME_TIMEOUT", raising=False)
    with caplog.at_level(logging.WARNING):
        assert parse_positive_int_env("SOME_TIMEOUT", 7) == 7
    assert caplog.text == ""


def test_parse_positive_int_env_valid_value_is_returned(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("SOME_TIMEOUT", "12")
    assert parse_positive_int_env("SOME_TIMEOUT", 7) == 12


# --- CORS -----------------------------------------------------------------------------------


def test_get_cors_origins_unset_returns_dev_origin(clean_env: pytest.MonkeyPatch) -> None:
    assert get_cors_origins() == [DEFAULT_DEV_ORIGIN]


def test_get_cors_origins_reads_env_list(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("CORS_ALLOWED_ORIGINS", "https://a.example,https://b.example")
    assert get_cors_origins() == ["https://a.example", "https://b.example"]


def test_get_cors_origins_wildcard_in_env_raises(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("CORS_ALLOWED_ORIGINS", "*")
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


# --- frontend dist resolution ---------------------------------------------------------------


def test_get_frontend_dist_dir_env_overrides_dev_fallback(
    clean_env: pytest.MonkeyPatch, checkout: Path, tmp_path: Path
) -> None:
    explicit = tmp_path / "explicit"
    clean_env.setattr(settings, "PACKAGE_DIR", checkout)
    clean_env.setenv("FRONTEND_DIST_DIR", str(explicit))
    assert get_frontend_dist_dir() == explicit


def test_get_frontend_dist_dir_blank_env_uses_dev_fallback(
    clean_env: pytest.MonkeyPatch, checkout: Path
) -> None:
    clean_env.setattr(settings, "PACKAGE_DIR", checkout)
    clean_env.setenv("FRONTEND_DIST_DIR", "   ")
    assert get_frontend_dist_dir() == _checkout_dist(checkout)


def test_get_frontend_dist_dir_editable_install_without_built_dist_is_none(
    clean_env: pytest.MonkeyPatch, checkout: Path
) -> None:
    dist = _checkout_dist(checkout)
    (dist / "index.html").unlink()
    dist.rmdir()
    clean_env.setattr(settings, "PACKAGE_DIR", checkout)
    assert get_frontend_dist_dir() is None


def test_get_frontend_dist_dir_site_packages_install_does_not_guess(
    clean_env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A non-editable install has no pyproject.toml beside it, so nothing is guessed."""
    dist = tmp_path / "apps" / "web" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("x", encoding="utf-8")
    installed = tmp_path / "venv" / "lib" / "site-packages" / "market_intelligence"
    installed.mkdir(parents=True)
    clean_env.setattr(settings, "PACKAGE_DIR", installed)
    assert get_frontend_dist_dir() is None


def test_get_frontend_dist_dir_src_layout_without_pyproject_does_not_guess(
    clean_env: pytest.MonkeyPatch, checkout: Path
) -> None:
    (checkout.parents[1] / "pyproject.toml").unlink()
    clean_env.setattr(settings, "PACKAGE_DIR", checkout)
    assert get_frontend_dist_dir() is None


@pytest.mark.parametrize("cwd_name", ["repo_root", "api_dir", "elsewhere"])
def test_create_app_serves_dev_frontend_from_any_cwd(
    clean_env: pytest.MonkeyPatch, checkout: Path, tmp_path: Path, cwd_name: str
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    cwds = {"repo_root": tmp_path, "api_dir": checkout.parents[1], "elsewhere": elsewhere}
    clean_env.setattr(settings, "PACKAGE_DIR", checkout)
    clean_env.chdir(cwds[cwd_name])
    client = TestClient(create_app())
    assert INDEX_MARKER in client.get("/").text


def test_create_app_explicit_env_dir_overrides_dev_fallback(
    clean_env: pytest.MonkeyPatch, checkout: Path, tmp_path: Path
) -> None:
    override = tmp_path / "override"
    override.mkdir()
    (override / "index.html").write_text("override-marker", encoding="utf-8")
    clean_env.setattr(settings, "PACKAGE_DIR", checkout)
    clean_env.setenv("FRONTEND_DIST_DIR", str(override))
    client = TestClient(create_app())
    assert "override-marker" in client.get("/").text


def test_create_app_site_packages_install_without_env_has_no_static_mount(
    clean_env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    installed = tmp_path / "venv" / "lib" / "site-packages" / "market_intelligence"
    installed.mkdir(parents=True)
    clean_env.setattr(settings, "PACKAGE_DIR", installed)
    client = TestClient(create_app())
    assert client.get("/").status_code == 404
    assert client.get("/health").status_code == 200


# --- secrets and required environment -------------------------------------------------------


def test_get_patentsview_api_key_set_returns_value(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("PATENTSVIEW_API_KEY", "  secret-key ")
    assert get_patentsview_api_key() == "secret-key"


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_get_patentsview_api_key_unset_or_blank_returns_none(
    clean_env: pytest.MonkeyPatch, raw: str | None
) -> None:
    if raw is not None:
        clean_env.setenv("PATENTSVIEW_API_KEY", raw)
    assert get_patentsview_api_key() is None


def test_check_env_missing_key_raises_error_naming_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ConfigurationError, match="ANTHROPIC_API_KEY not set in environment"):
        check_env()


def test_check_env_key_present_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    check_env()
