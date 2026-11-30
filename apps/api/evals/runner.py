"""The one place the evals reach into the agents' private members.

The evals call the agents' internals instead of ``run()``, which repairs model output and would
hide a prompt regression. Renaming anything referenced here breaks only this module;
``make typecheck`` covers this directory.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

import anthropic
from anthropic.types import Message

from market_intelligence.agents import synthesis, web_search
from market_intelligence.models import FailureType, Finding

__all__ = [
    "INCOMPLETE_STOP_REASONS",
    "SYNTHESIS_GAPS_HEADING",
    "SYNTHESIS_TOOL",
    "SYNTHESIS_TOOL_NAME",
    "WEB_SEARCH_SYSTEM_PROMPT",
    "ModelOutput",
    "extract_findings_list",
    "failure_type_for",
    "request_synthesis",
    "request_web_search",
    "web_search_timeout_seconds",
]

SYNTHESIS_TOOL: Final = synthesis._SYNTHESIS_TOOL
SYNTHESIS_TOOL_NAME: Final = synthesis._TOOL_NAME
SYNTHESIS_GAPS_HEADING: Final = synthesis._GAPS_HEADING
WEB_SEARCH_SYSTEM_PROMPT: Final = web_search._SYSTEM_PROMPT
# Stop reasons that mean the web search answer was cut off.
INCOMPLETE_STOP_REASONS: Final = (web_search._STOP_MAX_TOKENS, web_search._STOP_PAUSE_TURN)

# The web search response text and stop reason, before the agent parses them.
ModelOutput = web_search._ModelOutput


def _client() -> anthropic.AsyncAnthropic:
    """Build a client the way the agents do: their shared retry policy owns retrying."""
    return anthropic.AsyncAnthropic(max_retries=0)


async def request_synthesis(
    topic: str, findings: Sequence[Finding], coverage_gaps: Sequence[str]
) -> Message:
    """Send the synthesis agent's own request to the model (billed).

    Args:
        topic: The researched topic.
        findings: Input findings to synthesize.
        coverage_gaps: Gap messages the report must list.

    Returns:
        The unrepaired model response.

    Raises:
        TimeoutError: If the call exceeds the agent's timeout.
        anthropic.APIError: If the API call fails after the agent's retries.
    """
    async with _client() as client:
        return await synthesis._create(client, topic, list(findings), coverage_gaps)


async def request_web_search(topic: str) -> ModelOutput:
    """Send the web search agent's own request to the model (billed).

    No overall time limit applies here; wrap the call in ``asyncio.wait_for`` with
    :func:`web_search_timeout_seconds`, as the agent does.

    Args:
        topic: The topic to research.

    Returns:
        The response text and stop reason, unparsed.

    Raises:
        TimeoutError: If a retry cannot fit in the agent's timeout.
        anthropic.APIError: If the API call fails after the agent's retries.
    """
    async with _client() as client:
        return await web_search._call_model(client, topic)


def web_search_timeout_seconds() -> float:
    """Return the agent's time limit for one web search (``SUBAGENT_TIMEOUT_SECONDS``)."""
    return web_search._timeout_seconds()


def extract_findings_list(text: str) -> list[object]:
    """Read the ``findings`` list with the agent's lenient parser.

    Args:
        text: Model response text, possibly fenced or wrapped in prose.

    Returns:
        The raw, unvalidated findings.

    Raises:
        ValueError: If the text holds no JSON object with a ``findings`` list.
    """
    return web_search._extract_findings_list(text)


def failure_type_for(error: Exception) -> FailureType:
    """Return the web search agent's failure type for ``error``.

    Args:
        error: An exception raised by the model call. The agent reports any type it does not
            recognise as ``parse_error``.

    Returns:
        The failure type the agent would record.
    """
    return web_search._failure_for(error)
