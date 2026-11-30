from __future__ import annotations

import json
import sys
from unittest.mock import AsyncMock, MagicMock

import anthropic
import httpx
import pytest
from anthropic.types import ContentBlock, Message, TextBlock, ToolUseBlock, Usage
from fastapi.testclient import TestClient
from pytest_mock import MockerFixture

from market_intelligence.agents import academic
from market_intelligence.agents.academic import PATENTS_UNAVAILABLE_GAP, RateLimiter
from market_intelligence.api import create_app
from market_intelligence.cli import main

__all__: list[str] = []

_TOPIC = "solid-state batteries"
_ARXIV_HOST = "export.arxiv.org"
_WEB_CLAIM = "Vendor X claims 500 Wh/kg cells ship in 2026."
_ARXIV_TITLE = "Solid-State Electrolyte Advances"
_REPORT_TITLE = "# Solid-State Batteries"
_ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"

_WEB_SEARCH_PAYLOAD = {
    "findings": [
        {
            "claim": _WEB_CLAIM,
            "evidence_excerpt": "Press release announcing volume production.",
            "source_url": "https://vendor-x.example/press",
            "publication_date": "2025-06-01",
            "credibility_label": "unverified",
        }
    ]
}

_ARXIV_XML = f"""\
<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>{_ARXIV_TITLE}</title>
    <summary>Lab-scale cells reach 350 Wh/kg; scale-up remains unproven.</summary>
    <published>2025-03-01T00:00:00Z</published>
    <link href="https://arxiv.org/abs/2503.00001" rel="alternate" type="text/html"/>
  </entry>
</feed>"""

_SYNTHESIS_MARKDOWN = (
    f"{_REPORT_TITLE}\n\n"
    "## Hype Claims\n"
    f"- {_WEB_CLAIM}\n\n"
    "## Reality Check\n"
    f"- {_ARXIV_TITLE}: 350 Wh/kg at lab scale.\n\n"
    "## Contested Findings\n"
    "- 500 vs 350 Wh/kg.\n"
)


def _message(*blocks: ContentBlock) -> Message:
    return Message(
        id="msg_test",
        type="message",
        role="assistant",
        model="claude-test",
        content=list(blocks),
        stop_reason="end_turn",
        stop_sequence=None,
        usage=Usage(input_tokens=1, output_tokens=1),
    )


def _web_search_message() -> Message:
    return _message(TextBlock(type="text", text=json.dumps(_WEB_SEARCH_PAYLOAD)))


def _synthesis_message() -> Message:
    annotated = [
        {**_WEB_SEARCH_PAYLOAD["findings"][0], "credibility_label": "contested"},
        {
            "claim": _ARXIV_TITLE,
            "evidence_excerpt": "Lab-scale cells reach 350 Wh/kg.",
            "source_url": "https://arxiv.org/abs/2503.00001",
            "credibility_label": "contested",
        },
    ]
    tool_input: dict[str, object] = {
        "markdown_report": _SYNTHESIS_MARKDOWN,
        "annotated_findings": annotated,
    }
    return _message(
        ToolUseBlock(type="tool_use", id="toolu_test", name="synthesis_result", input=tool_input)
    )


class _FakeAnthropic:
    """Routes Claude calls by shape: a forced tool choice is synthesis, otherwise web search."""

    def __init__(self, synthesis_error: Exception | None = None) -> None:
        self._synthesis_error = synthesis_error
        self.create = AsyncMock(side_effect=self._respond)

    async def _respond(self, **kwargs: object) -> Message:
        if "tool_choice" not in kwargs:
            return _web_search_message()
        if self._synthesis_error is not None:
            raise self._synthesis_error
        return _synthesis_message()


def _install_fake_anthropic(
    mocker: MockerFixture, synthesis_error: Exception | None = None
) -> _FakeAnthropic:
    fake = _FakeAnthropic(synthesis_error)
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.messages.create = fake.create
    mocker.patch("anthropic.AsyncAnthropic", return_value=client)
    return fake


def _install_fake_http(mocker: MockerFixture) -> None:
    """Serve arXiv from memory; any other host fails the test rather than touching the network."""
    real_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != _ARXIV_HOST:
            raise AssertionError(f"unexpected network call to {request.url}")
        return httpx.Response(200, text=_ARXIV_XML)

    def make_client(**kwargs: object) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), **kwargs)  # type: ignore[arg-type]

    mocker.patch("httpx.AsyncClient", side_effect=make_client)


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture) -> None:
    """Set a fake key, drop the patents key, remove rate-limit and retry waits."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.delenv("PATENTSVIEW_API_KEY", raising=False)
    mocker.patch.object(academic, "_ARXIV_LIMITER", RateLimiter(0.0))
    mocker.patch("market_intelligence.agents._retry._sleep", new=AsyncMock())


@pytest.fixture()
def fake_anthropic(mocker: MockerFixture) -> _FakeAnthropic:
    _install_fake_http(mocker)
    return _install_fake_anthropic(mocker)


def _run_cli(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    monkeypatch.setattr(sys, "argv", ["market-intelligence", _TOPIC, *args])
    main()


def test_pipeline_cli_prints_markdown_report_with_findings_and_gaps(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_anthropic: _FakeAnthropic,
) -> None:
    """A full mocked run prints the synthesized Markdown including findings and coverage gaps."""
    _run_cli(monkeypatch)

    output = capsys.readouterr().out
    assert _REPORT_TITLE in output
    assert _WEB_CLAIM in output
    assert _ARXIV_TITLE in output
    assert "## Coverage Gaps" in output
    assert PATENTS_UNAVAILABLE_GAP in output
    assert fake_anthropic.create.await_count == 2


def test_pipeline_cli_json_output_holds_annotated_findings(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_anthropic: _FakeAnthropic,
) -> None:
    """--json prints a valid report whose findings carry the synthesis credibility labels."""
    _run_cli(monkeypatch, "--json")

    data = json.loads(capsys.readouterr().out)
    assert data["topic"] == _TOPIC
    assert [finding["credibility_label"] for finding in data["findings"]] == [
        "contested",
        "contested",
    ]
    assert PATENTS_UNAVAILABLE_GAP in data["coverage_gaps"]
    assert data["latency_ms"]["parallel"] >= 0
    assert _REPORT_TITLE in data["markdown_report"]


def test_pipeline_synthesis_failure_still_yields_report_with_gap(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A failed synthesis call still yields the raw findings and notes the failure in the report."""
    _install_fake_http(mocker)
    request = httpx.Request("POST", _ANTHROPIC_URL)
    connection_error = anthropic.APIConnectionError(request=request)
    _install_fake_anthropic(mocker, synthesis_error=connection_error)

    _run_cli(monkeypatch, "--json")

    data = json.loads(capsys.readouterr().out)
    assert "Synthesis failed with a network error" in data["markdown_report"]
    assert len(data["findings"]) == 2


def test_pipeline_api_analyze_returns_report_from_mocked_boundaries(
    fake_anthropic: _FakeAnthropic,
) -> None:
    """POST /analyze runs the real pipeline over mocked SDK/HTTP boundaries."""
    response = TestClient(create_app()).post("/analyze", json={"topic": _TOPIC})

    assert response.status_code == 200
    data = response.json()
    assert data["topic"] == _TOPIC
    assert _REPORT_TITLE in data["markdown_report"]
    assert len(data["findings"]) == 2
