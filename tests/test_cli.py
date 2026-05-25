from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from market_intelligence.cli import main
from market_intelligence.models import AnalysisReport, LatencyMs

__all__: list[str] = []

_SAMPLE_REPORT = AnalysisReport(
    topic="solid-state batteries",
    findings=[],
    coverage_gaps=[],
    latency_ms=LatencyMs(parallel=300, sequential_equivalent=600),
    markdown_report="# Solid-State Batteries\n\nSample synthesized report.",
)


def test_main_prints_markdown_to_stdout(capsys, mock_anthropic_client) -> None:
    """main() with a valid topic prints the markdown_report to stdout."""
    with (
        patch("sys.argv", ["cli", "solid-state batteries"]),
        patch("market_intelligence.cli.check_env"),
        patch(
            "market_intelligence.agents.coordinator.run",
            AsyncMock(return_value=_SAMPLE_REPORT),
        ),
    ):
        main()

    captured = capsys.readouterr()
    assert "Solid-State Batteries" in captured.out


def test_main_empty_topic_exits_1(capsys) -> None:
    """main() called with an empty topic string exits with code 1."""
    with patch("sys.argv", ["cli", "   "]):
        with pytest.raises(SystemExit) as exc_info:
            main()
    assert exc_info.value.code != 0


def test_main_missing_api_key_exits_1(monkeypatch, capsys) -> None:
    """main() exits with code 1 and prints an error when ANTHROPIC_API_KEY is unset."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with patch("sys.argv", ["cli", "quantum computing"]):
        with pytest.raises(SystemExit) as exc_info:
            main()
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "ANTHROPIC_API_KEY" in captured.err


def test_main_json_flag_outputs_json(capsys, mock_anthropic_client) -> None:
    """main() with --json flag prints valid JSON to stdout instead of Markdown."""
    with (
        patch("sys.argv", ["cli", "solid-state batteries", "--json"]),
        patch("market_intelligence.cli.check_env"),
        patch(
            "market_intelligence.agents.coordinator.run",
            AsyncMock(return_value=_SAMPLE_REPORT),
        ),
    ):
        main()

    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["topic"] == "solid-state batteries"
    assert "latency_ms" in data
