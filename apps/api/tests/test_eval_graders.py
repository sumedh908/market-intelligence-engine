from __future__ import annotations

import json
from collections.abc import Callable
from http import HTTPStatus

import anthropic
import httpx
import pytest

from evals.graders import (
    Check,
    GradeResult,
    Outcome,
    classify_error,
    forbid_any,
    grade_annotated_findings,
    grade_text,
    require_all,
    require_findings_json,
    require_in_section,
)
from market_intelligence.models import Finding

__all__: list[str] = []

_StatusErrorFactory = Callable[[type[anthropic.APIStatusError], int], anthropic.APIStatusError]

_GAP = "Web/news search timed out after 60s"
_REPORT = f"""# Batteries

## Hype Claims
- 500 Wh/kg is coming (https://example.com/b)

## Coverage Gaps
### Web
- {_GAP}

## Reality Check
- 300 Wh/kg measured
"""
_LONG_OUTPUT_LENGTH = 50_000


def _findings_json(*findings: object) -> str:
    return json.dumps({"findings": list(findings)})


def test_grade_text_compliant_report_passes_without_reasons() -> None:
    checks = [
        require_all(["300 wh/kg", "500 Wh/kg"]),
        forbid_any(["400 Wh/kg"]),
        require_in_section("coverage gaps", [_GAP]),
    ]

    result = grade_text(_REPORT, checks)

    assert result == GradeResult(Outcome.PASSED)
    assert result.is_passed


@pytest.mark.parametrize("raw_output", ["", "   \n\t ", None, 42])
def test_grade_text_blank_or_non_text_output_is_prompt_failure(raw_output: object) -> None:
    result = grade_text(raw_output, [require_findings_json(1)])

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert result.reasons == ("model output is empty or not text",)


@pytest.mark.parametrize(
    ("check", "expected_reason"),
    [
        (require_all(["900 Wh/kg"]), "missing expected text: '900 Wh/kg'"),
        (forbid_any(["500 WH/KG"]), "found forbidden text: '500 WH/KG'"),
        (
            require_in_section("Contested Findings", [_GAP]),
            "missing section: 'Contested Findings'",
        ),
    ],
)
def test_grade_text_broken_rule_reports_reason(check: Check, expected_reason: str) -> None:
    result = grade_text(_REPORT, [check])

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert result.reasons == (expected_reason,)


@pytest.mark.parametrize("text", ["300 Wh/kg measured", _GAP.upper()])
def test_require_in_section_text_outside_section_or_recased_fails(text: str) -> None:
    reasons = require_in_section("Coverage Gaps", [text])(_REPORT)

    assert len(reasons) == 1


def test_require_in_section_crlf_report_finds_section() -> None:
    assert require_in_section("Coverage Gaps", ["none"])("## Coverage Gaps\r\n- none\r\n") == []


def test_grade_text_several_broken_checks_reports_every_reason() -> None:
    result = grade_text(_REPORT, [require_all(["x1", "x2"]), forbid_any(["Batteries"])])

    assert len(result.reasons) == 3


@pytest.mark.parametrize("publication_date", ["2026-01-31", "unknown"])
def test_require_findings_json_compliant_output_passes(
    raw_web_finding: dict[str, object], publication_date: str
) -> None:
    output = _findings_json({**raw_web_finding, "publication_date": publication_date})

    assert grade_text(output, [require_findings_json(1)]).is_passed


@pytest.mark.parametrize(
    ("template", "fragment"),
    [
        ("Here are the results: {}", "not bare JSON"),
        ("```json\n{}\n```", "not bare JSON"),
    ],
    ids=["prose", "fenced"],
)
def test_require_findings_json_wrapped_json_is_prompt_failure(
    raw_web_finding: dict[str, object], template: str, fragment: str
) -> None:
    output = template.format(_findings_json(raw_web_finding))

    result = grade_text(output, [require_findings_json(1)])

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert fragment in result.reasons[0]


@pytest.mark.parametrize(
    ("output", "fragment"),
    [
        ("[]", "not a JSON object"),
        ('{"findings": "none"}', "not a JSON object"),
        (_findings_json(), "at least 1 finding(s), got 0"),
        (_findings_json("text"), "is not a JSON object"),
        (_findings_json({"claim": "x"}), "missing keys"),
    ],
)
def test_require_findings_json_wrong_shape_is_prompt_failure(output: str, fragment: str) -> None:
    result = grade_text(output, [require_findings_json(1)])

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert fragment in result.reasons[0]


@pytest.mark.parametrize(
    ("override", "fragment"),
    [
        ({"credibility_label": "certain"}, "is invalid"),
        ({"source_url": None, "document_name": "a.pdf"}, "has no source_url"),
        ({"publication_date": "January 2026"}, "publication_date"),
        ({"publication_date": "20260131"}, "publication_date"),
        ({"publication_date": "2026-02-30"}, "publication_date"),
    ],
)
def test_require_findings_json_broken_finding_is_prompt_failure(
    raw_web_finding: dict[str, object], override: dict[str, object], fragment: str
) -> None:
    output = _findings_json({**raw_web_finding, **override})

    result = grade_text(output, [require_findings_json(1)])

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert fragment in result.reasons[0]


def test_grade_annotated_findings_kept_claims_with_expected_labels_pass(
    sample_findings: list[Finding],
) -> None:
    raw = [finding.model_dump() for finding in sample_findings]
    first, second, third = sample_findings

    result = grade_annotated_findings(
        raw, {first.claim: "established", second.claim: "contested", third.claim: None}
    )

    assert result == GradeResult(Outcome.PASSED)


