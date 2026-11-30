from __future__ import annotations

import asyncio
import logging
import time
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Final

import httpx

from ..config import (
    ARXIV_MIN_INTERVAL_SECONDS,
    SUBAGENT_TIMEOUT_SECONDS,
    get_patentsview_api_key,
)
from ..instrumentation import timed
from ..models import FailureType, Finding, SubagentError, SubagentResult
from ._retry import httpx_retry_info, retry_async

__all__ = [
    "PATENTS_UNAVAILABLE_GAP",
    "RateLimitExceededError",
    "RateLimiter",
    "run",
    "run_with_gaps",
]

logger = logging.getLogger(__name__)

_ARXIV_URL: Final = "https://export.arxiv.org/api/query"
_PATENTS_URL: Final = "https://search.patentsview.org/api/v1/patent/"
_PATENTS_API_KEY_HEADER: Final = "X-Api-Key"
PATENTS_UNAVAILABLE_GAP: Final = "Patent search unavailable — patent coverage may be incomplete"
_PATENTS_FAILED_GAP_TEMPLATE: Final = (
    "Patent search unavailable ({reason}) — patent coverage may be incomplete"
)
_MAX_RESULTS: Final = 5
_EXCERPT_MAX_CHARS: Final = 500
_ISO_DATE_LENGTH: Final = 10  # "YYYY-MM-DD"
_ATOM_NAMESPACES: Final = {"atom": "http://www.w3.org/2005/Atom"}


def _timeout_seconds() -> float:
    """Read the subagent timeout at call time so it can be overridden after import."""
    return float(SUBAGENT_TIMEOUT_SECONDS)


class RateLimitExceededError(Exception):
    """Raised when a request would have to wait longer than its allowed time for a rate slot."""


