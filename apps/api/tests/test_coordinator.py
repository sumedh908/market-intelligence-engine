from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from unittest.mock import AsyncMock, patch

import pytest

from market_intelligence.agents import coordinator
from market_intelligence.config import SUBAGENT_TIMEOUT_SECONDS, ConfigurationError
from market_intelligence.models import (
    AnalysisReport,
    FailureType,
    Finding,
    SubagentError,
    SubagentResult,
)

__all__: list[str] = []

_TOPIC = "solid-state batteries"
_WEB_PREFIX = "Web/news search"
_ACADEMIC_PREFIX = "Academic/patent search"
_NO_PREPRINTS = "No academic preprints found"
_INSTRUMENTATION_LOGGER = "market_intelligence.instrumentation"
_COORDINATOR_LOGGER = "market_intelligence.agents.coordinator"
_WEB_MS = 120
_ACADEMIC_MS = 80
_HANG_SECONDS = 30
_SHORT_DEADLINE_SECONDS = 0.05

_AcademicOutcome = tuple[SubagentResult, list[str]]


def _preprint() -> Finding:
    return Finding(
        claim="Paper finding",
        evidence_excerpt="...",
        document_name="paper",
        source_url="https://arxiv.org/abs/1",
    )


def _patent() -> Finding:
    return Finding(claim="Patent finding", evidence_excerpt="...", document_name="patent")


def _failed(failure_type: FailureType, *partial: Finding) -> SubagentResult:
    error = SubagentError(
        failure_type=failure_type, attempted_query=_TOPIC, partial_results=list(partial)
    )
    return SubagentResult(error=error)


def _echo_synthesis() -> AsyncMock:
    """Synthesis double that returns the findings it receives unchanged."""

    async def _echo(
        topic: str, findings: list[Finding], coverage_gaps: list[str] | None = None
    ) -> tuple[str, list[Finding]]:
        return "# report", findings

    return AsyncMock(side_effect=_echo)


def _mock_for(outcome: SubagentResult | _AcademicOutcome | Exception) -> AsyncMock:
    if isinstance(outcome, Exception):
        return AsyncMock(side_effect=outcome)
    return AsyncMock(return_value=outcome)


@contextmanager
def _patched_agents(
    web: AsyncMock, academic: AsyncMock, synthesis: AsyncMock | None = None
) -> Iterator[None]:
    """Patch check_env and the three agents at their module boundary."""
    with ExitStack() as stack:
        stack.enter_context(patch("market_intelligence.agents.coordinator.check_env"))
        stack.enter_context(patch("market_intelligence.agents.web_search.run", web))
        stack.enter_context(patch("market_intelligence.agents.academic.run_with_gaps", academic))
        stack.enter_context(
            patch("market_intelligence.agents.synthesis.run", synthesis or _echo_synthesis())
        )
        yield


async def _run_with(
    web: SubagentResult | Exception,
    academic: _AcademicOutcome | Exception,
    synthesis: AsyncMock | None = None,
) -> AnalysisReport:
    with _patched_agents(_mock_for(web), _mock_for(academic), synthesis):
        return await coordinator.run(_TOPIC)


@pytest.mark.asyncio
async def test_run_both_subagents_succeed_reports_findings_latency_and_log(
    sample_findings: list[Finding], caplog: pytest.LogCaptureFixture
) -> None:
    """Happy path: findings, no gaps, latency fields and an INFO latency log line."""
    web = SubagentResult(findings=sample_findings[:1], duration_ms=_WEB_MS)
    academic = SubagentResult(findings=[_preprint()], duration_ms=_ACADEMIC_MS)

    with caplog.at_level(logging.INFO, logger=_INSTRUMENTATION_LOGGER):
        report = await _run_with(web, (academic, []))

    assert isinstance(report, AnalysisReport)
    assert report.findings == [*sample_findings[:1], _preprint()]
    assert report.coverage_gaps == []
    assert report.latency_ms.sequential_equivalent == _WEB_MS + _ACADEMIC_MS
    records = [r for r in caplog.records if r.name == _INSTRUMENTATION_LOGGER]
    assert len(records) == 1
    assert records[0].levelno == logging.INFO
    assert "parallel=" in records[0].getMessage()
    assert f"sequential_equivalent={_WEB_MS + _ACADEMIC_MS}ms" in records[0].getMessage()


