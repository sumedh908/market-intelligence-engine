from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Mapping
from unittest.mock import AsyncMock, MagicMock

import anthropic
import httpx
import pytest
from pytest_mock import MockerFixture

from market_intelligence.agents import web_search
from market_intelligence.config import WEB_SEARCH_MAX_CONTINUATIONS
from market_intelligence.models import SubagentResult

__all__: list[str] = []

_FINDING = {
    "claim": "EV adoption is growing rapidly.",
    "evidence_excerpt": "Global EV sales hit record highs in 2024.",
    "source_url": "https://example.com/ev-2024",
    "publication_date": "2024-03-01",
    "credibility_label": "established",
}
_SECOND_FINDING = {
    "claim": "Charging networks lag behind.",
    "evidence_excerpt": "Analysts note a charger shortage.",
    "source_url": "https://example.com/chargers",
}
_UNSOURCED_FINDING = {"claim": "No source at all.", "evidence_excerpt": "Nothing to cite."}
_LONG_RETRY_AFTER_SECONDS = "9999"


def _make_response(texts: list[str], stop_reason: str = "end_turn") -> MagicMock:
    blocks = []
    for text in texts:
        block = MagicMock()
        block.type = "text"
        block.text = text
        blocks.append(block)
    response = MagicMock()
    response.content = blocks
    response.stop_reason = stop_reason
    return response


def _make_text_response(json_data: Mapping[str, object]) -> MagicMock:
    return _make_response([json.dumps(json_data)])


def _status_error(
    error_class: type[anthropic.APIStatusError], status: int, retry_after: str | None = None
) -> anthropic.APIStatusError:
    headers = {"retry-after": retry_after} if retry_after is not None else {}
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx.Response(status, headers=headers, request=request)
    return error_class("error", response=response, body=None)


@pytest.fixture(autouse=True)
def sleep_mock(mocker: MockerFixture) -> AsyncMock:
    """Make retry backoff instant and observable."""
    return mocker.patch("market_intelligence.agents._retry._sleep", new=AsyncMock())


@pytest.mark.asyncio
async def test_run_returns_subagent_result(mock_anthropic_client: MagicMock) -> None:
    """run() should return a SubagentResult instance on success."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_text_response({"findings": [_FINDING]})
    )

    result = await web_search.run("electric vehicles")

    assert isinstance(result, SubagentResult)
    assert len(result.findings) == 1
    assert result.error is None
    assert result.findings[0].claim == "EV adoption is growing rapidly."


@pytest.mark.asyncio
async def test_run_zero_results_no_error(mock_anthropic_client: MagicMock) -> None:
    """run() with a topic that yields no hits returns an empty findings list without error."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_text_response({"findings": []})
    )

    result = await web_search.run("extremely obscure niche topic xyzzy")

    assert result.findings == []
    assert result.error is None


@pytest.mark.asyncio
async def test_run_sets_max_uses_and_disables_sdk_retries(
    mock_anthropic_client: MagicMock,
) -> None:
    """The web search tool is capped and the SDK's own retries are off (policy is shared)."""
    create = AsyncMock(return_value=_make_text_response({"findings": []}))
    mock_anthropic_client.return_value.messages.create = create

    await web_search.run("anything")

    assert create.await_args is not None
    assert create.await_args.kwargs["tools"][0]["max_uses"] > 0
    mock_anthropic_client.assert_called_once_with(max_retries=0)


@pytest.mark.asyncio
async def test_run_parses_json_in_fence_across_text_blocks(
    mock_anthropic_client: MagicMock,
) -> None:
    """A ```json fence split over several text blocks, after prose, still parses."""
    payload = json.dumps({"findings": [_FINDING, _SECOND_FINDING]}, indent=2)
    texts = ["Here is what I found.", f"```json\n{payload}\n```", "Hope that helps!"]
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_response(texts)
    )

    result = await web_search.run("electric vehicles")

    assert result.error is None
    assert [f.claim for f in result.findings] == [_FINDING["claim"], _SECOND_FINDING["claim"]]


@pytest.mark.asyncio
async def test_run_parses_json_preceded_by_prose(mock_anthropic_client: MagicMock) -> None:
    """A bare JSON object after explanatory prose (with stray braces) is extracted."""
    text = f"Results {{in brief}}: {json.dumps({'findings': [_FINDING]})} Thanks."
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_response([text])
    )

    result = await web_search.run("electric vehicles")

    assert result.error is None
    assert len(result.findings) == 1


