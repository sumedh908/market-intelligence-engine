from __future__ import annotations

import asyncio
import json
import logging

import anthropic

from ..config import MODEL, SUBAGENT_TIMEOUT_SECONDS
from ..models import Finding, SubagentError, SubagentResult

__all__ = ["run"]

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You are a market intelligence researcher. Use web search to find recent, credible information "
    "about the technology topic provided. Return your findings as a JSON object:\n"
    '{"findings": [{"claim": "...", "evidence_excerpt": "...", "source_url": "...", '
    '"publication_date": "YYYY-MM-DD or unknown", '
    '"credibility_label": "established|contested|unverified"}]}\n'
    "Return ONLY the JSON object with no surrounding text."
)


async def run(topic: str) -> SubagentResult:
    client = anthropic.AsyncAnthropic()
    try:
        response = await asyncio.wait_for(
            client.messages.create(
                model=MODEL,
                max_tokens=4096,
                system=_SYSTEM_PROMPT,
                tools=[{"type": "web_search_20250305", "name": "web_search"}],
                messages=[{"role": "user", "content": f"Research market intelligence for: {topic}"}],
            ),
            timeout=float(SUBAGENT_TIMEOUT_SECONDS),
        )
    except asyncio.TimeoutError:
        return SubagentResult(
            error=SubagentError(failure_type="timeout", attempted_query=topic)
        )
    except anthropic.APIStatusError as exc:
        logger.warning("API status error for web_search query %r: %s", topic, exc)
        return SubagentResult(
            error=SubagentError(failure_type="api_error", attempted_query=topic)
        )

    text_parts = [block.text for block in response.content if block.type == "text"]
    raw_text = "\n".join(text_parts).strip()

    if not raw_text:
        return SubagentResult()

    try:
        data = json.loads(raw_text)
        findings = [Finding(**f) for f in data.get("findings", [])]
        return SubagentResult(findings=findings)
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        logger.warning("Failed to parse web_search response for %r: %s", topic, exc)
        return SubagentResult(
            error=SubagentError(failure_type="parse_error", attempted_query=topic)
        )
