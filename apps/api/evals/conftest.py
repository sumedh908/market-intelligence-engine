"""Shared pytest setup for the live prompt evals (run with ``make eval``)."""

from __future__ import annotations

from pathlib import Path
from typing import Final

import pytest

from evals.reporting import infrastructure_summary
from market_intelligence.settings import ConfigurationError, check_env

__all__: list[str] = []

_EVAL_MARKER: Final = "eval"
_EVALS_DIR: Final = Path(__file__).parent
_INFRASTRUCTURE_TITLE: Final = "INFRASTRUCTURE FAILURE"


def pytest_configure() -> None:
    """Abort the run when the API key is missing, so evals fail loudly instead of skipping.

    This runs even when no eval is collected, so the failure always names the missing variable.

    Raises:
        pytest.UsageError: If ``ANTHROPIC_API_KEY`` is unset or empty.
    """
    try:
        check_env()
    except ConfigurationError as err:
        raise pytest.UsageError(str(err)) from err


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Apply the ``eval`` marker to every test under this directory.

    pytest passes the items of the whole session, hence the path filter. ``tryfirst`` makes the
    marker exist before ``-m`` deselection runs.

    Args:
        items: All collected test items; the matching ones are marked in place.
    """
    for item in items:
        if item.path.is_relative_to(_EVALS_DIR):
            item.add_marker(_EVAL_MARKER)


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """Say at the end of the run when any case failed for infrastructure reasons.

    The failed cases already make pytest exit non-zero; this adds the run-level explanation.

    Args:
        terminalreporter: pytest's reporter, holding the reports of the run.
    """
    message = infrastructure_summary(terminalreporter.stats.get("failed", []))
    if message is None:
        return
    terminalreporter.write_sep("=", _INFRASTRUCTURE_TITLE, red=True)
    terminalreporter.write_line(message)