@pytest.mark.asyncio
async def test_run_arxiv_zero_results_adds_no_preprints_gap(
    sample_findings: list[Finding],
) -> None:
    """AE6: an academic search that succeeds with zero results is reported as a gap."""
    report = await _run_with(SubagentResult(findings=sample_findings[:1]), (SubagentResult(), []))

    assert report.coverage_gaps == [
        f"{_NO_PREPRINTS} for this topic — peer-reviewed coverage may be incomplete"
    ]


@pytest.mark.asyncio
async def test_run_patents_only_academic_result_still_reports_no_preprints() -> None:
    """Patent findings do not count as preprints."""
    report = await _run_with(SubagentResult(), (SubagentResult(findings=[_patent()]), []))

    assert any(gap.startswith(_NO_PREPRINTS) for gap in report.coverage_gaps)


@pytest.mark.asyncio
async def test_run_academic_partial_results_are_synthesized() -> None:
    """When academic fails with partial results, those findings still reach synthesis."""
    synthesis = _echo_synthesis()

    report = await _run_with(SubagentResult(), (_failed("timeout", _patent()), []), synthesis)

    assert report.findings == [_patent()]
    assert synthesis.await_args is not None
    assert synthesis.await_args.args[1] == [_patent()]
    assert len(report.coverage_gaps) == 1
    assert report.coverage_gaps[0].startswith(_ACADEMIC_PREFIX)


@pytest.mark.asyncio
async def test_run_passes_academic_and_failure_gaps_to_synthesis() -> None:
    """Academic soft gaps and coordinator failure gaps are merged into synthesis input."""
    synthesis = _echo_synthesis()
    patents_gap = "Patent search unavailable"

    report = await _run_with(
        _failed("api_error"), (SubagentResult(findings=[_preprint()]), [patents_gap]), synthesis
    )

    assert synthesis.await_args is not None
    passed = synthesis.await_args.kwargs["coverage_gaps"]
    assert passed == report.coverage_gaps
    assert passed[0].startswith(_WEB_PREFIX)
    assert passed[-1] == patents_gap


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure_type", "phrase"),
    [
        ("timeout", f"timed out after {SUBAGENT_TIMEOUT_SECONDS}s"),
        ("api_error", "failed with an API error"),
        ("parse_error", "returned an unparseable response"),
        ("network_error", "could not reach the network"),
        ("rate_limited", "was rate limited"),
    ],
)
async def test_run_web_failure_gap_uses_phrase_for_failure_type(
    failure_type: FailureType, phrase: str
) -> None:
    """Every FailureType yields a gap with its own descriptive phrase."""
    report = await _run_with(_failed(failure_type), (SubagentResult(findings=[_preprint()]), []))

    assert report.coverage_gaps == [
        f"{_WEB_PREFIX} {phrase} — marketing claim coverage may be incomplete"
    ]


@pytest.mark.asyncio
async def test_run_unexpected_web_exception_becomes_gap() -> None:
    """An exception escaping a subagent is captured as a gap, not propagated."""
    report = await _run_with(RuntimeError("boom"), (SubagentResult(findings=[_preprint()]), []))

    assert isinstance(report, AnalysisReport)
    assert report.coverage_gaps == [
        f"{_WEB_PREFIX} failed with an API error — marketing claim coverage may be incomplete"
    ]


@pytest.mark.asyncio
async def test_run_unexpected_timeout_exception_is_reported_as_timeout() -> None:
    """A raw TimeoutError from a subagent maps to the timeout phrase."""
    report = await _run_with(TimeoutError(), (SubagentResult(findings=[_preprint()]), []))

    assert report.coverage_gaps[0].startswith(f"{_WEB_PREFIX} timed out after")


@pytest.mark.asyncio
async def test_run_both_subagents_raise_still_returns_report_with_both_gaps() -> None:
    """Both subagents crashing still yields a report listing each gap."""
    report = await _run_with(RuntimeError("web"), ValueError("academic"))

    assert isinstance(report, AnalysisReport)
    assert report.findings == []
    assert len(report.coverage_gaps) == 2
    assert report.coverage_gaps[0].startswith(_WEB_PREFIX)
    assert report.coverage_gaps[1].startswith(_ACADEMIC_PREFIX)


