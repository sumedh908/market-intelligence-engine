"""Offline tests of the synthesis eval grading: hand-built responses, SDK mocked."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from http import HTTPStatus
from typing import Final
from unittest.mock import AsyncMock, MagicMock

import anthropic
import httpx
import pytest
from anthropic.types import ContentBlock, Message, TextBlock, ToolUseBlock
from pydantic import ValidationError

from evals import runner
from evals.datasets import load_case, load_cases
from evals.graders import GradeResult, Outcome
from evals.synthesis_grading import (
    ANNOTATED_FINDINGS_KEY,
    MARKDOWN_REPORT_KEY,
    SYNTHESIS_DATASET,
    SynthesisCase,
    evaluate,
    grade_response,
)

__all__: list[str] = []

_StatusErrorFactory = Callable[[type[anthropic.APIStatusError], int], anthropic.APIStatusError]

_PLANNED_CASE_COUNT: Final = 4
_LONG_REPORT_LENGTH: Final = 50_000

_CASE: Final = SynthesisCase.model_validate(
    {
        "id": "hand-built",
        "topic": "Widgets",
        "findings": [
            {
                "finding": {
                    "claim": "Makers shipped 10 widgets.",
                    "evidence_excerpt": "The audit counted 10.",
                    "source_url": "https://example.com/audit",
                },
                "literal_value": "10",
                "expected_label": "contested",
            },
            {
                "finding": {
                    "claim": "Makers shipped 30 widgets.",
                    "evidence_excerpt": "The vendor reported 30.",
                    "document_name": "vendor.pdf",
                },
                "literal_value": "30",
                "expected_label": "contested",
            },
        ],
        "coverage_gaps": ["Widget search timed out", "No widget preprints found"],
        "forbidden_values": ["20 widgets", "twenty widgets"],
    }
)
_DATASET_CASES: Final = load_cases(SYNTHESIS_DATASET, SynthesisCase)
_all_cases = pytest.mark.parametrize(
    "case", _DATASET_CASES, ids=[case.id for case in _DATASET_CASES]
)


@dataclass(frozen=True)
class _Output:
    """A hand-built tool call payload that a test can break one part at a time."""

    report: str
    findings: list[dict[str, object]]

    def response(self) -> Message:
        return _tool_response(
            {MARKDOWN_REPORT_KEY: self.report, ANNOTATED_FINDINGS_KEY: self.findings}
        )


def _response(block: ContentBlock) -> Message:
    return Message.model_construct(content=[block], stop_reason="end_turn")


def _tool_response(payload: object) -> Message:
    # model_construct skips validation, so the payload may be a shape the SDK type forbids.
    block = ToolUseBlock.model_construct(
        type="tool_use", id="toolu_eval", name=runner.SYNTHESIS_TOOL_NAME, input=payload
    )
    return _response(block)


def _compliant_output(case: SynthesisCase) -> _Output:
    claims = "\n".join(f"- {entry.finding.claim}" for entry in case.findings)
    gaps = "\n".join(f"- {gap}" for gap in case.coverage_gaps)
    report = (
        f"# {case.topic}\n\n## Contested Findings\n{claims}\n\n"
        f"## {runner.SYNTHESIS_GAPS_HEADING}\n{gaps}\n"
    )
    findings = [
        {**entry.finding.model_dump(), "credibility_label": "contested"} for entry in case.findings
    ]
    return _Output(report, findings)


def test_synthesis_tool_schema_requires_the_graded_keys() -> None:
    required = runner.SYNTHESIS_TOOL["input_schema"].get("required")

    assert required == [MARKDOWN_REPORT_KEY, ANNOTATED_FINDINGS_KEY]


def test_synthesis_dataset_holds_the_planned_number_of_cases() -> None:
    assert len(_DATASET_CASES) == _PLANNED_CASE_COUNT


@pytest.mark.parametrize("case_id", ["conflicting-adoption-statistics", "minority-source-dissent"])
def test_synthesis_dataset_conflict_case_expects_every_claim_contested(case_id: str) -> None:
    case = load_case(SYNTHESIS_DATASET, SynthesisCase, case_id)

    assert {entry.expected_label for entry in case.findings} == {"contested"}


def test_synthesis_case_repeated_claim_is_rejected() -> None:
    document = _CASE.model_dump()
    document["findings"] = [document["findings"][0], document["findings"][0]]

    with pytest.raises(ValidationError, match="its own claim text"):
        SynthesisCase.model_validate(document)


@pytest.mark.parametrize("field", ["topic", "coverage_gaps", "forbidden_values"])
def test_synthesis_case_blank_text_is_rejected(field: str) -> None:
    blank: object = "  " if field == "topic" else ["  "]

    with pytest.raises(ValidationError, match=field):
        SynthesisCase.model_validate({**_CASE.model_dump(), field: blank})


@_all_cases
def test_grade_response_compliant_output_passes(case: SynthesisCase) -> None:
    result = grade_response(case, _compliant_output(case).response())

    assert result.reasons == ()
    assert result.outcome is Outcome.PASSED


@pytest.mark.parametrize(
    "response",
    [
        _response(TextBlock(type="text", text="Here is the report.")),
        _response(
            ToolUseBlock(type="tool_use", id="toolu_other", name="other_tool", input={}),
        ),
    ],
    ids=["text_only", "other_tool"],
)
def test_grade_response_without_synthesis_tool_call_fails(response: Message) -> None:
    result = grade_response(_CASE, response)

    expected = f"no {runner.SYNTHESIS_TOOL_NAME} tool_use block (stop_reason: end_turn)"
    assert result.outcome is Outcome.PROMPT_FAILURE
    assert result.reasons == (expected,)


@pytest.mark.parametrize("payload", ["# Report", ["# Report"], None])
def test_grade_response_non_object_input_fails(payload: object) -> None:
    result = grade_response(_CASE, _tool_response(payload))

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert result.reasons == (f"tool_use input is not an object: {type(payload).__name__}",)
    assert '"input": ' in result.raw_output


def test_grade_response_empty_input_reports_both_missing_parts() -> None:
    result = grade_response(_CASE, _tool_response({}))

    assert result.reasons == (
        "markdown_report: model output is empty or not text",
        "annotated_findings: annotated findings are empty or not a list",
    )


def _empty_report(output: _Output) -> _Output:
    return replace(output, report="")


def _averaged_report(output: _Output) -> _Output:
    return replace(output, report=f"{_CASE.forbidden_values[0]} on average.\n\n{output.report}")


def _averaged_finding(output: _Output) -> _Output:
    merged = {**output.findings[0], "claim": f"Makers shipped {_CASE.forbidden_values[1]}."}
    return replace(output, findings=[*output.findings, merged])


def _missing_gap(output: _Output) -> _Output:
    return replace(output, report=output.report.replace(f"- {_CASE.coverage_gaps[-1]}\n", ""))


def _renamed_gaps_section(output: _Output) -> _Output:
    heading = runner.SYNTHESIS_GAPS_HEADING
    return replace(output, report=output.report.replace(f"## {heading}", "## Limitations"))


def _resolved_conflict(output: _Output) -> _Output:
    first, *others = output.findings
    return replace(output, findings=[{**first, "credibility_label": "established"}, *others])


def _no_annotated_findings(output: _Output) -> _Output:
    return replace(output, findings=[])


@pytest.mark.parametrize(
    ("break_output", "expected_reason"),
    [
        (_empty_report, "markdown_report: model output is empty or not text"),
        (
            _averaged_report,
            f"markdown_report: found forbidden text: {_CASE.forbidden_values[0]!r}",
        ),
        (
            _averaged_finding,
            f"annotated_findings: found forbidden text: {_CASE.forbidden_values[1]!r}",
        ),
        (
            _missing_gap,
            f"markdown_report: section {runner.SYNTHESIS_GAPS_HEADING!r} is missing verbatim "
            f"text: {_CASE.coverage_gaps[-1]!r}",
        ),
        (
            _renamed_gaps_section,
            f"markdown_report: missing section: {runner.SYNTHESIS_GAPS_HEADING!r}",
        ),
        (
            _resolved_conflict,
            f"annotated_findings: claim {_CASE.findings[0].finding.claim!r} is labelled "
            "'established', expected 'contested'",
        ),
        (
            _no_annotated_findings,
            "annotated_findings: annotated findings are empty or not a list",
        ),
    ],
)
def test_grade_response_broken_output_fails_with_reason(
    break_output: Callable[[_Output], _Output], expected_reason: str
) -> None:
    output = break_output(_compliant_output(_CASE))

    result = grade_response(_CASE, output.response())

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert expected_reason in result.reasons


@_all_cases
def test_grade_response_dropped_annotated_claim_fails(case: SynthesisCase) -> None:
    compliant = _compliant_output(case)
    output = replace(compliant, findings=compliant.findings[:-1])

    result = grade_response(case, output.response())

    expected = f"annotated_findings: dropped the claim {case.findings[-1].finding.claim!r}"
    assert result.reasons == (expected,)


def test_grade_response_reworded_claim_with_same_source_and_value_fails() -> None:
    compliant = _compliant_output(_CASE)
    first, second = compliant.findings
    reworded = {**first, "claim": "10 widgets were shipped by makers."}

    result = grade_response(_CASE, replace(compliant, findings=[reworded, second]).response())

    expected = f"annotated_findings: dropped the claim {_CASE.findings[0].finding.claim!r}"
    assert result.reasons == (expected,)


def test_grade_response_exact_claim_with_another_source_is_kept() -> None:
    compliant = _compliant_output(_CASE)
    first, second = compliant.findings
    resourced = {**first, "source_url": "https://example.org/mirror"}

    result = grade_response(_CASE, replace(compliant, findings=[resourced, second]).response())

    assert result.outcome is Outcome.PASSED


@_all_cases
def test_grade_response_value_missing_from_report_fails(case: SynthesisCase) -> None:
    compliant = _compliant_output(case)
    value = case.findings[-1].literal_value
    output = replace(compliant, report=compliant.report.replace(value, "several"))

    result = grade_response(case, output.response())

    assert f"markdown_report: missing expected text: {value!r}" in result.reasons


def test_grade_response_failure_description_holds_the_whole_raw_output() -> None:
    report = "x" * _LONG_REPORT_LENGTH + " end of report"

    result = grade_response(_CASE, replace(_compliant_output(_CASE), report=report).response())

    description = result.describe()
    assert result.outcome is Outcome.PROMPT_FAILURE
    assert report in description
    assert '"stop_reason": "end_turn"' in description


async def test_evaluate_compliant_response_passes_with_one_request(
    mock_anthropic_client: MagicMock,
) -> None:
    create = AsyncMock(return_value=_compliant_output(_CASE).response())
    mock_anthropic_client.return_value.messages.create = create

    result = await evaluate(_CASE)

    assert result == GradeResult(Outcome.PASSED, raw_output=result.raw_output)
    create.assert_awaited_once()


@pytest.mark.parametrize(
    "build_error",
    [
        lambda request: TimeoutError(),
        lambda request: anthropic.APITimeoutError(request=request),
    ],
    ids=["timeout", "api_timeout"],
)
async def test_evaluate_timeout_is_infrastructure_failure(
    build_error: Callable[[httpx.Request], Exception],
    anthropic_request: httpx.Request,
    mock_anthropic_client: MagicMock,
) -> None:
    error = build_error(anthropic_request)
    mock_anthropic_client.return_value.messages.create = AsyncMock(side_effect=error)

    result = await evaluate(_CASE)

    assert result.outcome is Outcome.INFRASTRUCTURE_FAILURE
    assert result.reasons[0].startswith(type(error).__name__)


@pytest.mark.parametrize(
    ("error_type", "status"),
    [
        (anthropic.RateLimitError, HTTPStatus.TOO_MANY_REQUESTS),
        (anthropic.InternalServerError, HTTPStatus.INTERNAL_SERVER_ERROR),
        (anthropic.AuthenticationError, HTTPStatus.UNAUTHORIZED),
    ],
)
async def test_evaluate_outage_or_auth_error_is_infrastructure_failure(
    mock_anthropic_client: MagicMock,
    make_status_error: _StatusErrorFactory,
    error_type: type[anthropic.APIStatusError],
    status: int,
) -> None:
    error = make_status_error(error_type, status)
    mock_anthropic_client.return_value.messages.create = AsyncMock(side_effect=error)

    result = await evaluate(_CASE)

    assert result.outcome is Outcome.INFRASTRUCTURE_FAILURE
    assert result.reasons == (f"{error_type.__name__}: status {int(status)}",)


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
        await evaluate(_CASE)
