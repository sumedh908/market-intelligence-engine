from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from market_intelligence.agents import coordinator
from market_intelligence.config import SUBAGENT_TIMEOUT_SECONDS
from market_intelligence.models import AnalysisReport, Finding, SubagentResult

__all__: list[str] = []


def _ok_result(*findings: Finding) -> SubagentResult:
    return SubagentResult(findings=list(findings))


def _synthesis_mock(report_text: str, findings: list[Finding]) -> AsyncMock:
    return AsyncMock(return_value=(report_text, findings))


@pytest.mark.asyncio
async def test_run_both_subagents_succeed_no_coverage_gaps(
    mock_anthropic_client, sample_findings
) -> None:
    """When both subagents succeed, coverage_gaps should be empty."""
    ws_result = _ok_result(*sample_findings[:1])
    ac_result = _ok_result(*sample_findings[1:])

    with (
        patch("market_intelligence.agents.coordinator.check_env"),
        patch("market_intelligence.agents.web_search.run", AsyncMock(return_value=ws_result)),
        patch("market_intelligence.agents.academic.run", AsyncMock(return_value=ac_result)),
        patch(
            "market_intelligence.agents.synthesis.run",
            _synthesis_mock("# report", sample_findings),
        ),
    ):
        report = await coordinator.run("solid-state batteries")

    assert isinstance(report, AnalysisReport)
    assert report.coverage_gaps == []


@pytest.mark.asyncio
async def test_run_startup_check_env_missing_key_raises(monkeypatch) -> None:
    """coordinator.run() raises RuntimeError when ANTHROPIC_API_KEY is absent."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        await coordinator.run("quantum computing")


@pytest.mark.asyncio
async def test_run_one_subagent_zero_findings_no_gap(mock_anthropic_client) -> None:
    """A subagent returning zero findings but no error does not add a coverage gap."""
    with (
        patch("market_intelligence.agents.coordinator.check_env"),
        patch(
            "market_intelligence.agents.web_search.run", AsyncMock(return_value=SubagentResult())
        ),
        patch("market_intelligence.agents.academic.run", AsyncMock(return_value=SubagentResult())),
        patch(
            "market_intelligence.agents.synthesis.run",
            AsyncMock(return_value=("# report", [])),
        ),
    ):
        report = await coordinator.run("some topic")

    assert report.coverage_gaps == []


@pytest.mark.asyncio
async def test_run_web_search_timeout_adds_coverage_gap(
    mock_anthropic_client, timeout_error_result
) -> None:
    """A web_search timeout error causes a descriptive entry in coverage_gaps."""
    ac_findings = [
        Finding(claim="Paper finding", evidence_excerpt="...", document_name="paper.pdf")
    ]
    ac_result = SubagentResult(findings=ac_findings)

    with (
        patch("market_intelligence.agents.coordinator.check_env"),
        patch(
            "market_intelligence.agents.web_search.run",
            AsyncMock(return_value=timeout_error_result),
        ),
        patch("market_intelligence.agents.academic.run", AsyncMock(return_value=ac_result)),
        patch(
            "market_intelligence.agents.synthesis.run",
            AsyncMock(return_value=("# report", ac_findings)),
        ),
    ):
        report = await coordinator.run("some topic")

    assert report.coverage_gaps == [
        f"Web/news search timed out after {SUBAGENT_TIMEOUT_SECONDS}s — "
        "marketing claim coverage may be incomplete"
    ]
    assert report.findings == ac_findings


@pytest.mark.asyncio
async def test_run_missing_api_key_raises_runtime_error(monkeypatch) -> None:
    """coordinator.run() raises RuntimeError when ANTHROPIC_API_KEY env var is unset."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        await coordinator.run("renewable energy")
