from __future__ import annotations

import asyncio

from ..config import check_env
from ..instrumentation import compute_latency, timed
from ..models import AnalysisReport, Finding
from . import academic, synthesis, web_search

__all__ = ["run"]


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

    for label, result in [("Web search", ws_result), ("Academic/patents", ac_result)]:
        if result.error is not None:
            coverage_gaps.append(
                f"{label} failed ({result.error.failure_type}): {result.error.attempted_query}"
            )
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