@pytest.mark.asyncio
async def test_run_both_subagents_return_errors_lists_each_gap() -> None:
    """Both subagents failing with distinct types lists the right phrase for each."""
    report = await _run_with(_failed("rate_limited"), (_failed("network_error"), []))

    assert report.coverage_gaps == [
        f"{_WEB_PREFIX} was rate limited — marketing claim coverage may be incomplete",
        f"{_ACADEMIC_PREFIX} could not reach the network — "
        "peer-reviewed and patent coverage may be incomplete",
    ]


@pytest.mark.asyncio
async def test_run_synthesis_exception_returns_fallback_report() -> None:
    """A synthesis crash yields a raw-findings report with an extra gap."""
    synthesis = AsyncMock(side_effect=RuntimeError("synthesis down"))

    report = await _run_with(
        SubagentResult(findings=[_patent()]),
        (SubagentResult(findings=[_preprint()]), []),
        synthesis,
    )

    assert report.findings == [_patent(), _preprint()]
    assert report.coverage_gaps[-1].startswith("Synthesis failed")
    assert "Patent finding" in report.markdown_report


@pytest.mark.asyncio
async def test_run_pipeline_deadline_exceeded_returns_timeout_gap() -> None:
    """When the overall deadline expires, the report carries a timeout gap."""

    async def _hang(topic: str) -> SubagentResult:
        await asyncio.sleep(_HANG_SECONDS)
        return SubagentResult()

    web = AsyncMock(side_effect=_hang)
    academic = _mock_for((SubagentResult(), []))
    with (
        _patched_agents(web, academic),
        patch.object(coordinator, "PIPELINE_TIMEOUT_SECONDS", _SHORT_DEADLINE_SECONDS),
    ):
        report = await coordinator.run(_TOPIC)

    assert len(report.coverage_gaps) == 1
    assert report.coverage_gaps[0].startswith("Analysis timed out after")
    assert report.findings == []


@pytest.mark.asyncio
async def test_run_missing_api_key_raises_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """coordinator.run() raises ConfigurationError when ANTHROPIC_API_KEY is absent."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    with pytest.raises(ConfigurationError, match="ANTHROPIC_API_KEY"):
        await coordinator.run(_TOPIC)


def _has_traceback_for(caplog: pytest.LogCaptureFixture, exc_type: type[BaseException]) -> bool:
    return any(
        record.exc_info is not None and record.exc_info[0] is exc_type for record in caplog.records
    )


@pytest.mark.asyncio
async def test_run_crashed_web_subagent_logs_traceback(caplog: pytest.LogCaptureFixture) -> None:
    """A subagent crash is logged at ERROR with its traceback so the cause is diagnosable."""
    with caplog.at_level(logging.ERROR, logger=_COORDINATOR_LOGGER):
        await _run_with(RuntimeError("boom"), (SubagentResult(findings=[_preprint()]), []))

    assert _has_traceback_for(caplog, RuntimeError)


@pytest.mark.asyncio
async def test_run_crashed_academic_subagent_logs_traceback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The academic boundary also logs the traceback of an unexpected exception."""
    with caplog.at_level(logging.ERROR, logger=_COORDINATOR_LOGGER):
        await _run_with(SubagentResult(findings=[_patent()]), KeyError("academic"))

    assert _has_traceback_for(caplog, KeyError)


@pytest.mark.asyncio
async def test_run_synthesis_exception_logs_traceback(caplog: pytest.LogCaptureFixture) -> None:
    """A synthesis crash is logged at ERROR with its traceback before the fallback is used."""
    synthesis = AsyncMock(side_effect=RuntimeError("synthesis down"))

    with caplog.at_level(logging.ERROR, logger=_COORDINATOR_LOGGER):
        await _run_with(
            SubagentResult(findings=[_patent()]),
            (SubagentResult(findings=[_preprint()]), []),
            synthesis,
        )

    assert _has_traceback_for(caplog, RuntimeError)
