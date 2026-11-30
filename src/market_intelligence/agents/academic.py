from __future__ import annotations

import asyncio
import logging
import xml.etree.ElementTree as ET
from typing import Any, Final

import httpx

from ..config import SUBAGENT_TIMEOUT_SECONDS
from ..instrumentation import timed
from ..models import FailureType, Finding, SubagentError, SubagentResult

__all__ = ["run"]

logger = logging.getLogger(__name__)

_ARXIV_URL: Final = "https://export.arxiv.org/api/query"
_PATENTS_URL: Final = "https://api.patentsview.org/patents/query"
_MAX_ARXIV_RETRIES: Final = 1  # plan U4: retry once, then give up
_RETRY_DELAY_SECONDS: Final = 0.4  # arXiv allows ~3 req/s; doubled on each retry
_MAX_RESULTS: Final = 5
_EXCERPT_MAX_CHARS: Final = 500
_NS: Final = {"atom": "http://www.w3.org/2005/Atom"}


def _parse_arxiv_xml(xml_text: str) -> list[Finding]:
    root = ET.fromstring(xml_text)
    findings: list[Finding] = []
    for entry in root.findall("atom:entry", _NS):
        title_el = entry.find("atom:title", _NS)
        summary_el = entry.find("atom:summary", _NS)
        published_el = entry.find("atom:published", _NS)
        link_el = entry.find("atom:link[@rel='alternate']", _NS)

        title = title_el.text.strip() if title_el is not None and title_el.text else "Unknown"
        summary = summary_el.text.strip() if summary_el is not None and summary_el.text else ""
        published = (
            published_el.text[:10] if published_el is not None and published_el.text else "unknown"
        )
        href = link_el.get("href") if link_el is not None else None

        if not summary:
            continue

        findings.append(
            Finding(
                claim=title,
                evidence_excerpt=summary[:_EXCERPT_MAX_CHARS],
                document_name=title,
                source_url=href,
                publication_date=published,
                credibility_label="unverified",
            )
        )
    return findings


def _parse_patents_json(data: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    for patent in data.get("patents") or []:
        title = patent.get("patent_title", "Unknown patent")
        abstract = patent.get("patent_abstract") or ""
        findings.append(
            Finding(
                claim=title,
                evidence_excerpt=abstract[:_EXCERPT_MAX_CHARS] or "No abstract available.",
                document_name=title,
                publication_date=patent.get("patent_date", "unknown"),
                credibility_label="established",
            )
        )
    return findings


async def _fetch_arxiv(client: httpx.AsyncClient, topic: str) -> list[Finding]:
    """Query arXiv, retrying HTTP status errors with exponential backoff.

    Raises:
        httpx.HTTPStatusError: after retries are exhausted.
        httpx.TimeoutException: immediately; a timeout is not retried.
        ET.ParseError: if the response body is not valid XML.
    """
    params = {
        "search_query": f"all:{topic}",
        "max_results": str(_MAX_RESULTS),
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    for attempt in range(_MAX_ARXIV_RETRIES + 1):
        try:
            response = await client.get(_ARXIV_URL, params=params)
            response.raise_for_status()
            return _parse_arxiv_xml(response.text)
        except httpx.HTTPStatusError as exc:
            logger.warning("arXiv HTTP error (attempt %d): %s", attempt + 1, exc)
            if attempt == _MAX_ARXIV_RETRIES:
                raise
            await asyncio.sleep(_RETRY_DELAY_SECONDS * 2**attempt)
    return []  # unreachable; satisfies the type checker


async def _fetch_patents(client: httpx.AsyncClient, topic: str) -> list[Finding]:
    """Query PatentsView. Failures are non-fatal: log and return no findings."""
    try:
        response = await client.post(
            _PATENTS_URL,
            json={
                "q": {"_text_any": {"patent_title": topic}},
                "f": ["patent_title", "patent_abstract", "patent_date"],
                "o": {"per_page": _MAX_RESULTS},
            },
        )
        response.raise_for_status()
        return _parse_patents_json(response.json())
    except (httpx.HTTPStatusError, httpx.TimeoutException, ValueError) as exc:
        logger.warning("PatentsView error (non-fatal): %s", exc)
        return []


def _failure_type(exc: Exception) -> FailureType:
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, ET.ParseError):
        return "parse_error"
    return "api_error"


async def _research(topic: str) -> SubagentResult:
    async with httpx.AsyncClient(timeout=float(SUBAGENT_TIMEOUT_SECONDS)) as client:
        patents = await _fetch_patents(client, topic)
        try:
            papers = await _fetch_arxiv(client, topic)
        except (httpx.HTTPStatusError, httpx.TimeoutException, ET.ParseError) as exc:
            return SubagentResult(
                error=SubagentError(
                    failure_type=_failure_type(exc),
                    attempted_query=topic,
                    partial_results=patents,
                )
            )
    return SubagentResult(findings=[*papers, *patents])


async def run(topic: str) -> SubagentResult:
    """Collect arXiv papers and USPTO patents for ``topic``.

    If arXiv fails, the error carries any patent findings as ``partial_results``.
    """
    async with timed() as elapsed:
        result = await _research(topic)
    return result.model_copy(update={"duration_ms": elapsed[0]})
