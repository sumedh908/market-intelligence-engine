from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Sequence
from typing import Final

import anthropic
from anthropic.types import ToolChoiceToolParam, ToolParam

from ..config import MODEL, SUBAGENT_TIMEOUT_SECONDS
from ..models import Finding
from ._retry import anthropic_retry_info, retry_async

__all__ = ["run"]

logger = logging.getLogger(__name__)

_TOOL_NAME: Final = "synthesis_result"
_MAX_TOKENS: Final = 8192
_REPORT_SECTIONS: Final = "Hype Claims, Reality Check, Contested Findings, Coverage Gaps"
_GAPS_HEADING: Final = "Coverage Gaps"
_GAPS_HEADING_PATTERN: Final = re.compile(
    rf"^#{{1,6}}[ \t]*{_GAPS_HEADING}[ \t]*$", re.IGNORECASE | re.MULTILINE
)
_ANY_HEADING_PATTERN: Final = re.compile(r"^#{1,6}[ \t]", re.MULTILINE)

_SYNTHESIS_TOOL: Final[ToolParam] = {
    "name": _TOOL_NAME,
    "description": "Return the synthesized market intelligence report with conflict analysis.",
    "input_schema": {
        "type": "object",
        "properties": {
            "markdown_report": {
                "type": "string",
                "description": f"Full Markdown report with sections: {_REPORT_SECTIONS}.",
            },
            "annotated_findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {"type": "string"},
                        "evidence_excerpt": {"type": "string"},
                        "source_url": {"type": "string"},
                        "document_name": {"type": "string"},
                        "publication_date": {"type": "string"},
                        "credibility_label": {
                            "type": "string",
                            "enum": ["established", "contested", "unverified"],
                        },
                    },
                    "required": ["claim", "evidence_excerpt", "credibility_label"],
                },
            },
        },
        "required": ["markdown_report", "annotated_findings"],
    },
}


_SYSTEM_PROMPT: Final = (
    "You are a senior market intelligence analyst. Synthesize the provided research findings "
    "into a structured report. Rules:\n"
    "1. Surface conflicting claims explicitly. You must never combine, average or reconcile "
    "statistics from different sources; quote each literal value with its own source.\n"
    "2. When sources conflict on the same claim, label every one of them 'contested'.\n"
    "3. Classify each finding's credibility from source quality and corroboration.\n"
    f"4. Render a Markdown report with sections: {_REPORT_SECTIONS}.\n"
    "5. Every provided finding must appear in the report; never drop one as a duplicate.\n"
    f"6. List every provided coverage gap verbatim under the {_GAPS_HEADING} section.\n"
    "Call the synthesis_result tool with your complete output."
)
_TOOL_CHOICE: Final[ToolChoiceToolParam] = {"type": "tool", "name": _TOOL_NAME}


def _with_coverage_gaps(markdown: str, gaps: Sequence[str]) -> str:
    """Ensure every gap appears in the report's Coverage Gaps section, adding it if missing."""
    missing = [gap for gap in gaps if gap not in markdown]
    if not missing:
        return markdown
    bullets = "\n".join(f"- {gap}" for gap in missing)
    heading = _GAPS_HEADING_PATTERN.search(markdown)
    if heading is None:
        return f"{markdown.rstrip()}\n\n## {_GAPS_HEADING}\n{bullets}\n"
    following = _ANY_HEADING_PATTERN.search(markdown, heading.end())
    end = following.start() if following else len(markdown)
    rest = markdown[end:]
    return f"{markdown[:end].rstrip()}\n{bullets}\n" + (f"\n{rest}" if rest else "")


def _fallback(
    topic: str, findings: list[Finding], gaps: Sequence[str], reason: str
) -> tuple[str, list[Finding]]:
    """Stub report plus the unannotated findings, with the synthesis failure listed as a gap."""
    synthesis_gap = f"Synthesis {reason} — findings are not analysed for conflicts"
    stub = f"# {topic}\n\nSynthesis unavailable ({reason}).\n"
    return _with_coverage_gaps(stub, [synthesis_gap, *gaps]), findings


def _failure_reason(exc: Exception) -> str:
    if isinstance(exc, TimeoutError | anthropic.APITimeoutError):
        return f"timed out after {SUBAGENT_TIMEOUT_SECONDS}s"
    if isinstance(exc, anthropic.RateLimitError):
        return "was rate limited"
    if isinstance(exc, anthropic.APIConnectionError):
        return "failed with a network error"
    return "failed with an API error"


