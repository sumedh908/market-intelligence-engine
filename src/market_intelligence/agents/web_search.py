from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Final, cast

import anthropic
from anthropic.types import ContentBlockParam, MessageParam, ToolUnionParam
from pydantic import ValidationError

from ..config import (
    MODEL,
    SUBAGENT_TIMEOUT_SECONDS,
    WEB_SEARCH_MAX_CONTINUATIONS,
    WEB_SEARCH_MAX_USES,
)
from ..instrumentation import timed
from ..models import FailureType, Finding, SubagentError, SubagentResult
from ._retry import anthropic_retry_info, retry_async

__all__ = ["run"]

logger = logging.getLogger(__name__)

_MAX_TOKENS: Final = 4096
_STOP_MAX_TOKENS: Final = "max_tokens"
_STOP_PAUSE_TURN: Final = "pause_turn"
_FINDINGS_KEY: Final = "findings"
_FENCE_PATTERN: Final = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_OBJECT_START_PATTERN: Final = re.compile(r"\{")
_WEB_SEARCH_TOOL: Final[ToolUnionParam] = {
    "type": "web_search_20250305",
    "name": "web_search",
    "max_uses": WEB_SEARCH_MAX_USES,
}
_SYSTEM_PROMPT: Final = (
    "You are a market intelligence researcher. Use web search to find recent, credible "
    "information about the technology topic provided. Return your findings as a JSON object:\n"
    '{"findings": [{"claim": "...", "evidence_excerpt": "...", "source_url": "...", '
    '"publication_date": "YYYY-MM-DD or unknown", '
    '"credibility_label": "established|contested|unverified"}]}\n'
    "Return ONLY the JSON object with no surrounding text."
)


@dataclass(frozen=True)
class _ModelOutput:
    text: str
    stop_reason: str | None


def _error_result(
    topic: str, failure_type: FailureType, partial: list[Finding] | None = None
) -> SubagentResult:
    error = SubagentError(
        failure_type=failure_type, attempted_query=topic, partial_results=partial or []
    )
    return SubagentResult(error=error)


def _json_candidates(text: str) -> Iterator[object]:
    """Yield JSON values found in ``text``: the whole text, fenced blocks, then embedded objects."""
    for candidate in [text, *_FENCE_PATTERN.findall(text)]:
        try:
            yield json.loads(candidate.strip())
        except json.JSONDecodeError:
            continue
    decoder = json.JSONDecoder()
    for match in _OBJECT_START_PATTERN.finditer(text):
        try:
            value, _ = decoder.raw_decode(text, match.start())
        except json.JSONDecodeError:
            continue
        yield value


def _extract_findings_list(text: str) -> list[object]:
    """Return the raw ``findings`` list from fenced or prose-wrapped model text.

    Raises:
        ValueError: If no JSON object with a ``findings`` list can be found.
    """
    for value in _json_candidates(text):
        if isinstance(value, dict) and isinstance(value.get(_FINDINGS_KEY), list):
            return cast("list[object]", value[_FINDINGS_KEY])
    raise ValueError("no JSON object with a 'findings' list in the model response")


def _parse_findings(text: str) -> list[Finding]:
    """Parse model text into findings, dropping (and counting) invalid items.

    Raises:
        ValueError: If the text holds no usable findings object.
    """
    findings: list[Finding] = []
    dropped = 0
    for item in _extract_findings_list(text):
        try:
            findings.append(Finding.model_validate(item))
        except ValidationError:
            dropped += 1
    if dropped:
        logger.warning("web_search: dropped %d invalid finding(s), kept %d", dropped, len(findings))
    return findings


def _text_of(content: Iterable[anthropic.types.ContentBlock]) -> str:
    """Concatenate every text block; tool-use and search-result blocks are skipped."""
    return "\n".join(block.text for block in content if block.type == "text")


def _timeout_seconds() -> float:
    """Read the subagent timeout at call time so it can be overridden after import."""
    return float(SUBAGENT_TIMEOUT_SECONDS)


