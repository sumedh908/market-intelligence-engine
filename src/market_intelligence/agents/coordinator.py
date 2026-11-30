from __future__ import annotations

import asyncio
from typing import Final

from ..config import SUBAGENT_TIMEOUT_SECONDS, check_env
from ..instrumentation import compute_latency, timed
from ..models import AnalysisReport, FailureType, Finding, SubagentError
from . import academic, synthesis, web_search

__all__ = ["run"]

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
}


def _coverage_gap(label: str, error: SubagentError) -> str:
    phrase = _FAILURE_PHRASE[error.failure_type]
    return f"{label} {phrase} \u2014 {_GAP_IMPACT[label]}"


async def run(topic: str) -> AnalysisReport:
    check_env()

    async with timed() as wall_ms:
        ws_result, ac_result = await asyncio.gather(
            web_search.run(topic),
            academic.run(topic),
        )

    coverage_gaps: list[str] = []
    all_findings: list[Finding] = []
    individual_durations: list[int] = []

    for label, result in [(_WEB_LABEL, ws_result), (_ACADEMIC_LABEL, ac_result)]:
        if result.error is not None:
            coverage_gaps.append(_coverage_gap(label, result.error))
            all_findings.extend(result.error.partial_results)
        else:
            all_findings.extend(result.findings)
        individual_durations.append(result.duration_ms)

    markdown_report, annotated_findings = await synthesis.run(topic, all_findings)

    return AnalysisReport(
        topic=topic,
        findings=annotated_findings,
        coverage_gaps=coverage_gaps,
        latency_ms=compute_latency(wall_ms[0], individual_durations),
        markdown_report=markdown_report,
    )
