from __future__ import annotations

import asyncio
import json
import logging
from typing import Final

import anthropic

from ..config import MODEL, SUBAGENT_TIMEOUT_SECONDS
from ..instrumentation import timed
from ..models import FailureType, Finding, SubagentError, SubagentResult

__all__ = ["run"]

logger = logging.getLogger(__name__)

_MAX_TOKENS: Final = 4096
_WEB_SEARCH_TOOL: Final[anthropic.types.ToolUnionParam] = {
    "type": "web_search_20250305",
    "name": "web_search",
}
_SYSTEM_PROMPT: Final = (
    "You are a market intelligence researcher. Use web search to find recent, credible "
    "information about the technology topic provided. Return your findings as a JSON object:\n"
    '{"findings": [{"claim": "...", "evidence_excerpt": "...", "source_url": "...", '
    '"publication_date": "YYYY-MM-DD or unknown", '
    '"credibility_label": "established|contested|unverified"}]}\n'
    "Return ONLY the JSON object with no surrounding text."
)


def _error_result(topic: str, failure_type: FailureType) -> SubagentResult:
    return SubagentResult(error=SubagentError(failure_type=failure_type, attempted_query=topic))


def _parse_findings(raw_text: str) -> list[Finding]:
    data = json.loads(raw_text)
    return [Finding(**item) for item in data.get("findings", [])]


async def _call_model(client: anthropic.AsyncAnthropic, topic: str) -> str:
    response = await asyncio.wait_for(
        client.messages.create(
            model=MODEL,
            max_tokens=_MAX_TOKENS,
            system=_SYSTEM_PROMPT,
            tools=[_WEB_SEARCH_TOOL],
            messages=[{"role": "user", "content": f"Research market intelligence for: {topic}"}],
        ),
        timeout=float(SUBAGENT_TIMEOUT_SECONDS),
    )
    text_parts = [block.text for block in response.content if block.type == "text"]
    return "\n".join(text_parts).strip()


async def _search(topic: str) -> SubagentResult:
    client = anthropic.AsyncAnthropic()
    try:
        raw_text = await _call_model(client, topic)
        return SubagentResult(findings=_parse_findings(raw_text) if raw_text else [])
    except (TimeoutError, anthropic.APITimeoutError):
        return _error_result(topic, "timeout")
    except anthropic.APIError as exc:
        logger.warning("API error for web_search query %r: %s", topic, exc)
        return _error_result(topic, "api_error")
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        logger.warning("Failed to parse web_search response for %r: %s", topic, exc)
        return _error_result(topic, "parse_error")


async def run(topic: str) -> SubagentResult:
    """Gather hype claims for ``topic`` via Claude's built-in web search tool.

    Never raises for API/timeout/parse failures; they are returned as ``SubagentError``.
    """
    async with timed() as elapsed:
        result = await _search(topic)
    return result.model_copy(update={"duration_ms": elapsed[0]})
