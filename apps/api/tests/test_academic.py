from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from pytest_mock import MockerFixture

from market_intelligence.agents import academic
from market_intelligence.agents.academic import (
    PATENTS_UNAVAILABLE_GAP,
    RateLimiter,
    RateLimitExceededError,
)
from market_intelligence.models import SubagentResult

__all__: list[str] = []

_ARXIV_REQUEST = httpx.Request("GET", "https://export.arxiv.org/api/query")
_PATENTS_REQUEST = httpx.Request("POST", "https://search.patentsview.org/api/v1/patent/")
_SAMPLE_TITLE = "Solid-State Battery Advances 2024"
_PATENT_TITLE = "Solid Electrolyte Manufacturing Method"
_LONG_RETRY_AFTER_SECONDS = "9999"
_MIN_INTERVAL_SECONDS = 3.0

_SAMPLE_ARXIV_XML = f"""\
<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>{_SAMPLE_TITLE}</title>
    <summary>We demonstrate a solid-state electrolyte with improved ionic conductivity.</summary>
    <published>2024-03-01T00:00:00Z</published>
    <link href="https://arxiv.org/abs/2403.12345" rel="alternate" type="text/html"/>
  </entry>
</feed>"""

_NO_SUMMARY_ARXIV_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Paper without abstract</title>
    <published>2024-03-01T00:00:00Z</published>
  </entry>
  <entry>
    <title>Paper with abstract</title>
    <summary>Has a summary.</summary>
  </entry>
</feed>"""

_EMPTY_ARXIV_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
</feed>"""

_SAMPLE_PATENT_JSON: dict[str, Any] = {
    "patents": [
        {
            "patent_id": "11111111",
            "patent_title": _PATENT_TITLE,
            "patent_abstract": "A method for producing a solid electrolyte for use in batteries.",
            "patent_date": "2024-01-15",
        }
    ]
}


def _arxiv_response(xml: str = _SAMPLE_ARXIV_XML, status: int = 200) -> httpx.Response:
    return httpx.Response(status, text=xml, request=_ARXIV_REQUEST)


def _error_response(status: int, retry_after: str | None = None) -> httpx.Response:
    headers = {"Retry-After": retry_after} if retry_after is not None else {}
    return httpx.Response(status, headers=headers, request=_ARXIV_REQUEST)


def _patent_response(data: Any = _SAMPLE_PATENT_JSON, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=data, request=_PATENTS_REQUEST)


def _patch_client(
    mocker: MockerFixture,
    get: list[httpx.Response | Exception] | Callable[..., Any],
    post: list[httpx.Response | Exception] | Callable[..., Any] | None = None,
) -> AsyncMock:
    """Patch httpx.AsyncClient so get/post hit the given fakes; returns the client mock."""
    client = AsyncMock()
    client.get = AsyncMock(side_effect=get)
    client.post = AsyncMock(side_effect=post if post is not None else [_patent_response()])
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=client)
    context.__aexit__ = AsyncMock(return_value=None)
    mocker.patch("httpx.AsyncClient", return_value=context)
    return client


class _FakeClock:
    """Deterministic clock whose sleep advances time without real waiting."""

    def __init__(self) -> None:
        self.now = 0.0

    def time(self) -> float:
        return self.now

    async def sleep(self, delay: float) -> None:
        target = self.now + delay
        await asyncio.sleep(0)
        self.now = max(self.now, target)


