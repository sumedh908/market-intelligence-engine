from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from market_intelligence.agents import academic
from market_intelligence.models import SubagentResult

__all__: list[str] = []

_SAMPLE_ARXIV_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Solid-State Battery Advances 2024</title>
    <summary>We demonstrate a novel solid-state electrolyte with improved ionic conductivity.</summary>
    <published>2024-03-01T00:00:00Z</published>
    <link href="https://arxiv.org/abs/2403.12345" rel="alternate" type="text/html"/>
  </entry>
</feed>"""

_EMPTY_ARXIV_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
</feed>"""

_SAMPLE_PATENT_JSON = {
    "patents": [
        {
            "patent_title": "Solid Electrolyte Manufacturing Method",
            "patent_abstract": "A method for producing a solid electrolyte for use in batteries.",
            "patent_date": "2024-01-15",
        }
    ]
}


def _make_httpx_mock(
    get_responses: list | None = None,
    post_response: MagicMock | None = None,
) -> tuple[MagicMock, MagicMock]:
    mock_client = AsyncMock()
    if get_responses is not None:
        mock_client.get = AsyncMock(side_effect=get_responses)
    if post_response is not None:
        mock_client.post = AsyncMock(return_value=post_response)
    mock_cm = MagicMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_client)
    mock_cm.__aexit__ = AsyncMock(return_value=None)
    return mock_cm, mock_client


def _arxiv_response(xml: str) -> MagicMock:
    resp = MagicMock()
    resp.text = xml
    resp.raise_for_status = MagicMock()
    return resp


def _patent_response(data: dict) -> MagicMock:  # type: ignore[type-arg]
    resp = MagicMock()
    resp.json = MagicMock(return_value=data)
    resp.raise_for_status = MagicMock()
    return resp


@pytest.mark.asyncio
async def test_run_returns_findings_with_document_name(mock_anthropic_client) -> None:
    """Successful arXiv/patent queries return findings with document_name populated."""
    mock_cm, _ = _make_httpx_mock(
        get_responses=[_arxiv_response(_SAMPLE_ARXIV_XML)],
        post_response=_patent_response(_SAMPLE_PATENT_JSON),
    )
    with patch("httpx.AsyncClient", return_value=mock_cm):
        result = await academic.run("solid state battery")

    assert isinstance(result, SubagentResult)
    assert result.error is None
    assert len(result.findings) >= 1
    assert all(f.document_name is not None for f in result.findings)


@pytest.mark.asyncio
async def test_run_zero_arxiv_results_uses_patent_findings(mock_anthropic_client) -> None:
    """When arXiv returns zero results, patent findings still appear in the result."""
    mock_cm, _ = _make_httpx_mock(
        get_responses=[_arxiv_response(_EMPTY_ARXIV_XML)],
        post_response=_patent_response(_SAMPLE_PATENT_JSON),
    )
    with patch("httpx.AsyncClient", return_value=mock_cm):
        result = await academic.run("solid state battery")

    assert result.error is None
    assert len(result.findings) >= 1
    assert any(f.claim == "Solid Electrolyte Manufacturing Method" for f in result.findings)


@pytest.mark.asyncio
async def test_run_arxiv_503_retries_then_returns_api_error(mock_anthropic_client) -> None:
    """Persistent arXiv 503 errors after retries result in failure_type='api_error'."""

    def _make_503() -> MagicMock:
        resp = MagicMock()
        resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            "503 Service Unavailable",
            request=MagicMock(),
            response=MagicMock(status_code=503),
        )
        return resp

    mock_cm, mock_client = _make_httpx_mock(
        get_responses=[_make_503() for _ in range(10)],
        post_response=_patent_response(_SAMPLE_PATENT_JSON),
    )
    with (
        patch("httpx.AsyncClient", return_value=mock_cm),
        patch("market_intelligence.agents.academic.asyncio.sleep", AsyncMock()),
    ):
        result = await academic.run("solid state battery")

    assert result.error is not None
    assert result.error.failure_type == "api_error"
    assert mock_client.get.await_count == 2  # first attempt plus exactly one retry
    assert [f.claim for f in result.error.partial_results] == [
        "Solid Electrolyte Manufacturing Method"
    ]
    assert result.duration_ms >= 0


@pytest.mark.asyncio
async def test_run_arxiv_timeout_is_not_retried(mock_anthropic_client) -> None:
    """A timeout is reported as failure_type='timeout' without retrying."""
    mock_cm, mock_client = _make_httpx_mock(
        get_responses=[httpx.ReadTimeout("slow")],
        post_response=_patent_response({"patents": []}),
    )
    with patch("httpx.AsyncClient", return_value=mock_cm):
        result = await academic.run("solid state battery")

    assert result.error is not None
    assert result.error.failure_type == "timeout"
    assert mock_client.get.await_count == 1
