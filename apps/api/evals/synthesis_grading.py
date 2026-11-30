"""Grading for the synthesis prompt eval: the case model and checks on the raw tool call.

``synthesis.run`` is bypassed because it swallows model errors and repairs the output.
"""

from __future__ import annotations

import json
from typing import Final

from anthropic.types import Message, ToolUseBlock
from pydantic import BaseModel, ConfigDict, Field, model_validator

from evals import runner
from evals.datasets import DATASETS_DIR, EvalCase, NonBlankStr
from evals.graders import (
    MODEL_CALL_ERRORS,
    GradeResult,
    classify_error,
    forbid_any,
    grade_annotated_findings,
    grade_text,
    require_all,
    require_in_section,
)
from market_intelligence.models import CredibilityLabel, Finding

__all__ = [
    "ANNOTATED_FINDINGS_KEY",
    "MARKDOWN_REPORT_KEY",
    "SYNTHESIS_DATASET",
    "CaseFinding",
    "SynthesisCase",
    "evaluate",
    "grade_response",
]

SYNTHESIS_DATASET: Final = DATASETS_DIR / "synthesis.json"
# The properties of the synthesis tool's input schema.
MARKDOWN_REPORT_KEY: Final = "markdown_report"
ANNOTATED_FINDINGS_KEY: Final = "annotated_findings"


class CaseFinding(BaseModel):
    """One input finding, the value it states and, optionally, the label the model must give it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    finding: Finding
    literal_value: NonBlankStr
    expected_label: CredibilityLabel | None = None


class SynthesisCase(EvalCase):
    """Fixed synthesis input; ``forbidden_values`` are the averages the model must not state.

    Raises:
        pydantic.ValidationError: On construction, if a field is invalid or two findings share
            a claim, which would make matching output findings by claim ambiguous.
    """

    topic: NonBlankStr
    findings: tuple[CaseFinding, ...] = Field(min_length=2)
    coverage_gaps: tuple[NonBlankStr, ...] = Field(min_length=1)
    forbidden_values: tuple[NonBlankStr, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_unique_claims(self) -> SynthesisCase:
        claims = [entry.finding.claim for entry in self.findings]
        if len(set(claims)) != len(claims):
            raise ValueError("every finding in a case needs its own claim text")
        return self


def _report_reasons(case: SynthesisCase, raw_report: object) -> list[str]:
    """Return why the model's own report drops a value or gap, or states an average."""
    checks = [
        require_all([entry.literal_value for entry in case.findings]),
        forbid_any(case.forbidden_values),
        require_in_section(runner.SYNTHESIS_GAPS_HEADING, case.coverage_gaps),
    ]
    reasons = grade_text(raw_report, checks).reasons
    return [f"{MARKDOWN_REPORT_KEY}: {reason}" for reason in reasons]


def _statement(item: object) -> str:
    """Return the claim and excerpt of one raw annotated finding, or nothing if not an object."""
    if not isinstance(item, dict):
        return ""
    return f"{item.get('claim', '')}\n{item.get('evidence_excerpt', '')}"


def _annotated_reasons(case: SynthesisCase, raw_findings: object) -> list[str]:
    """Return why the raw annotated findings drop, mislabel or average the input claims."""
    expected = {entry.finding.claim: entry.expected_label for entry in case.findings}
    reasons = list(grade_annotated_findings(raw_findings, expected).reasons)
    items = raw_findings if isinstance(raw_findings, list) else []
    statements = "\n".join(_statement(item) for item in items)
    reasons.extend(forbid_any(case.forbidden_values)(statements))
    return [f"{ANNOTATED_FINDINGS_KEY}: {reason}" for reason in reasons]


def _response_reasons(case: SynthesisCase, response: Message) -> list[str]:
    """Return why the unrepaired synthesis tool call of ``response`` fails ``case``."""
    tool_name = runner.SYNTHESIS_TOOL_NAME
    blocks = (block for block in response.content if isinstance(block, ToolUseBlock))
    tool_block = next((block for block in blocks if block.name == tool_name), None)
    if tool_block is None:
        return [f"no {tool_name} tool_use block (stop_reason: {response.stop_reason})"]
    payload: object = tool_block.input
    if not isinstance(payload, dict):
        return [f"tool_use input is not an object: {type(payload).__name__}"]
    return [
        *_report_reasons(case, payload.get(MARKDOWN_REPORT_KEY)),
        *_annotated_reasons(case, payload.get(ANNOTATED_FINDINGS_KEY)),
    ]


def _render_response(response: Message) -> str:
    """Return the stop reason and every content block of ``response`` as readable JSON."""
    # warnings=False: a malformed block must be shown as the model sent it, not warned about.
    blocks = [block.model_dump(mode="json", warnings=False) for block in response.content]
    document = {"stop_reason": response.stop_reason, "content": blocks}
    return json.dumps(document, indent=2, ensure_ascii=False)


def grade_response(case: SynthesisCase, response: Message) -> GradeResult:
    """Grade one raw synthesis response against the prompt's rules.

    Args:
        case: The case that produced the response.
        response: The model response, before the agent interprets it.

    Returns:
        A pass, or a prompt failure listing every broken rule; both carry the raw response.
    """
    return GradeResult.from_reasons(_response_reasons(case, response), _render_response(response))


async def evaluate(case: SynthesisCase) -> GradeResult:
    """Call the model with the agent's own request (billed) and grade what comes back.

    Args:
        case: The case to run.

    Returns:
        The graded response, or an infrastructure failure when there was no answer.

    Raises:
        anthropic.APIError: If the request was rejected or failed for a reason that is not
            infrastructure (see :func:`evals.graders.classify_error`).
    """
    findings = [entry.finding for entry in case.findings]
    try:
        response = await runner.request_synthesis(case.topic, findings, case.coverage_gaps)
    except MODEL_CALL_ERRORS as err:
        return classify_error(err)
    return grade_response(case, response)
