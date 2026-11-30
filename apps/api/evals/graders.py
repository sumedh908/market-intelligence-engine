"""Deterministic graders for the live prompt evals.

Pass graders the raw model output, taken before the agents repair it (adding missing coverage
gaps, skipping malformed findings), so a prompt regression stays visible. A failing result says
whether the prompt or the infrastructure is to blame; a rejected request is raised instead,
because it needs a code fix.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from http import HTTPStatus
from typing import Final

import anthropic
from pydantic import ValidationError

from market_intelligence.models import CredibilityLabel, Finding

__all__ = [
    "FINDINGS_KEY",
    "MODEL_CALL_ERRORS",
    "PROMPT_FINDING_KEYS",
    "UNKNOWN_DATE",
    "Check",
    "GradeResult",
    "Outcome",
    "classify_error",
    "forbid_any",
    "grade_annotated_findings",
    "grade_text",
    "parse_bare_json",
    "require_all",
    "require_findings_json",
    "require_in_section",
]

# Everything a model call raises when it fails; hand a caught one to ``classify_error``.
MODEL_CALL_ERRORS: Final = (TimeoutError, anthropic.APIError)
# Failures that say nothing about the prompt or the code. 5xx and 408 responses count too.
_INFRASTRUCTURE_ERROR_TYPES: Final = (
    TimeoutError,
    anthropic.APIConnectionError,
    anthropic.RateLimitError,
    anthropic.AuthenticationError,
    anthropic.PermissionDeniedError,
)

# The keys the web search system prompt asks for.
FINDINGS_KEY: Final = "findings"
PROMPT_FINDING_KEYS: Final = (
    "claim",
    "evidence_excerpt",
    "source_url",
    "publication_date",
    "credibility_label",
)
UNKNOWN_DATE: Final = "unknown"

_EMPTY_OUTPUT_REASON: Final = "model output is empty or not text"
_NO_FINDINGS_REASON: Final = "annotated findings are empty or not a list"
_RAW_OUTPUT_HEADER: Final = "--- raw model output ---"
_DATE_PATTERN: Final = re.compile(r"\d{4}-\d{2}-\d{2}")
_HEADING_PATTERN: Final = re.compile(r"^(?P<marks>#{1,6})[ \t]*(?P<title>[^#\s].*)$", re.MULTILINE)

# A check reads non-blank model output and returns its failure reasons; empty means it passed.
Check = Callable[[str], list[str]]


class Outcome(Enum):
    """Verdict of one graded eval case."""

    PASSED = "passed"
    PROMPT_FAILURE = "prompt_failure"
    INFRASTRUCTURE_FAILURE = "infrastructure_failure"


@dataclass(frozen=True)
class GradeResult:
    """A verdict plus the reasons for it: none for a pass, at least one for a failure.

    Args:
        outcome: The verdict.
        reasons: Why the case failed.
        raw_output: The model output that was graded; empty when there was none to record.

    Raises:
        ValueError: On construction, if ``reasons`` contradicts ``outcome``.
    """

    outcome: Outcome
    reasons: tuple[str, ...] = ()
    raw_output: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        if (self.outcome is Outcome.PASSED) == bool(self.reasons):
            raise ValueError("a pass takes no reasons and a failure needs at least one")

    @property
    def is_passed(self) -> bool:
        """True only for ``Outcome.PASSED``."""
        return self.outcome is Outcome.PASSED

    def describe(self) -> str:
        """Return the report of this result.

        Returns:
            The verdict and every reason, followed by the raw model output in full when one was
            recorded.
        """
        summary = f"{self.outcome.value}: {'; '.join(self.reasons)}"
        if not self.raw_output:
            return summary
        return f"{summary}\n{_RAW_OUTPUT_HEADER}\n{self.raw_output}"

    @classmethod
    def from_reasons(cls, reasons: Iterable[str], raw_output: str = "") -> GradeResult:
        """Build the result of grading model output.

        Args:
            reasons: What the output got wrong.
            raw_output: The graded output, kept for the failure report.

        Returns:
            A pass when ``reasons`` is empty, otherwise a prompt failure.
        """
        collected = tuple(reasons)
        outcome = Outcome.PROMPT_FAILURE if collected else Outcome.PASSED
        return cls(outcome, collected, raw_output)


def _is_infrastructure_error(error: Exception) -> bool:
    """Return True for an outage or a credential problem, False for anything else."""
    if isinstance(error, _INFRASTRUCTURE_ERROR_TYPES):
        return True
    if not isinstance(error, anthropic.APIStatusError):
        return False
    return (
        error.status_code == HTTPStatus.REQUEST_TIMEOUT
        or error.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR
    )


def classify_error(error: Exception) -> GradeResult:
    """Turn an error raised while calling the model into an infrastructure failure.

    Infrastructure errors are timeouts, connection errors, rate limits (429), server errors
    (5xx) and authentication or permission errors.

    Example:
        ``except MODEL_CALL_ERRORS as err: result = classify_error(err)``

    Args:
        error: The exception raised by the model call.

    Returns:
        An infrastructure failure naming the error type and its message.

    Raises:
        Exception: ``error`` itself when it is not an infrastructure error. A rejected request
            (such as 400 ``BadRequestError`` or 404 ``NotFoundError``) needs a code fix, and
            any other error is a bug; neither is reported as an outage or a prompt failure.
    """
    if not _is_infrastructure_error(error):
        raise error
    name = type(error).__name__
    message = str(error)
    reason = f"{name}: {message}" if message else name
    return GradeResult(Outcome.INFRASTRUCTURE_FAILURE, (reason,))


def grade_text(raw_output: object, checks: Sequence[Check]) -> GradeResult:
    """Run every check against one piece of model output.

    Args:
        raw_output: Untrusted model output, e.g. response text or a tool-input string field.
        checks: Checks to apply; all of them run, so every failure reason is reported.

    Returns:
        A pass, or a prompt failure listing the reasons. Blank or non-string output is a prompt
        failure and no check runs.
    """
    if not isinstance(raw_output, str) or not raw_output.strip():
        return GradeResult.from_reasons([_EMPTY_OUTPUT_REASON])
    return GradeResult.from_reasons(reason for check in checks for reason in check(raw_output))


def require_all(expected: Sequence[str]) -> Check:
    """Require every string in ``expected`` as a case-insensitive substring of the output.

    Args:
        expected: Text the output must contain.

    Returns:
        A check reporting each missing string.
    """

    def check(output: str) -> list[str]:
        folded = output.casefold()
        return [
            f"missing expected text: {text!r}" for text in expected if text.casefold() not in folded
        ]

    return check


def forbid_any(forbidden: Sequence[str]) -> Check:
    """Reject any string in ``forbidden`` found as a case-insensitive substring of the output.

    Args:
        forbidden: Text the output must not contain.

    Returns:
        A check reporting each forbidden string that was found.
    """

    def check(output: str) -> list[str]:
        folded = output.casefold()
        return [
            f"found forbidden text: {text!r}" for text in forbidden if text.casefold() in folded
        ]

    return check


def _section_body(markdown: str, heading: str) -> str | None:
    """Return the text under ``heading`` up to the next heading of the same or a higher level."""
    matches = list(_HEADING_PATTERN.finditer(markdown))
    for position, match in enumerate(matches):
        if match["title"].strip().casefold() != heading.casefold():
            continue
        level = len(match["marks"])
        end = next(
            (
                later_match.start()
                for later_match in matches[position + 1 :]
                if len(later_match["marks"]) <= level
            ),
            len(markdown),
        )
        return markdown[match.end() : end]
    return None


def require_in_section(heading: str, expected: Sequence[str]) -> Check:
    """Require every string in ``expected`` verbatim (case-sensitive) under one heading.

    Args:
        heading: Section title, matched case-insensitively; subsections belong to the section.
        expected: Text that must appear inside that section.

    Returns:
        A check that fails when the section is absent or lacks any expected text.
    """

    def check(output: str) -> list[str]:
        body = _section_body(output, heading)
        if body is None:
            return [f"missing section: {heading!r}"]
        return [
            f"section {heading!r} is missing verbatim text: {text!r}"
            for text in expected
            if text not in body
        ]

    return check


def _is_publication_date(value: str) -> bool:
    """Return True for ``unknown`` or a real calendar date written as YYYY-MM-DD."""
    if value == UNKNOWN_DATE:
        return True
    if not _DATE_PATTERN.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _finding_reasons(index: int, item: object) -> list[str]:
    """Return why one raw web search finding breaks the prompt's contract."""
    if not isinstance(item, dict):
        return [f"finding {index} is not a JSON object"]
    missing = [key for key in PROMPT_FINDING_KEYS if key not in item]
    if missing:
        return [f"finding {index} is missing keys: {', '.join(missing)}"]
    try:
        finding = Finding.model_validate(item)
    except ValidationError as err:
        return [f"finding {index} is invalid: {err}"]
    reasons: list[str] = []
    if not finding.source_url:
        reasons.append(f"finding {index} has no source_url")
    if not _is_publication_date(finding.publication_date):
        reasons.append(f"finding {index} has a bad publication_date: {finding.publication_date!r}")
    return reasons