def _parse_annotated(raw_findings: Sequence[object]) -> list[Finding]:
    """Validate annotated findings one by one, skipping malformed items."""
    annotated: list[Finding] = []
    for item in raw_findings:
        try:
            annotated.append(Finding.model_validate(item))
        except ValueError as exc:
            logger.warning("synthesis: skipped malformed annotated finding: %s", exc)
    return annotated


def _timeout_seconds() -> float:
    """Read the subagent timeout at call time so it can be overridden after import."""
    return float(SUBAGENT_TIMEOUT_SECONDS)


def _build_user_content(topic: str, findings: Sequence[Finding], gaps: Sequence[str]) -> str:
    """Render the user message: the topic, the findings as JSON, and any coverage gaps."""
    findings_json = json.dumps([finding.model_dump() for finding in findings], indent=2)
    content = f"Topic: {topic}\n\nFindings to synthesize:\n{findings_json}"
    if gaps:
        content += "\n\nCoverage gaps to report:\n" + "\n".join(f"- {gap}" for gap in gaps)
    return content


async def _create(
    client: anthropic.AsyncAnthropic, topic: str, findings: list[Finding], gaps: Sequence[str]
) -> anthropic.types.Message:
    content = _build_user_content(topic, findings, gaps)
    timeout = _timeout_seconds()
    return await asyncio.wait_for(
        retry_async(
            lambda: client.messages.create(
                model=MODEL,
                max_tokens=_MAX_TOKENS,
                system=_SYSTEM_PROMPT,
                tools=[_SYNTHESIS_TOOL],
                tool_choice=_TOOL_CHOICE,
                messages=[{"role": "user", "content": content}],
            ),
            anthropic_retry_info,
            timeout_seconds=timeout,
        ),
        timeout=timeout,
    )


def _interpret(
    topic: str, findings: list[Finding], gaps: Sequence[str], response: anthropic.types.Message
) -> tuple[str, list[Finding]]:
    """Read the tool call; any unusable shape falls back to the stub and input findings."""
    tool_block = next(
        (
            block
            for block in response.content
            if block.type == "tool_use" and block.name == _TOOL_NAME
        ),
        None,
    )
    if tool_block is None or not isinstance(tool_block.input, dict):
        logger.warning("synthesis: no %s tool call for topic %r", _TOOL_NAME, topic)
        return _fallback(topic, findings, gaps, "returned no usable result")
    markdown = tool_block.input.get("markdown_report")
    raw_findings = tool_block.input.get("annotated_findings")
    if not isinstance(markdown, str) or not markdown.strip() or not isinstance(raw_findings, list):
        logger.warning("synthesis: malformed %s payload for topic %r", _TOOL_NAME, topic)
        return _fallback(topic, findings, gaps, "returned a malformed result")
    return _with_coverage_gaps(markdown, gaps), _parse_annotated(raw_findings) or findings


async def run(
    topic: str, findings: list[Finding], coverage_gaps: Sequence[str] = ()
) -> tuple[str, list[Finding]]:
    """Synthesize findings into a Markdown report plus credibility-annotated findings.

    Args:
        topic: The researched topic, used as the report title.
        findings: Evidence gathered by the subagents.
        coverage_gaps: Messages about sources that failed or were skipped; each is rendered
            in the report's "Coverage Gaps" section. Omit when there are none.

    Returns:
        ``(markdown_report, annotated_findings)``. Never raises for model failures: on a
        timeout (``SUBAGENT_TIMEOUT_SECONDS``), connection or rate-limit error, or an unusable
        response, it returns a stub report listing the failure as a gap, with the input
        findings unannotated, so the pipeline never loses evidence.
    """
    if not findings:
        stub = f"# {topic}\n\nNo findings available to synthesize.\n"
        return _with_coverage_gaps(stub, coverage_gaps), []

    # max_retries=0: the shared retry policy owns retrying, so the SDK must not add its own.
    async with anthropic.AsyncAnthropic(max_retries=0) as client:
        try:
            response = await _create(client, topic, findings, coverage_gaps)
        except (TimeoutError, anthropic.APIError) as exc:
            logger.warning("synthesis: %s for topic %r: %s", type(exc).__name__, topic, exc)
            return _fallback(topic, findings, coverage_gaps, _failure_reason(exc))
    return _interpret(topic, findings, coverage_gaps, response)