@pytest.fixture(autouse=True)
def _isolate(mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    """No patents key by default, a limiter that never waits, and instant retry backoff."""
    monkeypatch.delenv("PATENTSVIEW_API_KEY", raising=False)
    mocker.patch.object(academic, "_ARXIV_LIMITER", RateLimiter(0.0))


@pytest.fixture()
def sleep_mock(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch("market_intelligence.agents._retry._sleep", new=AsyncMock())


@pytest.fixture()
def patents_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATENTSVIEW_API_KEY", "test-key")


@pytest.mark.asyncio
async def test_run_merges_arxiv_and_patents_running_concurrently(
    mocker: MockerFixture, patents_key: None
) -> None:
    """Both sources contribute findings, and neither fetch waits for the other to finish."""
    post_started = asyncio.Event()

    async def _get(*_: object, **__: object) -> httpx.Response:
        await asyncio.wait_for(post_started.wait(), timeout=1)  # fails if run sequentially
        return _arxiv_response()

    async def _post(*_: object, **__: object) -> httpx.Response:
        post_started.set()
        return _patent_response()

    client = _patch_client(mocker, get=_get, post=_post)

    result, gaps = await academic.run_with_gaps("solid state battery")

    assert isinstance(result, SubagentResult)
    assert result.error is None
    assert gaps == []
    assert [f.claim for f in result.findings] == [_SAMPLE_TITLE, _PATENT_TITLE]
    assert all(f.document_name is not None for f in result.findings)
    assert client.post.await_args.kwargs["headers"] == {"X-Api-Key": "test-key"}
    assert result.duration_ms >= 0


@pytest.mark.asyncio
async def test_run_zero_arxiv_results_uses_patent_findings(
    mocker: MockerFixture, patents_key: None
) -> None:
    """When arXiv returns zero results, patent findings still appear in the result."""
    _patch_client(mocker, get=[_arxiv_response(_EMPTY_ARXIV_XML)])

    result = await academic.run("solid state battery")

    assert result.error is None
    assert [f.claim for f in result.findings] == [_PATENT_TITLE]


@pytest.mark.asyncio
async def test_run_without_patents_key_skips_patents_and_reports_gap(
    mocker: MockerFixture,
) -> None:
    """No PATENTSVIEW_API_KEY: patents are skipped with a gap; arXiv results still return."""
    client = _patch_client(mocker, get=[_arxiv_response()])

    result, gaps = await academic.run_with_gaps("solid state battery")

    assert result.error is None
    assert [f.claim for f in result.findings] == [_SAMPLE_TITLE]
    assert gaps == [PATENTS_UNAVAILABLE_GAP]
    client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_skips_arxiv_entries_without_summary(mocker: MockerFixture) -> None:
    """An arXiv entry with no summary carries no evidence and is skipped."""
    _patch_client(mocker, get=[_arxiv_response(_NO_SUMMARY_ARXIV_XML)])

    result = await academic.run("battery")

    assert [f.claim for f in result.findings] == ["Paper with abstract"]
    assert result.findings[0].publication_date == "unknown"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("topic", "expected_query"),
    [
        ("solid state battery", 'all:"solid state battery"'),
        ("graphene", "all:graphene"),
        ('say "hello"  world', 'all:"say hello world"'),
    ],
)
async def test_run_sends_multi_word_topic_to_arxiv_as_quoted_phrase(
    mocker: MockerFixture, topic: str, expected_query: str
) -> None:
    """Multi-word topics are phrase-quoted (inner quotes removed); one word stays bare."""
    client = _patch_client(mocker, get=[_arxiv_response(_EMPTY_ARXIV_XML)])

    await academic.run(topic)

    assert client.get.await_args.kwargs["params"]["search_query"] == expected_query


@pytest.mark.asyncio
async def test_run_concurrent_runs_space_arxiv_requests_by_three_seconds(
    mocker: MockerFixture,
) -> None:
    """Two concurrent runs share one limiter: arXiv requests start >= 3s apart."""
    clock = _FakeClock()
    mocker.patch.object(
        academic,
        "_ARXIV_LIMITER",
        RateLimiter(_MIN_INTERVAL_SECONDS, clock=clock.time, sleep=clock.sleep),
    )
    start_times: list[float] = []

    async def _get(*_: object, **__: object) -> httpx.Response:
        start_times.append(clock.time())
        return _arxiv_response(_EMPTY_ARXIV_XML)

    _patch_client(mocker, get=_get)

    await asyncio.gather(academic.run("topic one"), academic.run("topic two"))

    assert len(start_times) == 2
    assert start_times[1] - start_times[0] >= _MIN_INTERVAL_SECONDS


@pytest.mark.asyncio
async def test_run_arxiv_turn_longer_than_timeout_is_skipped_as_rate_limited(
    mocker: MockerFixture, patents_key: None
) -> None:
    """A request that would queue past the timeout skips arXiv at once, keeping patents."""
    clock = _FakeClock()
    limiter = RateLimiter(1000.0, clock=clock.time, sleep=clock.sleep)
    await limiter.wait_turn(0)  # take the only slot; the next one is 1000s away
    mocker.patch.object(academic, "_ARXIV_LIMITER", limiter)
    client = _patch_client(mocker, get=[_arxiv_response()])

    result = await academic.run("solid state battery")

    assert result.error is not None
    assert result.error.failure_type == "rate_limited"
    assert [f.claim for f in result.error.partial_results] == [_PATENT_TITLE]
    client.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_arxiv_connect_error_is_network_error_with_partial_patents(
    mocker: MockerFixture, patents_key: None, sleep_mock: AsyncMock
) -> None:
    """ConnectError becomes network_error (after one retry) and patent results are kept."""
    client = _patch_client(mocker, get=[httpx.ConnectError("down"), httpx.ConnectError("down")])

    result = await academic.run("solid state battery")

    assert result.error is not None
    assert result.error.failure_type == "network_error"
    assert [f.claim for f in result.error.partial_results] == [_PATENT_TITLE]
    assert client.get.await_count == 2
    sleep_mock.assert_awaited_once_with(1.0)


@pytest.mark.asyncio
async def test_run_arxiv_404_is_not_retried(mocker: MockerFixture, sleep_mock: AsyncMock) -> None:
    """A 4xx other than 429 is reported as api_error without retrying."""
    client = _patch_client(mocker, get=[_error_response(404)])

    result = await academic.run("solid state battery")

    assert result.error is not None
    assert result.error.failure_type == "api_error"
    assert client.get.await_count == 1
    sleep_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_arxiv_503_retries_once_then_returns_api_error(
    mocker: MockerFixture, patents_key: None, sleep_mock: AsyncMock
) -> None:
    """Persistent arXiv 503 errors: one retry, then api_error with patents kept."""
    client = _patch_client(mocker, get=[_error_response(503), _error_response(503)])

    result = await academic.run("solid state battery")

    assert result.error is not None
    assert result.error.failure_type == "api_error"
    assert client.get.await_count == 2
    assert [f.claim for f in result.error.partial_results] == [_PATENT_TITLE]


@pytest.mark.asyncio
async def test_run_arxiv_429_waits_retry_after_then_retries_once(
    mocker: MockerFixture, sleep_mock: AsyncMock
) -> None:
    """A 429 with a short Retry-After waits that long, then the retry succeeds."""
    client = _patch_client(mocker, get=[_error_response(429, "2"), _arxiv_response()])

    result = await academic.run("solid state battery")

    assert result.error is None
    assert [f.claim for f in result.findings] == [_SAMPLE_TITLE]
    assert client.get.await_count == 2
    sleep_mock.assert_awaited_once_with(2.0)


@pytest.mark.asyncio
async def test_run_arxiv_429_retry_after_beyond_timeout_gives_up_at_once(
    mocker: MockerFixture, sleep_mock: AsyncMock
) -> None:
    """Retry-After longer than the time left means no wait and no retry: rate_limited."""
    client = _patch_client(mocker, get=[_error_response(429, _LONG_RETRY_AFTER_SECONDS)])

    result = await academic.run("solid state battery")

    assert result.error is not None
    assert result.error.failure_type == "rate_limited"
    assert client.get.await_count == 1
    sleep_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_arxiv_timeout_is_not_retried(mocker: MockerFixture) -> None:
    """A timeout is reported as failure_type='timeout' without retrying."""
    client = _patch_client(mocker, get=[httpx.ReadTimeout("slow")])

    result = await academic.run("solid state battery")

    assert result.error is not None
    assert result.error.failure_type == "timeout"
    assert client.get.await_count == 1


@pytest.mark.asyncio
async def test_run_hanging_arxiv_is_bounded_by_the_subagent_timeout(
    mocker: MockerFixture, patents_key: None
) -> None:
    """A request that never answers becomes a timeout, and patents are still returned."""
    mocker.patch.object(academic, "SUBAGENT_TIMEOUT_SECONDS", 0.01)

    async def _hang(*_: object, **__: object) -> httpx.Response:
        await asyncio.sleep(5)
        return _arxiv_response()

    _patch_client(mocker, get=_hang)

    result = await academic.run("solid state battery")

    assert result.error is not None
    assert result.error.failure_type == "timeout"
    assert [f.claim for f in result.error.partial_results] == [_PATENT_TITLE]


@pytest.mark.asyncio
async def test_run_malformed_xml_returns_parse_error(mocker: MockerFixture) -> None:
    """A body that is not XML is a parse_error, not a raised ParseError."""
    _patch_client(mocker, get=[_arxiv_response("<feed><entry>")])

    result = await academic.run("solid state battery")

    assert result.error is not None
    assert result.error.failure_type == "parse_error"


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [["not", "a", "dict"], "text", {"patents": "oops"}])
async def test_run_unexpected_patents_json_shape_is_a_gap_not_an_error(
    mocker: MockerFixture, patents_key: None, body: Any
) -> None:
    """Unexpected patents JSON is tolerated: arXiv results return and a gap is recorded."""
    _patch_client(mocker, get=[_arxiv_response()], post=[_patent_response(body)])

    result, gaps = await academic.run_with_gaps("solid state battery")

    assert result.error is None
    assert [f.claim for f in result.findings] == [_SAMPLE_TITLE]
    assert len(gaps) == 1
    assert "Patent search unavailable" in gaps[0]
    assert "parse error" in gaps[0]


