from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from anthropic.types import Message, TextBlock
from pytest_mock import MockerFixture

from evals import runner
from market_intelligence.agents import web_search
from market_intelligence.models import Finding

__all__: list[str] = []


async def test_request_synthesis_sends_the_agent_request_and_returns_it_unrepaired(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    response = Message.model_construct(content=[], stop_reason="end_turn")
    create = AsyncMock(return_value=response)
    mock_anthropic_client.return_value.messages.create = create

    result = await runner.request_synthesis("batteries", sample_findings, ["a gap"])

    assert result is response
    mock_anthropic_client.assert_called_once_with(max_retries=0)
    request = create.await_args_list[0].kwargs
    assert request["tools"] == [runner.SYNTHESIS_TOOL]
    assert request["tool_choice"] == {"type": "tool", "name": runner.SYNTHESIS_TOOL_NAME}
    assert "a gap" in request["messages"][0]["content"]


async def test_request_web_search_sends_the_agent_prompt_and_returns_raw_output(
    mock_anthropic_client: MagicMock,
) -> None:
    content = [TextBlock(type="text", text="```json\n{}\n```")]
    create = AsyncMock(return_value=Message.model_construct(content=content, stop_reason="x"))
    mock_anthropic_client.return_value.messages.create = create

    output = await runner.request_web_search("batteries")

    assert output == runner.ModelOutput(text="```json\n{}\n```", stop_reason="x")
    mock_anthropic_client.assert_called_once_with(max_retries=0)
    assert create.await_args_list[0].kwargs["system"] == runner.WEB_SEARCH_SYSTEM_PROMPT


def test_web_search_timeout_seconds_follows_the_agent_setting(mocker: MockerFixture) -> None:
    mocker.patch.object(web_search, "SUBAGENT_TIMEOUT_SECONDS", 7)

    assert runner.web_search_timeout_seconds() == 7.0


@pytest.mark.parametrize("stop_reason", ["max_tokens", "pause_turn"])
def test_incomplete_stop_reasons_cover_cut_off_answers(stop_reason: str) -> None:
    assert stop_reason in runner.INCOMPLETE_STOP_REASONS


def test_extract_findings_list_text_without_findings_raises() -> None:
    with pytest.raises(ValueError, match="findings"):
        runner.extract_findings_list("no JSON here")


def test_failure_type_for_unrecognised_error_is_parse_error() -> None:
    assert runner.failure_type_for(KeyError("x")) == "parse_error"
