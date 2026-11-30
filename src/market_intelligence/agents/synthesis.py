from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from typing import Any, Final

import anthropic
from anthropic.types import ToolChoiceToolParam, ToolParam

from ..config import MODEL
from ..models import Finding

__all__ = ["run"]

logger = logging.getLogger(__name__)

_TOOL_NAME: Final = "synthesis_result"
_MAX_TOKENS: Final = 8192
_REPORT_SECTIONS: Final = "Hype Claims, Reality Check, Contested Findings, Coverage Gaps"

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
    "Call the synthesis_result tool with your complete output."
)
_TOOL_CHOICE: Final[ToolChoiceToolParam] = {"type": "tool", "name": _TOOL_NAME}


def _fallback(topic: str, findings: list[Finding], reason: str) -> tuple[str, list[Finding]]:
    return f"# {topic}\n\n{reason}\n", findings


def _parse_annotated(raw_findings: list[Mapping[str, Any]]) -> list[Finding]:
    annotated: list[Finding] = []
    for item in raw_findings:
        try:
            annotated.append(Finding(**item))
        except (ValueError, TypeError) as exc:
            logger.warning("synthesis: failed to parse annotated finding: %s", exc)
    return annotated


async def run(topic: str, findings: list[Finding]) -> tuple[str, list[Finding]]:
    """Synthesize findings into a Markdown report plus credibility-annotated findings.

    Falls back to the unannotated findings if the model call or its output is unusable,
    so the pipeline never loses evidence.
    """
    if not findings:
        return f"# {topic}\n\nNo findings available to synthesize.\n", []

    client = anthropic.AsyncAnthropic()
    findings_json = json.dumps([f.model_dump() for f in findings], indent=2)
    try:
        response = await client.messages.create(
            model=MODEL,
            max_tokens=_MAX_TOKENS,
            system=_SYSTEM_PROMPT,
            tools=[_SYNTHESIS_TOOL],
            tool_choice=_TOOL_CHOICE,
            messages=[
                {
                    "role": "user",
                    "content": f"Topic: {topic}\n\nFindings to synthesize:\n{findings_json}",
                }
            ],
        )
    except anthropic.APIError as exc:
        logger.warning("synthesis: API error for topic %r: %s", topic, exc)
        return _fallback(topic, findings, "Synthesis unavailable (API error).")

    tool_block = next(
        (b for b in response.content if b.type == "tool_use" and b.name == _TOOL_NAME), None
    )
    if tool_block is None or not isinstance(tool_block.input, dict):
        logger.warning("synthesis: no %s tool call for topic %r", _TOOL_NAME, topic)
        return _fallback(topic, findings, "Synthesis unavailable.")

    markdown_report = str(tool_block.input.get("markdown_report", ""))
    raw_findings = tool_block.input.get("annotated_findings", [])
    annotated = _parse_annotated(raw_findings if isinstance(raw_findings, list) else [])
    return markdown_report, annotated or findings
