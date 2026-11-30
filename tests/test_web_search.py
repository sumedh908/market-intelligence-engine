from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import anthropic
import pytest

from market_intelligence.agents import web_search
from market_intelligence.models import SubagentResult

__all__: list[str] = []


def _make_text_response(json_data: dict) -> MagicMock:  # type: ignore[type-arg]
    mock_block = MagicMock()
    mock_block.type = "text"
    mock_block.text = json.dumps(json_data)
    mock_response = MagicMock()
    mock_response.content = [mock_block]
    return mock_response


@pytest.mark.asyncio
async def test_run_returns_subagent_result(mock_anthropic_client) -> None:
    """run() should return a SubagentResult instance on success."""
    payload = {
        "findings": [
            {
                "claim": "EV adoption is growing rapidly.",
                "evidence_excerpt": "Global EV sales hit record highs in 2024.",
                "source_url": "https://example.com/ev-2024",
                "publication_date": "2024-03-01",
                "credibility_label": "established",
            }
        ]
    }
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_text_response(payload)
    )

    result = await web_search.run("electric vehicles")

    assert isinstance(result, SubagentResult)
    assert len(result.findings) == 1
    assert result.error is None
    assert result.findings[0].claim == "EV adoption is growing rapidly."


@pytest.mark.asyncio
async def test_run_zero_results_no_error(mock_anthropic_client) -> None:
    """run() with a topic that yields no hits returns an empty findings list without error."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_text_response({"findings": []})
    )

    result = await web_search.run("extremely obscure niche topic xyzzy")

    assert result.findings == []
    assert result.error is None


@pytest.mark.asyncio
async def test_run_timeout_returns_error(mock_anthropic_client) -> None:
    """When the API call times out, run() returns SubagentResult with failure_type='timeout'."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(side_effect=TimeoutError())

    result = await web_search.run("quantum computing")

    assert result.error is not None
    assert result.error.failure_type == "timeout"
    assert result.error.attempted_query == "quantum computing"


@pytest.mark.asyncio
async def test_run_parse_error_returns_error(mock_anthropic_client) -> None:
    """Malformed API response causes run() to return failure_type='parse_error'."""
    mock_block = MagicMock()
    mock_block.type = "text"
    mock_block.text = "This is not valid JSON { broken ]["
    mock_response = MagicMock()
    mock_response.content = [mock_block]
    mock_anthropic_client.return_value.messages.create = AsyncMock(return_value=mock_response)

    result = await web_search.run("blockchain")

    assert result.error is not None
    assert result.error.failure_type == "parse_error"


@pytest.mark.asyncio
async def test_run_api_status_error_returns_error(mock_anthropic_client) -> None:
    """A non-200 API status causes run() to return failure_type='api_error'."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        side_effect=anthropic.APIStatusError(
            "Internal server error",
            response=MagicMock(),
            body=None,
        )
    )

    result = await web_search.run("AI chips")

    assert result.error is not None
    assert result.error.failure_type == "api_error"


@pytest.mark.asyncio
async def test_run_api_timeout_error_returns_timeout(mock_anthropic_client) -> None:
    """anthropic.APITimeoutError maps to failure_type='timeout', not an unhandled raise."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        side_effect=anthropic.APITimeoutError(request=MagicMock())
    )

    result = await web_search.run("solid-state batteries 2026")

    assert result.error is not None
    assert result.error.failure_type == "timeout"
    assert result.findings == []


@pytest.mark.asyncio
async def test_run_populates_duration_ms(mock_anthropic_client) -> None:
    """duration_ms is recorded so sequential_equivalent latency is meaningful."""

    async def _slow_response(**_: object) -> MagicMock:
        await asyncio.sleep(0.01)
        return _make_text_response({"findings": []})

    mock_anthropic_client.return_value.messages.create = _slow_response

    result = await web_search.run("anything")

    assert result.duration_ms > 0