def parse_bare_json(output: str) -> object:
    """Parse output that must be one JSON document with only whitespace around it.

    Args:
        output: Model response text.

    Returns:
        The parsed JSON value.

    Raises:
        json.JSONDecodeError: If the text is fenced, wrapped in prose or not valid JSON.
    """
    return json.loads(output.strip())


def _findings_json_reasons(output: str, min_findings: int) -> list[str]:
    """Return why ``output`` is not the findings JSON object the web search prompt asks for."""
    try:
        document = parse_bare_json(output)
    except json.JSONDecodeError as err:
        return [f"output is not bare JSON: {err}"]
    items = document.get(FINDINGS_KEY) if isinstance(document, dict) else None
    if not isinstance(items, list):
        return [f"output is not a JSON object with a {FINDINGS_KEY!r} list"]
    reasons = [
        reason for index, item in enumerate(items) for reason in _finding_reasons(index, item)
    ]
    if len(items) < min_findings:
        reasons.insert(0, f"expected at least {min_findings} finding(s), got {len(items)}")
    return reasons


def require_findings_json(min_findings: int) -> Check:
    """Require the web search prompt's output contract.

    The output must be a bare JSON object (no code fence or surrounding prose) whose ``findings``
    entries carry every prompted key, a ``source_url``, a valid credibility label and a
    ``publication_date`` of ``YYYY-MM-DD`` or ``unknown``. This is stricter than the agent's
    parser, which tolerates fences and prose.

    Args:
        min_findings: Fewest findings the list may hold.

    Returns:
        A check reporting every broken part of the contract.
    """

    def check(output: str) -> list[str]:
        return _findings_json_reasons(output, min_findings)

    return check