@pytest.mark.parametrize("raw_findings", [None, [], "findings", {}])
def test_grade_annotated_findings_empty_or_non_list_is_prompt_failure(
    raw_findings: object,
) -> None:
    result = grade_annotated_findings(raw_findings, {})

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert result.reasons == ("annotated findings are empty or not a list",)


def test_grade_annotated_findings_wrong_dropped_and_malformed_are_reported(
    raw_web_finding: dict[str, object],
) -> None:
    claim = str(raw_web_finding["claim"])

    result = grade_annotated_findings(
        [raw_web_finding, {"claim": "no evidence"}],
        {claim: "contested", "An absent claim.": None},
    )

    assert result.outcome is Outcome.PROMPT_FAILURE
    assert "annotated finding 1 is invalid" in result.reasons[0]
    assert result.reasons[1:] == (
        f"claim {claim!r} is labelled 'established', expected 'contested'",
        "dropped the claim 'An absent claim.'",
    )


@pytest.mark.parametrize("change", [str.upper, lambda claim: claim.rstrip(".")])
def test_grade_annotated_findings_inexact_claim_is_dropped(
    raw_web_finding: dict[str, object], change: Callable[[str], str]
) -> None:
    claim = str(raw_web_finding["claim"])

    result = grade_annotated_findings([{**raw_web_finding, "claim": change(claim)}], {claim: None})

    assert result.reasons == (f"dropped the claim {claim!r}",)


@pytest.mark.parametrize(
    "build_error",
    [
        lambda request: TimeoutError(),
        lambda request: anthropic.APIConnectionError(request=request),
        lambda request: anthropic.APITimeoutError(request=request),
    ],
    ids=["timeout", "connection_error", "api_timeout"],
)
def test_classify_error_no_response_is_infrastructure_failure(
    build_error: Callable[[httpx.Request], Exception], anthropic_request: httpx.Request
) -> None:
    error = build_error(anthropic_request)

    result = classify_error(error)

    assert result.outcome is Outcome.INFRASTRUCTURE_FAILURE
    assert not result.is_passed
    assert result.reasons[0].startswith(type(error).__name__)


@pytest.mark.parametrize(
    ("error_type", "status"),
    [
        (anthropic.RateLimitError, HTTPStatus.TOO_MANY_REQUESTS),
        (anthropic.AuthenticationError, HTTPStatus.UNAUTHORIZED),
        (anthropic.PermissionDeniedError, HTTPStatus.FORBIDDEN),
        (anthropic.APIStatusError, HTTPStatus.REQUEST_TIMEOUT),
        (anthropic.InternalServerError, HTTPStatus.INTERNAL_SERVER_ERROR),
        (anthropic.APIStatusError, 529),
    ],
)
def test_classify_error_outage_or_auth_status_is_infrastructure_failure(
    make_status_error: _StatusErrorFactory,
    error_type: type[anthropic.APIStatusError],
    status: int,
) -> None:
    result = classify_error(make_status_error(error_type, status))

    assert result.outcome is Outcome.INFRASTRUCTURE_FAILURE
    assert result.reasons == (f"{error_type.__name__}: status {int(status)}",)


@pytest.mark.parametrize(
    ("error_type", "status"),
    [
        (anthropic.BadRequestError, HTTPStatus.BAD_REQUEST),
        (anthropic.NotFoundError, HTTPStatus.NOT_FOUND),
        (anthropic.ConflictError, HTTPStatus.CONFLICT),
        (anthropic.UnprocessableEntityError, HTTPStatus.UNPROCESSABLE_ENTITY),
    ],
)
def test_classify_error_rejected_request_is_reraised(
    make_status_error: _StatusErrorFactory,
    error_type: type[anthropic.APIStatusError],
    status: int,
) -> None:
    error = make_status_error(error_type, status)

    with pytest.raises(error_type) as raised:
        classify_error(error)

    assert raised.value is error


@pytest.mark.parametrize(
    "build_error",
    [
        lambda request: KeyError("harness bug"),
        lambda request: anthropic.APIError("odd", request, body=None),
    ],
    ids=["harness_bug", "unclassified_api_error"],
)
def test_classify_error_unrelated_error_is_reraised(
    build_error: Callable[[httpx.Request], Exception], anthropic_request: httpx.Request
) -> None:
    error = build_error(anthropic_request)

    with pytest.raises(type(error)) as raised:
        classify_error(error)

    assert raised.value is error


def test_describe_failure_with_raw_output_includes_it_in_full() -> None:
    raw_output = "x" * _LONG_OUTPUT_LENGTH + "\nlast line"
    result = GradeResult.from_reasons(["first", "second"], raw_output)

    description = result.describe()

    assert description.startswith("prompt_failure: first; second\n")
    assert description.endswith(raw_output)


def test_describe_failure_without_raw_output_is_the_summary_only() -> None:
    result = classify_error(TimeoutError())

    assert result.describe() == "infrastructure_failure: TimeoutError"


@pytest.mark.parametrize(
    ("outcome", "reasons"),
    [
        (Outcome.PASSED, ("why",)),
        (Outcome.PROMPT_FAILURE, ()),
        (Outcome.INFRASTRUCTURE_FAILURE, ()),
    ],
)
def test_grade_result_contradicting_reasons_raises(
    outcome: Outcome, reasons: tuple[str, ...]
) -> None:
    with pytest.raises(ValueError, match="reasons"):
        GradeResult(outcome, reasons)
