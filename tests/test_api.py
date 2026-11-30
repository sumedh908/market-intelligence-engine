from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pytest_mock import MockerFixture

from market_intelligence import __version__
from market_intelligence.api import app, create_app
from market_intelligence.config import ConfigurationError
from market_intelligence.models import TOPIC_MAX_LENGTH, AnalysisReport, LatencyMs

__all__: list[str] = []

client = TestClient(app)

_ALLOWED_ORIGIN = "http://localhost:5173"
_OTHER_ORIGIN = "https://evil.example"
_SECRET_TEXT = "secret-internal-detail"
_RUN_TARGET = "market_intelligence.agents.coordinator.run"
_INDEX_HTML = "<!doctype html><title>spa-index</title>"
_ASSET_JS = "console.log('asset');"
_TINY_PIPELINE_TIMEOUT_SECONDS = 0.05

_SAMPLE_REPORT = AnalysisReport(
    topic="solid-state batteries",
    findings=[],
    coverage_gaps=[],
    latency_ms=LatencyMs(parallel=200, sequential_equivalent=400),
    markdown_report="# Solid-State Batteries\n\nSample report.",
)


@pytest.fixture()
def frontend_dir(tmp_path: Path) -> Path:
    """A minimal built frontend: index.html plus one asset."""
    (tmp_path / "index.html").write_text(_INDEX_HTML, encoding="utf-8")
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app.js").write_text(_ASSET_JS, encoding="utf-8")
    return tmp_path


def test_health_returns_ok() -> None:
    """GET /health returns 200 with status 'ok'."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_app_version_matches_package_version() -> None:
    """The OpenAPI version is the package __version__, not a duplicated literal."""
    assert create_app().version == __version__


def test_analyze_returns_200_with_report_shape(mocker: MockerFixture) -> None:
    """POST /analyze with a valid topic returns 200 and the expected AnalysisReport shape."""
    mocker.patch(_RUN_TARGET, AsyncMock(return_value=_SAMPLE_REPORT))
    response = client.post("/analyze", json={"topic": "solid-state batteries"})

    assert response.status_code == 200
    data = response.json()
    assert data["topic"] == "solid-state batteries"
    assert "findings" in data
    assert "latency_ms" in data
    assert "markdown_report" in data


def test_analyze_strips_topic_before_running(mocker: MockerFixture) -> None:
    """POST /analyze passes the whitespace-stripped topic to the coordinator."""
    run_mock = mocker.patch(_RUN_TARGET, AsyncMock(return_value=_SAMPLE_REPORT))
    client.post("/analyze", json={"topic": "  solid-state batteries  "})
    run_mock.assert_awaited_once_with("solid-state batteries")


@pytest.mark.parametrize(
    "body",
    [
        {"topic": ""},
        {"topic": "   "},
        {"topic": "x" * (TOPIC_MAX_LENGTH + 1)},
        {},
    ],
    ids=["empty", "whitespace-only", "too-long", "missing"],
)
def test_analyze_invalid_topic_returns_422(mocker: MockerFixture, body: dict[str, str]) -> None:
    """POST /analyze with an empty, blank, over-long or missing topic returns 422."""
    run_mock = mocker.patch(_RUN_TARGET, AsyncMock(return_value=_SAMPLE_REPORT))
    response = client.post("/analyze", json=body)
    assert response.status_code == 422
    run_mock.assert_not_awaited()


def test_analyze_topic_at_max_length_is_accepted(mocker: MockerFixture) -> None:
    """POST /analyze accepts a topic of exactly TOPIC_MAX_LENGTH characters."""
    mocker.patch(_RUN_TARGET, AsyncMock(return_value=_SAMPLE_REPORT))
    response = client.post("/analyze", json={"topic": "x" * TOPIC_MAX_LENGTH})
    assert response.status_code == 200


def test_cors_allowed_origin_receives_cors_headers(mocker: MockerFixture) -> None:
    """A request from an allowed origin gets an Access-Control-Allow-Origin header."""
    mocker.patch(_RUN_TARGET, AsyncMock(return_value=_SAMPLE_REPORT))
    response = client.post(
        "/analyze", json={"topic": "batteries"}, headers={"Origin": _ALLOWED_ORIGIN}
    )
    assert response.headers["access-control-allow-origin"] == _ALLOWED_ORIGIN


def test_cors_disallowed_origin_receives_no_cors_headers() -> None:
    """A request from a non-allowlisted origin gets no Access-Control-Allow-Origin header."""
    response = client.get("/health", headers={"Origin": _OTHER_ORIGIN})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_cors_preflight_from_disallowed_origin_is_rejected() -> None:
    """A preflight from a non-allowlisted origin is refused and carries no allow-origin."""
    response = client.options(
        "/analyze",
        headers={"Origin": _OTHER_ORIGIN, "Access-Control-Request-Method": "POST"},
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_create_app_wildcard_cors_origin_raises_at_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Building the app with CORS_ALLOWED_ORIGINS=* fails fast instead of allowing all origins."""
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "*")
    with pytest.raises(ConfigurationError, match="wildcard"):
        create_app()