class RateLimiter:
    """Process-wide async limiter: at most one request per ``min_interval_seconds``.

    Slots are reserved synchronously (no ``await`` between reading and updating state), so
    concurrent coroutines on one event loop are spaced correctly without a lock, and the
    limiter is safe to share across event loops.

    Args:
        min_interval_seconds: Minimum spacing between two granted slots.
        clock: Monotonic time source in seconds; injectable for tests.
        sleep: Async sleep used to wait for a slot; injectable for tests.
    """

    def __init__(
        self,
        min_interval_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._min_interval = min_interval_seconds
        self._clock = clock
        self._sleep = sleep
        self._next_slot = 0.0

    async def wait_turn(self, max_wait_seconds: float) -> None:
        """Wait for the next free slot.

        Args:
            max_wait_seconds: Longest acceptable wait.

        Raises:
            RateLimitExceededError: If the wait would exceed ``max_wait_seconds``; no slot is
                reserved in that case.
        """
        now = self._clock()
        slot = max(now, self._next_slot)
        wait = slot - now
        if wait > max_wait_seconds:
            raise RateLimitExceededError(f"arXiv rate limit: next slot in {wait:.1f}s")
        self._next_slot = slot + self._min_interval
        if wait > 0:
            await self._sleep(wait)


_ARXIV_LIMITER: RateLimiter = RateLimiter(ARXIV_MIN_INTERVAL_SECONDS)


@dataclass(frozen=True)
class _Fetch:
    """Outcome of one source: findings, plus a failure type or a coverage-gap message."""

    findings: list[Finding] = field(default_factory=list)
    failure: FailureType | None = None
    gap: str | None = None


def _arxiv_query(topic: str) -> str:
    """Build the arXiv ``search_query``; multi-word topics are quoted as an exact phrase."""
    cleaned = " ".join(topic.replace('"', " ").split())
    return f'all:"{cleaned}"' if " " in cleaned else f"all:{cleaned}"


def _entry_text(entry: ET.Element, tag: str) -> str:
    element = entry.find(f"atom:{tag}", _ATOM_NAMESPACES)
    return element.text.strip() if element is not None and element.text else ""


def _parse_arxiv_xml(xml_text: str) -> list[Finding]:
    """Parse an arXiv Atom feed, skipping entries without a summary.

    Raises:
        ET.ParseError: If the body is not well-formed XML.
    """
    root = ET.fromstring(xml_text)
    findings: list[Finding] = []
    for entry in root.findall("atom:entry", _ATOM_NAMESPACES):
        summary = _entry_text(entry, "summary")
        if not summary:
            continue
        title = _entry_text(entry, "title") or "Unknown"
        link = entry.find("atom:link[@rel='alternate']", _ATOM_NAMESPACES)
        published = _entry_text(entry, "published")[:_ISO_DATE_LENGTH]
        findings.append(
            Finding(
                claim=title,
                evidence_excerpt=summary[:_EXCERPT_MAX_CHARS],
                document_name=title,
                source_url=link.get("href") if link is not None else None,
                publication_date=published or "unknown",
                credibility_label="unverified",
            )
        )
    return findings


def _parse_patents_json(data: object) -> list[Finding]:
    """Parse a PatentSearch response body.

    Raises:
        ValueError: If the body is not a JSON object or ``patents`` is not a list.
    """
    if not isinstance(data, dict):
        raise ValueError("patents response is not a JSON object")
    patents = data.get("patents") or []
    if not isinstance(patents, list):
        raise ValueError("patents response has a non-list 'patents' field")
    findings: list[Finding] = []
    for patent in patents:
        if not isinstance(patent, dict):
            continue
        title = str(patent.get("patent_title") or "Unknown patent")
        abstract = str(patent.get("patent_abstract") or "")
        findings.append(
            Finding(
                claim=title,
                evidence_excerpt=abstract[:_EXCERPT_MAX_CHARS] or "No abstract available.",
                document_name=title,
                publication_date=str(patent.get("patent_date") or "unknown"),
                credibility_label="established",
            )
        )
    return findings


def _failure_type(exc: Exception) -> FailureType:
    """Map an expected fetch exception to a failure type."""
    if isinstance(exc, httpx.TimeoutException | TimeoutError):
        return "timeout"
    if isinstance(exc, RateLimitExceededError):
        return "rate_limited"
    if isinstance(exc, httpx.HTTPStatusError):
        is_rate_limited = exc.response.status_code == HTTPStatus.TOO_MANY_REQUESTS
        return "rate_limited" if is_rate_limited else "api_error"
    if isinstance(exc, httpx.TransportError):
        return "network_error"
    if isinstance(exc, ET.ParseError | ValueError):
        return "parse_error"
    return "api_error"


async def _arxiv_attempt(client: httpx.AsyncClient, params: dict[str, str]) -> list[Finding]:
    await _ARXIV_LIMITER.wait_turn(_timeout_seconds())
    response = await client.get(_ARXIV_URL, params=params)
    response.raise_for_status()
    return _parse_arxiv_xml(response.text)


async def _fetch_arxiv(client: httpx.AsyncClient, topic: str) -> _Fetch:
    """Query arXiv under the shared retry policy and rate limiter; never raises."""
    params = {
        "search_query": _arxiv_query(topic),
        "max_results": str(_MAX_RESULTS),
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    timeout = _timeout_seconds()
    try:
        findings = await asyncio.wait_for(
            retry_async(
                lambda: _arxiv_attempt(client, params), httpx_retry_info, timeout_seconds=timeout
            ),
            timeout=timeout,
        )
    except (
        httpx.HTTPError,
        RateLimitExceededError,
        ET.ParseError,
        ValueError,
        TimeoutError,
    ) as exc:
        logger.warning("arXiv query failed for %r: %s (%s)", topic, type(exc).__name__, exc)
        return _Fetch(failure=_failure_type(exc))
    return _Fetch(findings=findings)


async def _post_patents(client: httpx.AsyncClient, topic: str, api_key: str) -> list[Finding]:
    response = await client.post(
        _PATENTS_URL,
        headers={_PATENTS_API_KEY_HEADER: api_key},
        json={
            "q": {"_text_any": {"patent_title": topic}},
            "f": ["patent_id", "patent_title", "patent_abstract", "patent_date"],
            "o": {"size": _MAX_RESULTS},
        },
    )
    response.raise_for_status()
    return _parse_patents_json(response.json())


async def _fetch_patents(client: httpx.AsyncClient, topic: str) -> _Fetch:
    """Query the PatentSearch API; the only patents entry point. Never raises.

    Without ``PATENTSVIEW_API_KEY`` the search is skipped with a coverage gap; any failure
    also degrades to a gap, since patents are a secondary source.
    """
    api_key = get_patentsview_api_key()
    if api_key is None:
        logger.info("PATENTSVIEW_API_KEY not set; skipping patent search")
        return _Fetch(gap=PATENTS_UNAVAILABLE_GAP)
    timeout = _timeout_seconds()
    try:
        findings = await asyncio.wait_for(
            retry_async(
                lambda: _post_patents(client, topic, api_key),
                httpx_retry_info,
                timeout_seconds=timeout,
            ),
            timeout=timeout,
        )
    except (httpx.HTTPError, ValueError, TimeoutError) as exc:
        logger.warning("PatentSearch query failed for %r: %s (%s)", topic, type(exc).__name__, exc)
        reason = _failure_type(exc).replace("_", " ")
        return _Fetch(gap=_PATENTS_FAILED_GAP_TEMPLATE.format(reason=reason))
    return _Fetch(findings=findings)


async def _research(topic: str) -> tuple[SubagentResult, list[str]]:
    async with httpx.AsyncClient(timeout=_timeout_seconds()) as client:
        papers, patents = await asyncio.gather(
            _fetch_arxiv(client, topic), _fetch_patents(client, topic)
        )
    gaps = [patents.gap] if patents.gap else []
    if papers.failure is not None:
        error = SubagentError(
            failure_type=papers.failure, attempted_query=topic, partial_results=patents.findings
        )
        return SubagentResult(error=error), gaps
    return SubagentResult(findings=[*papers.findings, *patents.findings]), gaps


async def run_with_gaps(topic: str) -> tuple[SubagentResult, list[str]]:
    """Collect arXiv papers and patents for ``topic``, also returning coverage gaps.

    The arXiv and patent fetches run concurrently. If arXiv fails, the error carries any patent
    findings as ``partial_results``. Patents are optional: without ``PATENTSVIEW_API_KEY``, or if
    the patent call fails, the result is unaffected and the gap list explains the missing source.

    Args:
        topic: The technology topic to research.

    Returns:
        The agent result (never raises for network, status or parse failures) and a list of
        human-readable coverage-gap messages for sources that were skipped or failed softly.
    """
    async with timed() as elapsed:
        result, gaps = await _research(topic)
    return result.model_copy(update={"duration_ms": elapsed[0]}), gaps


async def run(topic: str) -> SubagentResult:
    """Collect arXiv papers and patents for ``topic``; see :func:`run_with_gaps`.

    Convenience wrapper that drops the coverage-gap list, for callers that only need the result.

    Args:
        topic: The technology topic to research.

    Returns:
        The agent result; never raises for network, status or parse failures.
    """
    result, _ = await run_with_gaps(topic)
    return result
