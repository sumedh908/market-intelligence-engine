from __future__ import annotations

import json
import logging

import anthropic

from ..config import MODEL
from ..models import Finding

__all__ = ["run"]

logger = logging.getLogger(__name__)

_SYNTHESIS_TOOL = {
    "name": "synthesis_result",
    "description": "Return the synthesized market intelligence report with conflict analysis.",
    "input_schema": {
        "type": "object",
        "properties": {
            "markdown_report": {
                "type": "string",
                "description": (
                    "Full Markdown report with sections: Executive Summary, Key Findings, "
                    "Conflicts & Contested Claims, Coverage Gaps."
                ),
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

_SYSTEM_PROMPT = (
    "You are a senior market intelligence analyst. Synthesize the provided research findings into "
    "a structured report. Rules:\n"
    "1. Detect and explicitly surface conflicting claims — never average or silently drop minority views.\n"
    "2. Classify each finding's credibility based on source quality and corroboration.\n"
    "3. Render a Markdown report with sections: Executive Summary, Key Findings, "
    "Conflicts & Contested Claims, Coverage Gaps.\n"
    "4. Every provided finding must appear in the report — no silent omissions.\n"
    "Call the synthesis_result tool with your complete output."
)


async def run(topic: str, findings: list[Finding]) -> tuple[str, list[Finding]]:
    if not findings:
        return f"# {topic}\n\nNo findings available to synthesize.\n", []

    client = anthropic.AsyncAnthropic()
    findings_json = json.dumps([f.model_dump() for f in findings], indent=2)
    user_message = f"Topic: {topic}\n\nFindings to synthesize:\n{findings_json}"

    response = await client.messages.create(
        model=MODEL,
        max_tokens=8192,
        system=_SYSTEM_PROMPT,
        tools=[_SYNTHESIS_TOOL],
        tool_choice={"type": "tool", "name": "synthesis_result"},
        messages=[{"role": "user", "content": user_message}],
    )

    tool_block = next(
        (
            block
            for block in response.content
            if block.type == "tool_use" and block.name == "synthesis_result"
        ),
        None,
    )

    if tool_block is None:
        logger.warning("synthesis: no synthesis_result tool call in response for topic %r", topic)
        return f"# {topic}\n\nSynthesis unavailable.\n", findings

    raw = tool_block.input
    markdown_report: str = raw.get("markdown_report", "")
    raw_findings: list[dict] = raw.get("annotated_findings", [])  # type: ignore[assignment]

    annotated: list[Finding] = []
    for item in raw_findings:
        try:
            annotated.append(Finding(**item))
        except (ValueError, TypeError) as exc:
            logger.warning("synthesis: failed to parse annotated finding: %s", exc)

    if not annotated:
        annotated = findings

    return markdown_report, annotated