def test_create_app_reads_cors_origins_from_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Origins configured through the environment are the ones allowed."""
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", _OTHER_ORIGIN)
    configured = TestClient(create_app(frontend_dir=tmp_path))
    response = configured.get("/health", headers={"Origin": _OTHER_ORIGIN})
    assert response.headers["access-control-allow-origin"] == _OTHER_ORIGIN


def test_analyze_coordinator_error_returns_generic_500(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
) -> None:
    """An unexpected coordinator error yields 500 with no exception text, and is logged."""
    mocker.patch(_RUN_TARGET, AsyncMock(side_effect=RuntimeError(_SECRET_TEXT)))
    with caplog.at_level(logging.ERROR, logger="market_intelligence.api"):
        response = client.post("/analyze", json={"topic": "batteries"})

    assert response.status_code == 500
    assert _SECRET_TEXT not in response.text
    assert "detail" in response.json()
    assert any(_SECRET_TEXT in record.getMessage() or record.exc_info for record in caplog.records)


def test_analyze_error_response_keeps_cors_headers_for_allowed_origin(
    mocker: MockerFixture,
) -> None:
    """A 500 from an allowed origin still carries CORS headers so the browser can read it."""
    mocker.patch(_RUN_TARGET, AsyncMock(side_effect=RuntimeError(_SECRET_TEXT)))
    response = client.post(
        "/analyze", json={"topic": "batteries"}, headers={"Origin": _ALLOWED_ORIGIN}
    )
    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == _ALLOWED_ORIGIN


def test_analyze_missing_api_key_returns_generic_503(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A failing check_env yields 503 without naming the variable in the body, and is logged."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with caplog.at_level(logging.ERROR, logger="market_intelligence.api"):
        response = client.post("/analyze", json={"topic": "batteries"})

    assert response.status_code == 503
    assert "ANTHROPIC_API_KEY" not in response.text
    assert any("ANTHROPIC_API_KEY" in record.getMessage() for record in caplog.records)


def test_analyze_pipeline_deadline_returns_report_with_timeout_gap(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pipeline exceeding the overall deadline answers 200 with a timeout coverage gap."""

    async def _hang(_topic: str) -> AnalysisReport:
        await asyncio.sleep(_TINY_PIPELINE_TIMEOUT_SECONDS * 100)
        return _SAMPLE_REPORT

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    mocker.patch(
        "market_intelligence.agents.coordinator.PIPELINE_TIMEOUT_SECONDS",
        _TINY_PIPELINE_TIMEOUT_SECONDS,
    )
    mocker.patch("market_intelligence.agents.coordinator._pipeline", _hang)

    response = client.post("/analyze", json={"topic": "batteries"})

    assert response.status_code == 200
    gaps = response.json()["coverage_gaps"]
    assert len(gaps) == 1
    assert "timed out" in gaps[0]


def test_static_index_served_at_root_when_frontend_built(frontend_dir: Path) -> None:
    """With a built frontend, GET / returns index.html."""
    built = TestClient(create_app(frontend_dir=frontend_dir))
    response = built.get("/")
    assert response.status_code == 200
    assert "spa-index" in response.text


def test_static_asset_served_when_frontend_built(frontend_dir: Path) -> None:
    """With a built frontend, an existing asset is served as itself."""
    built = TestClient(create_app(frontend_dir=frontend_dir))
    response = built.get("/assets/app.js")
    assert response.status_code == 200
    assert response.text == _ASSET_JS


def test_static_unknown_route_falls_back_to_index(frontend_dir: Path) -> None:
    """With a built frontend, an unknown client-side route returns index.html."""
    built = TestClient(create_app(frontend_dir=frontend_dir))
    response = built.get("/reports/some-client-route")
    assert response.status_code == 200
    assert "spa-index" in response.text


def test_static_mount_does_not_shadow_api_routes(frontend_dir: Path, mocker: MockerFixture) -> None:
    """With a built frontend, /health and POST /analyze still reach the API."""
    mocker.patch(_RUN_TARGET, AsyncMock(return_value=_SAMPLE_REPORT))
    built = TestClient(create_app(frontend_dir=frontend_dir))
    assert built.get("/health").json() == {"status": "ok"}
    assert built.post("/analyze", json={"topic": "batteries"}).status_code == 200


def test_static_path_traversal_does_not_leak_files_outside_directory(
    frontend_dir: Path,
) -> None:
    """A path-traversal request never returns content from outside the frontend directory."""
    secret = frontend_dir.parent / "outside-secret.txt"
    secret.write_text(_SECRET_TEXT, encoding="utf-8")
    built = TestClient(create_app(frontend_dir=frontend_dir))
    response = built.get("/..%2foutside-secret.txt")
    assert _SECRET_TEXT not in response.text


def test_static_directory_from_environment_is_served(
    monkeypatch: pytest.MonkeyPatch, frontend_dir: Path
) -> None:
    """FRONTEND_DIST_DIR selects the directory served when no explicit path is given."""
    monkeypatch.setenv("FRONTEND_DIST_DIR", str(frontend_dir))
    built = TestClient(create_app())
    assert "spa-index" in built.get("/").text


def test_static_routes_absent_without_built_frontend(tmp_path: Path) -> None:
    """Without a built frontend directory, no static routes exist and / is a 404."""
    unbuilt = TestClient(create_app(frontend_dir=tmp_path / "missing"))
    assert unbuilt.get("/").status_code == 404
    assert unbuilt.get("/health").status_code == 200


def test_static_routes_absent_when_index_missing(tmp_path: Path) -> None:
    """A frontend directory without index.html is treated as not built."""
    unbuilt = TestClient(create_app(frontend_dir=tmp_path))
    assert unbuilt.get("/").status_code == 404