async def _create(
    client: anthropic.AsyncAnthropic, messages: list[MessageParam]
) -> anthropic.types.Message:
    return await retry_async(
        lambda: client.messages.create(
            model=MODEL,
            max_tokens=_MAX_TOKENS,
            system=_SYSTEM_PROMPT,
            tools=[_WEB_SEARCH_TOOL],
            messages=messages,
        ),
        anthropic_retry_info,
        timeout_seconds=_timeout_seconds(),
    )


async def _call_model(client: anthropic.AsyncAnthropic, topic: str) -> _ModelOutput:
    """Call the model, resuming paused turns a bounded number of times."""
    messages: list[MessageParam] = [
        {"role": "user", "content": f"Research market intelligence for: {topic}"}
    ]
    texts: list[str] = []
    stop_reason: str | None = None
    for _ in range(WEB_SEARCH_MAX_CONTINUATIONS + 1):
        response = await _create(client, messages)
        texts.append(_text_of(response.content))
        stop_reason = response.stop_reason
        if stop_reason != _STOP_PAUSE_TURN:
            break
        assistant_content = cast("list[ContentBlockParam]", response.content)
        messages = [*messages, {"role": "assistant", "content": assistant_content}]
    return _ModelOutput(text="\n".join(texts).strip(), stop_reason=stop_reason)


def _result_from_output(topic: str, output: _ModelOutput) -> SubagentResult:
    """Turn model output into a result; an incomplete response keeps what parsed as partial."""
    is_incomplete = output.stop_reason in (_STOP_MAX_TOKENS, _STOP_PAUSE_TURN)
    if is_incomplete:
        logger.warning("web_search: incomplete response (stop_reason=%s)", output.stop_reason)
        try:
            partial = _parse_findings(output.text) if output.text else []
        except ValueError as exc:
            logger.warning("web_search: no partial findings recovered: %s", exc)
            partial = []
        return _error_result(topic, "parse_error", partial)
    return SubagentResult(findings=_parse_findings(output.text) if output.text else [])


def _failure_for(exc: Exception) -> FailureType:
    """Map an expected exception to its failure type; unparseable content is a parse error."""
    if isinstance(exc, TimeoutError | anthropic.APITimeoutError):
        return "timeout"
    if isinstance(exc, anthropic.RateLimitError):
        return "rate_limited"
    if isinstance(exc, anthropic.APIConnectionError):
        return "network_error"
    if isinstance(exc, anthropic.APIError):
        return "api_error"
    return "parse_error"


async def _search(topic: str) -> SubagentResult:
    # max_retries=0: the shared retry policy owns retrying, so the SDK must not add its own.
    async with anthropic.AsyncAnthropic(max_retries=0) as client:
        try:
            output = await asyncio.wait_for(_call_model(client, topic), timeout=_timeout_seconds())
            return _result_from_output(topic, output)
        except (TimeoutError, anthropic.APIError, ValueError, TypeError) as exc:
            failure = _failure_for(exc)
            logger.warning("web_search failed for %r: %s (%s)", topic, failure, type(exc).__name__)
            return _error_result(topic, failure)


async def run(topic: str) -> SubagentResult:
    """Gather hype claims for ``topic`` via Claude's built-in web search tool.

    Never raises for API/timeout/parse failures; they are returned as ``SubagentError`` with
    a ``timeout``, ``rate_limited``, ``network_error``, ``api_error`` or ``parse_error`` type.
    Output cut short by ``max_tokens`` keeps any parseable findings as ``partial_results``.

    Args:
        topic: The technology topic to research.

    Returns:
        A result holding the parsed findings, or a ``SubagentError`` describing the failure.
        ``duration_ms`` is set in both cases.
    """
    async with timed() as elapsed:
        result = await _search(topic)
    return result.model_copy(update={"duration_ms": elapsed[0]})