@pytest.mark.asyncio
async def test_run_patents_server_error_is_a_gap_and_arxiv_still_returns(
    mocker: MockerFixture, patents_key: None, sleep_mock: AsyncMock
) -> None:
    """A failing PatentSearch call (after the retry) degrades to a gap, not an error."""
    client = _patch_client(
        mocker,
        get=[_arxiv_response()],
        post=[_patent_response({}, 500), _patent_response({}, 500)],
    )

    result, gaps = await academic.run_with_gaps("solid state battery")

    assert result.error is None
    assert len(result.findings) == 1
    assert client.post.await_count == 2
    assert "api error" in gaps[0]


@pytest.mark.asyncio
async def test_run_patents_skips_non_dict_items(mocker: MockerFixture, patents_key: None) -> None:
    """Non-object entries in the patents list are ignored; valid ones are kept."""
    body = {"patents": ["junk", {"patent_title": None, "patent_date": None}]}
    _patch_client(mocker, get=[_arxiv_response(_EMPTY_ARXIV_XML)], post=[_patent_response(body)])

    result = await academic.run("solid state battery")

    assert [f.claim for f in result.findings] == ["Unknown patent"]
    assert result.findings[0].evidence_excerpt == "No abstract available."


@pytest.mark.asyncio
async def test_rate_limiter_spaces_concurrent_turns_by_the_interval() -> None:
    """Three concurrent callers get slots 0s, 3s and 6s apart."""
    clock = _FakeClock()
    limiter = RateLimiter(_MIN_INTERVAL_SECONDS, clock=clock.time, sleep=clock.sleep)
    granted: list[float] = []

    async def _turn() -> None:
        await limiter.wait_turn(60)
        granted.append(clock.time())

    await asyncio.gather(_turn(), _turn(), _turn())

    assert sorted(granted) == [0.0, 3.0, 6.0]


@pytest.mark.asyncio
async def test_rate_limiter_over_max_wait_raises_without_reserving_a_slot() -> None:
    """A refused request must not push later requests back."""
    clock = _FakeClock()
    limiter = RateLimiter(_MIN_INTERVAL_SECONDS, clock=clock.time, sleep=clock.sleep)
    await limiter.wait_turn(0)

    with pytest.raises(RateLimitExceededError):
        await limiter.wait_turn(1)
    await limiter.wait_turn(_MIN_INTERVAL_SECONDS)

    assert clock.time() == _MIN_INTERVAL_SECONDS
