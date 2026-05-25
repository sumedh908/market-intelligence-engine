from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from market_intelligence.api import app
from market_intelligence.models import AnalysisReport, LatencyMs

__all__: list[str] = []

client = TestClient(app)

_SAMPLE_REPORT = AnalysisReport(
    topic="solid-state batteries",
    findings=[],
    coverage_gaps=[],
    latency_ms=LatencyMs(parallel=200, sequential_equivalent=400),
    markdown_report="# Solid-State Batteries\n\nSample report.",
)


def test_health_returns_ok() -> None:
    """GET /health returns 200 with status 'ok'."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_analyze_returns_200_with_report_shape(mock_anthropic_client) -> None:
    """POST /analyze with a valid topic returns 200 and the expected AnalysisReport shape."""
    with patch(
        "market_intelligence.agents.coordinator.run",
        AsyncMock(return_value=_SAMPLE_REPORT),
    ):
        response = client.post("/analyze", json={"topic": "solid-state batteries"})

    assert response.status_code == 200
    data = response.json()
    assert data["topic"] == "solid-state batteries"
    assert "findings" in data
    assert "latency_ms" in data
    assert "markdown_report" in data


def test_analyze_empty_topic_returns_422() -> None:
    """POST /analyze with an empty topic string returns 422 Unprocessable Entity."""
    response = client.post("/analyze", json={"topic": ""})
    assert response.status_code == 422


def test_analyze_missing_topic_returns_422() -> None:
    """POST /analyze with no topic field in the body returns 422 Unprocessable Entity."""
    response = client.post("/analyze", json={})
    assert response.status_code == 422
