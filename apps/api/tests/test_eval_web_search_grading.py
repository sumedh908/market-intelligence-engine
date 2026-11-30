"""Offline tests of the web search eval grading: hand-built outputs, SDK mocked."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from http import HTTPStatus
from typing import Final
from unittest.mock import AsyncMock, MagicMock

import anthropic
import pytest
from anthropic.types import Message, TextBlock
from pydantic import ValidationError
from pytest_mock import MockerFixture

from evals import runner
from evals.datasets import load_cases
from evals.graders import (
    FINDINGS_KEY,
    PROMPT_FINDING_KEYS,
    UNKNOWN_DATE,
    GradeResult,
    Outcome,
)
from evals.web_search_grading import (
    BARE_JSON_RULE,
    WEB_SEARCH_DATASET,
    WebSearchCase,
    ZeroFindingsWarning,
    evaluate,
    grade_output,
)
from market_intelligence.agents import web_search
from market_intelligence.models import TOPIC_MAX_LENGTH

__all__: list[str] = []

_StatusErrorFactory = Callable[[type[anthropic.APIStatusError], int], anthropic.APIStatusError]

_PLANNED_TOPIC_COUNT: Final = 3
_SHORT_TIMEOUT_SECONDS: Final = 0.01
# Fails a test fast if the eval ignores the agent's timeout setting.
_GUARD_TIMEOUT_SECONDS: Final = 5.0
_EMPTY_TEXT: Final = json.dumps({"findings": []})


@pytest.fixture()
def valid_text(raw_web_finding: dict[str, object]) -> str:
    return json.dumps({"findings": [raw_web_finding]})


def _case(min_findings: int = 1) -> WebSearchCase:
    return WebSearchCase(id="hand-built", topic="batteries", min_findings=min_findings)


def _output(text: str, stop_reason: str = "end_turn") -> runner.ModelOutput:
    return runner.ModelOutput(text=text, stop_reason=stop_reason)


def _message(text: str) -> Message:
    return Message.model_construct(
        content=[TextBlock(type="text", text=text)], stop_reason="end_turn"
    )


@pytest.mark.parametrize(
    "quoted",
    [BARE_JSON_RULE, UNKNOWN_DATE, *(f'"{key}"' for key in (FINDINGS_KEY, *PROMPT_FINDING_KEYS))],
)
def test_web_search_system_prompt_states_what_the_graders_check(quoted: str) -> None:
    assert quoted in runner.WEB_SEARCH_SYSTEM_PROMPT


def test_web_search_dataset_holds_the_planned_number_of_topics() -> None:
    assert len(load_cases(WEB_SEARCH_DATASET, WebSearchCase)) == _PLANNED_TOPIC_COUNT


@pytest.mark.parametrize("topic", ["", "   ", "x" * (TOPIC_MAX_LENGTH + 1)])
def test_web_search_case_blank_or_long_topic_is_rejected(topic: str) -> None:
    with pytest.raises(ValidationError, match="topic"):
        WebSearchCase(id="bad", topic=topic, min_findings=0)


def test_grade_output_compliant_output_passes(valid_text: str) -> None:
    result = grade_output(_case(), _output(valid_text))

    assert result.reasons == ()
    assert result.outcome is Outcome.PASSED


def test_grade_output_zero_findings_on_niche_topic_passes_and_is_reported() -> None:
    with pytest.warns(ZeroFindingsWarning, match="hand-built: zero findings returned"):
        result = grade_output(_case(min_findings=0), _output(_EMPTY_TEXT))

    assert result.outcome is Outcome.PASSED


def test_grade_output_zero_findings_below_minimum_fails() -> None:
    result = grade_output(_case(), _output(_EMPTY_TEXT))

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert result.reasons == ("expected at least 1 finding(s), got 0",)


@pytest.mark.parametrize(
    ("override", "expected_reason"),
    [
        ({"source_url": None, "document_name": "paper.pdf"}, "has no source_url"),
        ({"credibility_label": "proven"}, "credibility_label"),
    ],
    ids=["no-source-url", "unknown-label"],
)
def test_grade_output_broken_finding_fails(
    raw_web_finding: dict[str, object], override: dict[str, object], expected_reason: str
) -> None:
    text = json.dumps({"findings": [{**raw_web_finding, **override}]})

    result = grade_output(_case(), _output(text))

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert expected_reason in result.reasons[0]


@pytest.mark.parametrize(
    "template",
    ["```json\n{}\n```", "Here is what I found:\n{}\nHope this helps."],
    ids=["fenced", "prose-wrapped"],
)
def test_grade_output_wrapped_json_reports_the_bare_json_rule_once(
    valid_text: str, template: str
) -> None:
    text = template.format(valid_text)

    result = grade_output(_case(), _output(text))

    assert len(runner.extract_findings_list(text)) == 1
    assert result.outcome is Outcome.PROMPT_FAILURE
    assert len(result.reasons) == 1
    assert result.reasons[0].startswith(f'violates "{BARE_JSON_RULE}"')


@pytest.mark.parametrize("stop_reason", runner.INCOMPLETE_STOP_REASONS)
@pytest.mark.parametrize("kept_share", [0.5, 1.0, 0.0], ids=["truncated", "complete", "empty"])
def test_grade_output_incomplete_response_fails_with_stop_reason(
    valid_text: str, kept_share: float, stop_reason: str
) -> None:
    text = valid_text[: int(len(valid_text) * kept_share)]

    result = grade_output(_case(), _output(text, stop_reason))

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert result.reasons[0] == f"response is incomplete (stop_reason={stop_reason!r})"


def test_grade_output_truncated_text_reports_invalid_json(valid_text: str) -> None:
    truncated = valid_text[: len(valid_text) // 2]

    result = grade_output(_case(), _output(truncated, "max_tokens"))

    assert len(result.reasons) == 2
    assert result.reasons[1].startswith("output is not bare JSON")


def test_grade_output_empty_text_fails() -> None:
    result = grade_output(_case(min_findings=0), _output(""))

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert result.reasons == ("model output is empty or not text",)


def test_grade_output_failure_description_holds_the_whole_raw_output() -> None:
    text = "No findings. " * 5_000 + "end of answer"

    result = grade_output(_case(), _output(text))

    assert result.describe().endswith(f"stop_reason: end_turn\n{text}")


async def test_evaluate_compliant_response_passes(
    mock_anthropic_client: MagicMock, valid_text: str
) -> None:
    create = AsyncMock(return_value=_message(valid_text))
    mock_anthropic_client.return_value.messages.create = create

    result = await evaluate(_case())

    assert result == GradeResult(Outcome.PASSED, raw_output=result.raw_output)
    create.assert_awaited_once()


async def test_evaluate_call_slower_than_agent_timeout_is_infrastructure_failure(
    mock_anthropic_client: MagicMock, mocker: MockerFixture
) -> None:
    async def never_answers(**request: object) -> Message:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    mocker.patch.object(web_search, "SUBAGENT_TIMEOUT_SECONDS", _SHORT_TIMEOUT_SECONDS)
    mock_anthropic_client.return_value.messages.create = never_answers

    result = await asyncio.wait_for(evaluate(_case()), timeout=_GUARD_TIMEOUT_SECONDS)

    assert result == GradeResult(Outcome.INFRASTRUCTURE_FAILURE, ("timeout: TimeoutError",))


@pytest.mark.parametrize(
    ("error_type", "status", "failure_type"),
    [
        (anthropic.RateLimitError, HTTPStatus.TOO_MANY_REQUESTS, "rate_limited"),
        (anthropic.InternalServerError, HTTPStatus.INTERNAL_SERVER_ERROR, "api_error"),
        (anthropic.AuthenticationError, HTTPStatus.UNAUTHORIZED, "api_error"),
    ],
)
async def test_evaluate_outage_or_auth_error_is_tagged_infrastructure_failure(
    mock_anthropic_client: MagicMock,
    make_status_error: _StatusErrorFactory,
    error_type: type[anthropic.APIStatusError],
    status: int,
    failure_type: str,
) -> None:
    error = make_status_error(error_type, status)
    mock_anthropic_client.return_value.messages.create = AsyncMock(side_effect=error)

    result = await evaluate(_case())

    reason = f"{failure_type}: {error_type.__name__}: status {int(status)}"
    assert result == GradeResult(Outcome.INFRASTRUCTURE_FAILURE, (reason,))


@pytest.mark.parametrize(
    ("error_type", "status"),
    [
        (anthropic.BadRequestError, HTTPStatus.BAD_REQUEST),
        (anthropic.NotFoundError, HTTPStatus.NOT_FOUND),
    ],
)
async def test_evaluate_rejected_request_is_raised(
    mock_anthropic_client: MagicMock,
    make_status_error: _StatusErrorFactory,
    error_type: type[anthropic.APIStatusError],
    status: int,
) -> None:
    error = make_status_error(error_type, status)
    mock_anthropic_client.return_value.messages.create = AsyncMock(side_effect=error)

    with pytest.raises(error_type):
        await evaluate(_case())


async def test_evaluate_unexpected_error_is_raised(mock_anthropic_client: MagicMock) -> None:
    create = AsyncMock(side_effect=ValueError("harness bug"))
    mock_anthropic_client.return_value.messages.create = create

    with pytest.raises(ValueError, match="harness bug"):
        await evaluate(_case())