@pytest.mark.asyncio
async def test_run_drops_invalid_finding_and_keeps_the_rest(
    mock_anthropic_client: MagicMock,
) -> None:
    """A finding with neither source_url nor document_name is dropped, others are kept."""
    payload = {"findings": [_FINDING, _UNSOURCED_FINDING, "not an object", _SECOND_FINDING]}
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_text_response(payload)
    )

    result = await web_search.run("electric vehicles")

    assert result.error is None
    assert [f.claim for f in result.findings] == [_FINDING["claim"], _SECOND_FINDING["claim"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ['[{"claim": "x"}]', "42", '"just a string"', '{"other": 1}'])
async def test_run_non_object_json_returns_parse_error(
    mock_anthropic_client: MagicMock, text: str
) -> None:
    """Top-level arrays, scalars or objects without findings are a parse_error, not a raise."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_response([text])
    )

    result = await web_search.run("blockchain")

    assert result.error is not None
    assert result.error.failure_type == "parse_error"


@pytest.mark.asyncio
async def test_run_parse_error_returns_error(mock_anthropic_client: MagicMock) -> None:
    """Malformed API response causes run() to return failure_type='parse_error'."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_response(["This is not valid JSON { broken ]["])
    )

    result = await web_search.run("blockchain")

    assert result.error is not None
    assert result.error.failure_type == "parse_error"


@pytest.mark.asyncio
async def test_run_max_tokens_keeps_parseable_findings_as_partial(
    mock_anthropic_client: MagicMock,
) -> None:
    """A response cut off by max_tokens reports an error but keeps findings that parsed."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_response([json.dumps({"findings": [_FINDING]})], "max_tokens")
    )

    result = await web_search.run("electric vehicles")

    assert result.findings == []
    assert result.error is not None
    assert result.error.failure_type == "parse_error"
    assert [f.claim for f in result.error.partial_results] == [_FINDING["claim"]]


@pytest.mark.asyncio
async def test_run_max_tokens_with_truncated_json_has_no_partial_results(
    mock_anthropic_client: MagicMock,
) -> None:
    """Truncated JSON that cannot be parsed yields an error with empty partial_results."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_response(['{"findings": [{"claim": "cut'], "max_tokens")
    )

    result = await web_search.run("electric vehicles")

    assert result.error is not None
    assert result.error.partial_results == []


@pytest.mark.asyncio
async def test_run_pause_turn_resumes_and_parses_final_answer(
    mock_anthropic_client: MagicMock,
) -> None:
    """A paused server-tool turn is resumed with the assistant content echoed back."""
    paused = _make_response(["Searching..."], "pause_turn")
    final = _make_text_response({"findings": [_FINDING]})
    create = AsyncMock(side_effect=[paused, final])
    mock_anthropic_client.return_value.messages.create = create

    result = await web_search.run("electric vehicles")

    assert result.error is None
    assert len(result.findings) == 1
    assert create.await_count == 2
    second_messages = create.await_args_list[1].kwargs["messages"]
    assert second_messages[-1]["role"] == "assistant"


@pytest.mark.asyncio
async def test_run_pause_turn_never_finishing_is_partial_error(
    mock_anthropic_client: MagicMock,
) -> None:
    """If the turn keeps pausing, resuming stops and the result is an error, not a hang."""
    create = AsyncMock(return_value=_make_response(["Still searching"], "pause_turn"))
    mock_anthropic_client.return_value.messages.create = create

    result = await web_search.run("electric vehicles")

    assert result.error is not None
    assert result.error.failure_type == "parse_error"
    assert create.await_count == WEB_SEARCH_MAX_CONTINUATIONS + 1


