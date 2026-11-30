from __future__ import annotations

import json
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_mock import MockerFixture

from market_intelligence.cli import main
from market_intelligence.models import TOPIC_MAX_LENGTH, AnalysisReport, LatencyMs

__all__: list[str] = []

_RUN_TARGET = "market_intelligence.agents.coordinator.run"
_USAGE_EXIT_CODE = 2

_SAMPLE_REPORT = AnalysisReport(
    topic="solid-state batteries",
    findings=[],
    coverage_gaps=[],
    latency_ms=LatencyMs(parallel=300, sequential_equivalent=600),
    markdown_report="# Solid-State Batteries\n\nSample synthesized report.",
)


def _set_argv(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    monkeypatch.setattr(sys, "argv", ["market-intelligence", *args])


@pytest.fixture()
def run_mock(mocker: MockerFixture) -> MagicMock:
    """Patch the coordinator at its boundary to return the sample report."""
    mock: MagicMock = mocker.patch(_RUN_TARGET, AsyncMock(return_value=_SAMPLE_REPORT))
    return mock


def test_main_prints_markdown_to_stdout(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], run_mock: MagicMock
) -> None:
    """main() with a valid topic prints the markdown_report to stdout."""
    _set_argv(monkeypatch, "solid-state batteries")

    main()

    assert "Solid-State Batteries" in capsys.readouterr().out


def test_main_passes_trimmed_topic_to_coordinator(
    monkeypatch: pytest.MonkeyPatch, run_mock: MagicMock
) -> None:
    """main() strips surrounding whitespace from the topic before running the pipeline."""
    _set_argv(monkeypatch, "  solid-state batteries  ")

    main()

    run_mock.assert_awaited_once_with("solid-state batteries")


def test_main_json_flag_outputs_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], run_mock: MagicMock
) -> None:
    """main() with --json flag prints valid JSON to stdout instead of Markdown."""
    _set_argv(monkeypatch, "solid-state batteries", "--json")

    main()

    data = json.loads(capsys.readouterr().out)
    assert data["topic"] == "solid-state batteries"
    assert "latency_ms" in data


def test_main_log_level_debug_is_accepted(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], run_mock: MagicMock
) -> None:
    """main() accepts --log-level DEBUG and still prints the report."""
    _set_argv(monkeypatch, "solid-state batteries", "--log-level", "DEBUG")

    main()

    assert "Solid-State Batteries" in capsys.readouterr().out


def test_main_invalid_log_level_exits_with_usage_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], run_mock: MagicMock
) -> None:
    """main() rejects an unknown --log-level value with a usage error."""
    _set_argv(monkeypatch, "solid-state batteries", "--log-level", "LOUD")

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == _USAGE_EXIT_CODE
    assert "usage" in capsys.readouterr().err.lower()
    run_mock.assert_not_awaited()


@pytest.mark.parametrize(
    "topic",
    ["", "   ", "x" * (TOPIC_MAX_LENGTH + 1)],
    ids=["empty", "whitespace-only", "too-long"],
)
def test_main_invalid_topic_exits_non_zero_with_usage_message(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    run_mock: MagicMock,
    topic: str,
) -> None:
    """main() with a blank or over-long topic exits non-zero, printing usage, without running."""
    _set_argv(monkeypatch, topic)

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == _USAGE_EXIT_CODE
    error_output = capsys.readouterr().err
    assert "usage" in error_output.lower()
    assert "topic" in error_output
    run_mock.assert_not_awaited()


def test_main_missing_api_key_exits_1_naming_variable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """main() exits 1 and names ANTHROPIC_API_KEY when it is unset (real environment check)."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    _set_argv(monkeypatch, "quantum computing")

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 1
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err


def test_main_pipeline_failure_prints_message_and_exits_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], mocker: MockerFixture
) -> None:
    """main() prints 'Pipeline failed' to stderr and exits 1 when the pipeline raises."""
    mocker.patch(_RUN_TARGET, AsyncMock(side_effect=RuntimeError("boom")))
    _set_argv(monkeypatch, "solid-state batteries")

    with pytest.raises(SystemExit) as exc_info:
        main()

    captured = capsys.readouterr()
    assert exc_info.value.code == 1
    assert "Pipeline failed" in captured.err
    assert captured.out == ""
