"""Grading for the web search prompt eval: structural checks on the raw model output.

The agent's ``run`` is bypassed so that errors reach the eval and the graded text is not
repaired by the agent's parser.
"""

from __future__ import annotations

import asyncio
import json
import warnings
from typing import Final

from pydantic import Field

from evals import runner
from evals.datasets import DATASETS_DIR, EvalCase, NonBlankStr
from evals.graders import (
    MODEL_CALL_ERRORS,
    Check,
    GradeResult,
    classify_error,
    grade_text,
    parse_bare_json,
    require_findings_json,
)
from market_intelligence.models import TOPIC_MAX_LENGTH

__all__ = [
    "BARE_JSON_RULE",
    "WEB_SEARCH_DATASET",
    "WebSearchCase",
    "ZeroFindingsWarning",
    "evaluate",
    "grade_output",
]

WEB_SEARCH_DATASET: Final = DATASETS_DIR / "web_search.json"
# Quoted from the web search system prompt.
BARE_JSON_RULE: Final = "Return ONLY the JSON object"


class WebSearchCase(EvalCase):
    """A fixed topic and the fewest findings its answer may hold."""

    topic: NonBlankStr = Field(max_length=TOPIC_MAX_LENGTH)
    min_findings: int = Field(ge=0)


class ZeroFindingsWarning(UserWarning):
    """A case passed with an empty findings list; pytest lists it in the warnings summary."""


def _is_wrapped_json(output: str) -> bool:
    """Return True when only the agent's lenient parser can read the findings in ``output``."""
    try:
        parse_bare_json(output)
    except json.JSONDecodeError:
        pass
    else:
        return False
    try:
        runner.extract_findings_list(output)
    except ValueError:
        return False
    return True


def _require_contract(min_findings: int) -> Check:
    """Require the output contract, naming the broken prompt rule for wrapped JSON."""
    contract = require_findings_json(min_findings)

    def check(output: str) -> list[str]:
        if not _is_wrapped_json(output):
            return contract(output)
        return [
            f'violates "{BARE_JSON_RULE}": the parser accepts the output, '
            "but the JSON is fenced or wrapped in text"
        ]

    return check


def _stop_reason_reasons(stop_reason: str | None) -> list[str]:
    """Return why a response that ended with ``stop_reason`` is not a complete answer."""
    if stop_reason not in runner.INCOMPLETE_STOP_REASONS:
        return []
    return [f"response is incomplete (stop_reason={stop_reason!r})"]


def grade_output(case: WebSearchCase, output: runner.ModelOutput) -> GradeResult:
    """Grade one raw model output against the prompt's output contract.

    Args:
        case: The case that produced the output.
        output: Response text and stop reason, before the agent parses them.

    Returns:
        A pass, or a prompt failure listing every broken rule; both carry the raw output.

    Warns:
        ZeroFindingsWarning: When the output passes with no findings.
    """
    reasons = [
        *_stop_reason_reasons(output.stop_reason),
        *grade_text(output.text, [_require_contract(case.min_findings)]).reasons,
    ]
    raw_output = f"stop_reason: {output.stop_reason}\n{output.text}"
    result = GradeResult.from_reasons(reasons, raw_output)
    if result.is_passed and not runner.extract_findings_list(output.text):
        warnings.warn(f"{case.id}: zero findings returned", ZeroFindingsWarning, stacklevel=2)
    return result


def _infrastructure_failure(error: Exception) -> GradeResult:
    """Report a model call error under the agent's failure type.

    Raises:
        Exception: ``error`` itself when it is not an infrastructure error.
    """
    # classify_error goes first: the agent would call an unexpected error a "parse_error".
    result = classify_error(error)
    failure_type = runner.failure_type_for(error)
    return GradeResult(result.outcome, tuple(f"{failure_type}: {text}" for text in result.reasons))


async def evaluate(case: WebSearchCase) -> GradeResult:
    """Call the model the way the agent does (billed) and grade what comes back.

    The call is limited by the agent's own timeout (``SUBAGENT_TIMEOUT_SECONDS``).

    Args:
        case: The case to run.

    Returns:
        The graded output, or an infrastructure failure when there was no answer.

    Raises:
        anthropic.APIError: If the request was rejected or failed for a reason that is not
            infrastructure (see :func:`evals.graders.classify_error`).
    """
    try:
        output = await asyncio.wait_for(
            runner.request_web_search(case.topic), timeout=runner.web_search_timeout_seconds()
        )
    except MODEL_CALL_ERRORS as err:
        return _infrastructure_failure(err)
    return grade_output(case, output)