@pytest.mark.asyncio
async def test_run_timeout_returns_error(mock_anthropic_client: MagicMock) -> None:
    """When the API call times out, run() returns SubagentResult with failure_type='timeout'."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(side_effect=TimeoutError())

    result = await web_search.run("quantum computing")

    assert result.error is not None
    assert result.error.failure_type == "timeout"
    assert result.error.attempted_query == "quantum computing"


@pytest.mark.asyncio
async def test_run_slow_call_exceeding_timeout_returns_timeout(
    mock_anthropic_client: MagicMock, mocker: MockerFixture
) -> None:
    """A call that outlives SUBAGENT_TIMEOUT_SECONDS is cancelled and reported as a timeout."""
    mocker.patch.object(web_search, "SUBAGENT_TIMEOUT_SECONDS", 0.01)

    async def _never_returns(**_: object) -> MagicMock:
        await asyncio.sleep(5)
        return _make_text_response({"findings": []})

    mock_anthropic_client.return_value.messages.create = _never_returns

    result = await web_search.run("quantum computing")

    assert result.error is not None
    assert result.error.failure_type == "timeout"


@pytest.mark.asyncio
async def test_run_api_timeout_error_returns_timeout_without_retry(
    mock_anthropic_client: MagicMock, sleep_mock: AsyncMock
) -> None:
    """anthropic.APITimeoutError maps to 'timeout' and is not retried."""
    create = AsyncMock(side_effect=anthropic.APITimeoutError(request=MagicMock()))
    mock_anthropic_client.return_value.messages.create = create

    result = await web_search.run("solid-state batteries 2026")

    assert result.error is not None
    assert result.error.failure_type == "timeout"
    assert result.findings == []
    assert create.await_count == 1
    sleep_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_api_status_error_returns_error(mock_anthropic_client: MagicMock) -> None:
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
async def test_run_client_error_is_not_retried(
    mock_anthropic_client: MagicMock, sleep_mock: AsyncMock
) -> None:
    """A 400 is a caller bug: reported as api_error after a single attempt."""
    create = AsyncMock(side_effect=_status_error(anthropic.BadRequestError, 400))
    mock_anthropic_client.return_value.messages.create = create

    result = await web_search.run("AI chips")

    assert result.error is not None
    assert result.error.failure_type == "api_error"
    assert create.await_count == 1
    sleep_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_server_error_retries_once_then_api_error(
    mock_anthropic_client: MagicMock, sleep_mock: AsyncMock
) -> None:
    """A persistent 5xx is retried exactly once, then reported as api_error."""
    create = AsyncMock(side_effect=_status_error(anthropic.InternalServerError, 500))
    mock_anthropic_client.return_value.messages.create = create

    result = await web_search.run("AI chips")

    assert result.error is not None
    assert result.error.failure_type == "api_error"
    assert create.await_count == 2
    sleep_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_connection_error_returns_network_error(
    mock_anthropic_client: MagicMock,
) -> None:
    """APIConnectionError becomes network_error after the retry budget is spent."""
    create = AsyncMock(side_effect=anthropic.APIConnectionError(request=MagicMock()))
    mock_anthropic_client.return_value.messages.create = create

    result = await web_search.run("AI chips")

    assert result.error is not None
    assert result.error.failure_type == "network_error"
    assert create.await_count == 2


@pytest.mark.asyncio
async def test_run_rate_limit_retries_with_backoff_then_rate_limited(
    mock_anthropic_client: MagicMock, sleep_mock: AsyncMock
) -> None:
    """A persistent 429 is retried once after the initial backoff, then rate_limited."""
    create = AsyncMock(side_effect=_status_error(anthropic.RateLimitError, 429))
    mock_anthropic_client.return_value.messages.create = create

    result = await web_search.run("AI chips")

    assert result.error is not None
    assert result.error.failure_type == "rate_limited"
    assert create.await_count == 2
    sleep_mock.assert_awaited_once_with(1.0)


@pytest.mark.asyncio
async def test_run_rate_limit_with_long_retry_after_gives_up_at_once(
    mock_anthropic_client: MagicMock, sleep_mock: AsyncMock
) -> None:
    """A Retry-After beyond the remaining timeout is not waited for."""
    error = _status_error(anthropic.RateLimitError, 429, _LONG_RETRY_AFTER_SECONDS)
    create = AsyncMock(side_effect=error)
    mock_anthropic_client.return_value.messages.create = create

    result = await web_search.run("AI chips")

    assert result.error is not None
    assert result.error.failure_type == "rate_limited"
    assert create.await_count == 1
    sleep_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_recovers_when_retry_succeeds(
    mock_anthropic_client: MagicMock, sleep_mock: AsyncMock
) -> None:
    """A 429 followed by a good response yields findings with no error."""
    create = AsyncMock(
        side_effect=[
            _status_error(anthropic.RateLimitError, 429, "2"),
            _make_text_response({"findings": [_FINDING]}),
        ]
    )
    mock_anthropic_client.return_value.messages.create = create

    result = await web_search.run("AI chips")

    assert result.error is None
    assert len(result.findings) == 1
    sleep_mock.assert_awaited_once_with(2.0)


@pytest.mark.asyncio
async def test_run_populates_duration_ms(mock_anthropic_client: MagicMock) -> None:
    """duration_ms is recorded so sequential_equivalent latency is meaningful."""

    async def _slow_response(**_: object) -> MagicMock:
        await asyncio.sleep(0.01)
        return _make_text_response({"findings": []})

    mock_anthropic_client.return_value.messages.create = _slow_response

    result = await web_search.run("anything")

    assert result.duration_ms > 0


@pytest.mark.asyncio
async def test_run_max_tokens_with_truncated_json_logs_why_no_partial_results(
    mock_anthropic_client: MagicMock, caplog: pytest.LogCaptureFixture
) -> None:
    """When partial recovery fails, the reason is logged at WARNING instead of swallowed."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_response(['{"findings": [{"claim": "cut'], "max_tokens")
    )

    with caplog.at_level(logging.WARNING, logger="market_intelligence.agents.web_search"):
        await web_search.run("electric vehicles")

    assert any("no partial findings recovered" in record.getMessage() for record in caplog.records)


@pytest.mark.asyncio
async def test_run_closes_the_anthropic_client(mock_anthropic_client: MagicMock) -> None:
    """The client is used as an async context manager so its connections are released."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_text_response({"findings": []})
    )

    await web_search.run("electric vehicles")

    mock_anthropic_client.return_value.__aexit__.assert_awaited_once()
