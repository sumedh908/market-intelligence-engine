from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from typing import Final

from ..config import PIPELINE_TIMEOUT_SECONDS, SUBAGENT_TIMEOUT_SECONDS, check_env
from ..instrumentation import MS_PER_SECOND, compute_latency, log_latency, timed
from ..models import AnalysisReport, FailureType, Finding, SubagentError, SubagentResult
from . import academic, synthesis, web_search

__all__ = ["run"]

logger = logging.getLogger(__name__)

_WEB_LABEL: Final = "Web/news search"
_ACADEMIC_LABEL: Final = "Academic/patent search"
_GAP_IMPACT: Final = {
    _WEB_LABEL: "marketing claim coverage may be incomplete",
    _ACADEMIC_LABEL: "peer-reviewed and patent coverage may be incomplete",
}
_FAILURE_PHRASE: Final[dict[FailureType, str]] = {
    "timeout": f"timed out after {SUBAGENT_TIMEOUT_SECONDS}s",
    "api_error": "failed with an API error",
    "parse_error": "returned an unparseable response",
    "network_error": "could not reach the network",
    "rate_limited": "was rate limited",
}
_DEFAULT_FAILURE_PHRASE: Final = "failed unexpectedly"
_DEFAULT_GAP_IMPACT: Final = "coverage may be incomplete"
_NO_PREPRINTS_GAP: Final = (
    "No academic preprints found for this topic — peer-reviewed coverage may be incomplete"
)
_SYNTHESIS_FAILED_GAP: Final = (
    "Synthesis failed — the report below lists the raw findings without credibility analysis"
)
_PIPELINE_TIMEOUT_GAP: Final = (
    "Analysis timed out after {seconds}s — no results were produced; try again or narrow the topic"
)


def _coverage_gap(label: str, error: SubagentError) -> str:
    phrase = _FAILURE_PHRASE.get(error.failure_type, _DEFAULT_FAILURE_PHRASE)
    impact = _GAP_IMPACT.get(label, _DEFAULT_GAP_IMPACT)
    return f"{label} {phrase} — {impact}"


def _crash_result(topic: str, exc: Exception) -> SubagentResult:
    """Convert an unexpected subagent exception into an error result."""
    logger.error("Subagent crashed for %r", topic, exc_info=exc)
    failure: FailureType = "timeout" if isinstance(exc, TimeoutError) else "api_error"
    return SubagentResult(error=SubagentError(failure_type=failure, attempted_query=topic))


async def _guarded_web_search(topic: str) -> SubagentResult:
    try:
        return await web_search.run(topic)
    # Deliberate pipeline boundary: a crashed subagent is recorded as a coverage gap, not raised.
    except Exception as exc:
        return _crash_result(topic, exc)


async def _guarded_academic(topic: str) -> tuple[SubagentResult, list[str]]:
    try:
        return await academic.run_with_gaps(topic)
    # Deliberate pipeline boundary: a crashed subagent is recorded as a coverage gap, not raised.
    except Exception as exc:
        return _crash_result(topic, exc), []


def _usable_findings(result: SubagentResult) -> list[Finding]:
    return result.error.partial_results if result.error is not None else result.findings


def _has_sourced_findings(result: SubagentResult) -> bool:
    """Whether the academic result holds an arXiv preprint (patents carry no source URL)."""
    return any(finding.source_url for finding in result.findings)


def _collect_gaps(
    web_result: SubagentResult, academic_result: SubagentResult, academic_gaps: Sequence[str]
) -> list[str]:
    gaps: list[str] = []
    for label, result in ((_WEB_LABEL, web_result), (_ACADEMIC_LABEL, academic_result)):
        if result.error is not None:
            gaps.append(_coverage_gap(label, result.error))
    if academic_result.error is None and not _has_sourced_findings(academic_result):
        gaps.append(_NO_PREPRINTS_GAP)
    gaps.extend(academic_gaps)
    return gaps


def _fallback_markdown(topic: str, findings: Sequence[Finding], gaps: Sequence[str]) -> str:
    """Minimal report used when synthesis cannot run."""
    lines = [f"# {topic}", ""]
    if findings:
        lines.append("## Findings")
        lines.extend(f"- {finding.claim}" for finding in findings)
        lines.append("")
    lines.append("## Coverage Gaps")
    lines.extend(f"- {gap}" for gap in gaps)
    return "\n".join(lines) + "\n"


async def _synthesize(
    topic: str, findings: list[Finding], gaps: list[str]
) -> tuple[str, list[Finding], list[str]]:
    """Run synthesis; on failure return a raw listing and add a gap instead of raising."""
    try:
        markdown, annotated = await synthesis.run(topic, findings, coverage_gaps=gaps)
    # Deliberate pipeline boundary: a failed synthesis is recorded as a coverage gap, not raised.
    except Exception as exc:
        logger.error("Synthesis failed for %r", topic, exc_info=exc)
        all_gaps = [*gaps, _SYNTHESIS_FAILED_GAP]
        return _fallback_markdown(topic, findings, all_gaps), findings, all_gaps
    return markdown, annotated, gaps


async def _pipeline(topic: str) -> AnalysisReport:
    async with timed() as wall_ms:
        web_result, (academic_result, academic_gaps) = await asyncio.gather(
            _guarded_web_search(topic), _guarded_academic(topic)
        )
    findings = [*_usable_findings(web_result), *_usable_findings(academic_result)]
    gaps = _collect_gaps(web_result, academic_result, academic_gaps)
    markdown, annotated, gaps = await _synthesize(topic, findings, gaps)
    latency = compute_latency(wall_ms[0], [web_result.duration_ms, academic_result.duration_ms])
    log_latency(latency)
    return AnalysisReport(
        topic=topic,
        findings=annotated,
        coverage_gaps=gaps,
        latency_ms=latency,
        markdown_report=markdown,
    )


def _timeout_report(topic: str) -> AnalysisReport:
    gap = _PIPELINE_TIMEOUT_GAP.format(seconds=PIPELINE_TIMEOUT_SECONDS)
    latency = compute_latency(int(PIPELINE_TIMEOUT_SECONDS * MS_PER_SECOND), [])
    log_latency(latency)
    return AnalysisReport(
        topic=topic,
        coverage_gaps=[gap],
        latency_ms=latency,
        markdown_report=_fallback_markdown(topic, [], [gap]),
    )


async def run(topic: str) -> AnalysisReport:
    """Research ``topic`` with all subagents in parallel and synthesize a report.

    Subagent and synthesis failures never propagate: each becomes a coverage gap in the
    report. The whole run is bounded by ``PIPELINE_TIMEOUT_SECONDS``; on expiry a report
    holding only a timeout gap is returned. An INFO line records parallel and
    sequential-equivalent latency.

    Args:
        topic: The technology topic to analyze.

    Returns:
        The assembled report, including any coverage gaps.

    Raises:
        ConfigurationError: If required environment configuration is missing.
    """
    check_env()
    try:
        return await asyncio.wait_for(_pipeline(topic), timeout=PIPELINE_TIMEOUT_SECONDS)
    except TimeoutError:
        logger.error("Pipeline exceeded %ss for %r", PIPELINE_TIMEOUT_SECONDS, topic)
        return _timeout_report(topic)
