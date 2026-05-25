from __future__ import annotations

import logging
import xml.etree.ElementTree as ET

import httpx

from ..config import SUBAGENT_TIMEOUT_SECONDS
from ..models import Finding, SubagentError, SubagentResult

__all__ = ["run"]

logger = logging.getLogger(__name__)

_ARXIV_URL = "https://export.arxiv.org/api/query"
_PATENTS_URL = "https://api.patentsview.org/patents/query"
_MAX_ARXIV_RETRIES = 2
_NS = {"atom": "http://www.w3.org/2005/Atom"}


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
            published_el.text[:10]
            if published_el is not None and published_el.text
            else "unknown"
        )
        href = link_el.get("href") if link_el is not None else None

        if not summary:
            continue

        findings.append(
            Finding(
                claim=title,
                evidence_excerpt=summary[:500],
                document_name=title,
                source_url=href,
                publication_date=published,
                credibility_label="unverified",
            )
        )
    return findings


def _parse_patents_json(data: dict) -> list[Finding]:  # type: ignore[type-arg]
    findings: list[Finding] = []
    for patent in data.get("patents") or []:
        title = patent.get("patent_title", "Unknown patent")
        abstract = patent.get("patent_abstract") or ""
        date = patent.get("patent_date", "unknown")
        findings.append(
            Finding(
                claim=title,
                evidence_excerpt=abstract[:500] if abstract else "No abstract available.",
                document_name=title,
                publication_date=date,
                credibility_label="established",
            )
        )
    return findings


async def run(topic: str) -> SubagentResult:
    findings: list[Finding] = []

    async with httpx.AsyncClient(timeout=float(SUBAGENT_TIMEOUT_SECONDS)) as client:
        last_exc: BaseException | None = None
        for attempt in range(_MAX_ARXIV_RETRIES + 1):
            try:
                response = await client.get(
                    _ARXIV_URL,
                    params={
                        "search_query": f"all:{topic}",
                        "max_results": "5",
                        "sortBy": "submittedDate",
                        "sortOrder": "descending",
                    },
                )
                response.raise_for_status()
                findings.extend(_parse_arxiv_xml(response.text))
                last_exc = None
                break
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                logger.warning("arXiv HTTP error (attempt %d): %s", attempt + 1, exc)
            except httpx.TimeoutException as exc:
                last_exc = exc
                logger.warning("arXiv timeout (attempt %d)", attempt + 1)
                break
            except ET.ParseError as exc:
                last_exc = exc
                logger.warning("arXiv XML parse error (attempt %d): %s", attempt + 1, exc)
                break

        if last_exc is not None:
            failure_type = (
                "timeout" if isinstance(last_exc, httpx.TimeoutException) else "api_error"
            )
            return SubagentResult(
                error=SubagentError(failure_type=failure_type, attempted_query=topic)
            )

        try:
            patent_response = await client.post(
                _PATENTS_URL,
                json={
                    "q": {"_text_any": {"patent_title": topic}},
                    "f": ["patent_title", "patent_abstract", "patent_date"],
                    "o": {"per_page": 5},
                },
            )
            patent_response.raise_for_status()
            findings.extend(_parse_patents_json(patent_response.json()))
        except (httpx.HTTPStatusError, httpx.TimeoutException) as exc:
            logger.warning("PatentsView error (non-fatal): %s", exc)

    return SubagentResult(findings=findings)
