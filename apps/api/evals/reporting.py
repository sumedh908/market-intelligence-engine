"""Reporting of live eval results, per case and for the whole run."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Final

import pytest

from evals.graders import GradeResult, Outcome

__all__ = ["OUTCOME_PROPERTY", "infrastructure_summary", "report_result"]

# Name of the pytest report property that carries a case's outcome to the run summary.
OUTCOME_PROPERTY: Final = "eval_outcome"


def report_result(result: GradeResult, record_property: Callable[[str, object], None]) -> None:
    """Record the outcome of a live case and fail the test unless it passed.

    Args:
        result: The graded case.
        record_property: pytest's ``record_property`` fixture.

    Raises:
        pytest.fail.Exception: If the case did not pass; the message holds every reason and the
            raw model output in full.
    """
    record_property(OUTCOME_PROPERTY, result.outcome.value)
    if not result.is_passed:
        pytest.fail(result.describe(), pytrace=False)


def infrastructure_summary(failed_reports: Iterable[pytest.TestReport]) -> str | None:
    """Build the run-level message for cases that never got a model answer.

    Args:
        failed_reports: The reports of the failed tests of the run.

    Returns:
        A message counting and naming the infrastructure failures, or None when there are none.
    """
    marker = (OUTCOME_PROPERTY, Outcome.INFRASTRUCTURE_FAILURE.value)
    node_ids = [report.nodeid for report in failed_reports if marker in report.user_properties]
    if not node_ids:
        return None
    listing = "\n".join(f"  {node_id}" for node_id in node_ids)
    return (
        f"{len(node_ids)} eval case(s) got no model answer to grade (timeout, connection, rate "
        "limit, server or authentication error):\n"
        f"{listing}\n"
        "This run says nothing about those prompts. Fix the cause and rerun them."
    )
