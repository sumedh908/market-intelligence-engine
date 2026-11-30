from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from evals import conftest as eval_conftest
from evals.graders import GradeResult, Outcome
from evals.reporting import OUTCOME_PROPERTY, infrastructure_summary, report_result

__all__: list[str] = []

_LONG_OUTPUT_LENGTH = 50_000


def _report(node_id: str, outcome: Outcome | None) -> MagicMock:
    report = MagicMock(spec=pytest.TestReport)
    report.nodeid = node_id
    report.user_properties = [] if outcome is None else [(OUTCOME_PROPERTY, outcome.value)]
    return report


def test_report_result_pass_records_the_outcome_without_failing() -> None:
    record_property = MagicMock()

    report_result(GradeResult(Outcome.PASSED), record_property)

    record_property.assert_called_once_with(OUTCOME_PROPERTY, "passed")


def test_report_result_failure_records_outcome_and_fails_with_whole_raw_output() -> None:
    raw_output = "x" * _LONG_OUTPUT_LENGTH + " end"
    result = GradeResult.from_reasons(["broken rule"], raw_output)
    record_property = MagicMock()

    with pytest.raises(pytest.fail.Exception) as failed:
        report_result(result, record_property)

    assert str(failed.value) == result.describe()
    assert raw_output in str(failed.value)
    record_property.assert_called_once_with(OUTCOME_PROPERTY, "prompt_failure")


@pytest.mark.parametrize("outcomes", [[], [Outcome.PROMPT_FAILURE, None]])
def test_infrastructure_summary_without_infrastructure_failure_is_none(
    outcomes: list[Outcome | None],
) -> None:
    reports = [_report(f"case-{index}", outcome) for index, outcome in enumerate(outcomes)]

    assert infrastructure_summary(reports) is None


def test_infrastructure_summary_counts_and_names_only_infrastructure_failures() -> None:
    reports = [
        _report("evals/a", Outcome.INFRASTRUCTURE_FAILURE),
        _report("evals/b", Outcome.PROMPT_FAILURE),
        _report("evals/c", Outcome.INFRASTRUCTURE_FAILURE),
    ]

    summary = infrastructure_summary(reports)

    assert summary is not None
    assert summary.startswith("2 eval case(s) got no model answer")
    assert "evals/a" in summary and "evals/c" in summary
    assert "evals/b" not in summary


def test_terminal_summary_infrastructure_failure_writes_a_run_level_section() -> None:
    reporter = MagicMock()
    reporter.stats = {"failed": [_report("evals/a", Outcome.INFRASTRUCTURE_FAILURE)]}

    eval_conftest.pytest_terminal_summary(reporter)

    reporter.write_sep.assert_called_once_with("=", "INFRASTRUCTURE FAILURE", red=True)
    assert "evals/a" in reporter.write_line.call_args.args[0]


@pytest.mark.parametrize("stats", [{}, {"failed": []}])
def test_terminal_summary_without_infrastructure_failure_writes_nothing(
    stats: dict[str, list[object]],
) -> None:
    reporter = MagicMock()
    reporter.stats = stats

    eval_conftest.pytest_terminal_summary(reporter)

    assert reporter.mock_calls == []