def _validate_findings(raw_findings: list[object]) -> tuple[dict[str, list[Finding]], list[str]]:
    """Group the valid findings by exact claim text and report the invalid ones."""
    by_claim: defaultdict[str, list[Finding]] = defaultdict(list)
    reasons: list[str] = []
    for index, item in enumerate(raw_findings):
        try:
            finding = Finding.model_validate(item)
        except ValidationError as err:
            reasons.append(f"annotated finding {index} is invalid: {err}")
        else:
            by_claim[finding.claim].append(finding)
    return dict(by_claim), reasons


def _claim_reasons(
    matches: Sequence[Finding], claim: str, label: CredibilityLabel | None
) -> list[str]:
    """Return why the output findings matching ``claim`` do not keep it with ``label``."""
    if not matches:
        return [f"dropped the claim {claim!r}"]
    if label is None:
        return []
    return [
        f"claim {claim!r} is labelled {item.credibility_label!r}, expected {label!r}"
        for item in matches
        if item.credibility_label != label
    ]


def grade_annotated_findings(
    raw_findings: object, expected: Mapping[str, CredibilityLabel | None]
) -> GradeResult:
    """Grade the raw annotated findings of a synthesis tool call.

    An output finding matches an input finding only by exact ``claim`` text.

    Args:
        raw_findings: The untrusted ``annotated_findings`` value from the tool input.
        expected: Maps each input claim, all of which must be kept, to the label every finding
            matching it must carry, or to None when any valid label is accepted.

    Returns:
        A pass, or a prompt failure for an empty or non-list value, a malformed item, a dropped
        claim or a wrong label.
    """
    if not isinstance(raw_findings, list) or not raw_findings:
        return GradeResult.from_reasons([_NO_FINDINGS_REASON])
    by_claim, reasons = _validate_findings(raw_findings)
    for claim, label in expected.items():
        reasons.extend(_claim_reasons(by_claim.get(claim, []), claim, label))
    return GradeResult.from_reasons(reasons)
