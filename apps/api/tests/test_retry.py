from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import anthropic
import httpx
import pytest
from pytest_mock import MockerFixture

from market_intelligence.agents import _retry
from market_intelligence.agents._retry import (
    RetryInfo,
    anthropic_retry_info,
    httpx_retry_info,
    is_retryable_status,
    parse_retry_after,
    retry_async,
)

__all__: list[str] = []

_PLENTY_OF_TIME_SECONDS = 1000.0
_REQUEST = httpx.Request("GET", "https://example.com")


class _Transient(Exception):
    """Test error that the test classifier treats as retryable."""


def _classify(exc: Exception) -> RetryInfo | None:
    return RetryInfo() if isinstance(exc, _Transient) else None


def _http_error(status: int, retry_after: str | None = None) -> httpx.HTTPStatusError:
    headers = {"Retry-After": retry_after} if retry_after is not None else {}
    response = httpx.Response(status, headers=headers, request=_REQUEST)
    return httpx.HTTPStatusError("error", request=_REQUEST, response=response)


@pytest.fixture()
def sleep_mock(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch.object(_retry, "_sleep", new=AsyncMock())


@pytest.mark.asyncio
async def test_retry_async_success_on_first_attempt_does_not_sleep(sleep_mock: AsyncMock) -> None:
    operation = AsyncMock(return_value="ok")

    result = await retry_async(operation, _classify, timeout_seconds=_PLENTY_OF_TIME_SECONDS)

    assert result == "ok"
    assert operation.await_count == 1
    sleep_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_retry_async_retries_retryable_error_then_returns_result(
    sleep_mock: AsyncMock,
) -> None:
    operation = AsyncMock(side_effect=[_Transient(), "ok"])

    result = await retry_async(operation, _classify, timeout_seconds=_PLENTY_OF_TIME_SECONDS)

    assert result == "ok"
    sleep_mock.assert_awaited_once_with(1.0)


@pytest.mark.asyncio
async def test_retry_async_exhausted_attempts_reraise_the_last_error(
    sleep_mock: AsyncMock,
) -> None:
    operation = AsyncMock(side_effect=[_Transient("first"), _Transient("second")])

    with pytest.raises(_Transient, match="second"):
        await retry_async(operation, _classify, timeout_seconds=_PLENTY_OF_TIME_SECONDS)

    assert operation.await_count == 2


@pytest.mark.asyncio
async def test_retry_async_non_retryable_error_is_raised_without_retry(
    sleep_mock: AsyncMock,
) -> None:
    operation = AsyncMock(side_effect=ValueError("bad"))

    with pytest.raises(ValueError, match="bad"):
        await retry_async(operation, _classify, timeout_seconds=_PLENTY_OF_TIME_SECONDS)

    assert operation.await_count == 1
    sleep_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_retry_async_backoff_doubles_and_is_capped(sleep_mock: AsyncMock) -> None:
    operation = AsyncMock(side_effect=_Transient())

    with pytest.raises(_Transient):
        await retry_async(
            operation, _classify, timeout_seconds=_PLENTY_OF_TIME_SECONDS, max_attempts=6
        )

    assert [call.args[0] for call in sleep_mock.await_args_list] == [1.0, 2.0, 4.0, 8.0, 10.0]


@pytest.mark.asyncio
async def test_retry_async_honours_retry_after_hint(sleep_mock: AsyncMock) -> None:
    operation = AsyncMock(side_effect=[_http_error(429, "7"), "ok"])

    result = await retry_async(operation, httpx_retry_info, timeout_seconds=_PLENTY_OF_TIME_SECONDS)

    assert result == "ok"
    sleep_mock.assert_awaited_once_with(7.0)


@pytest.mark.asyncio
async def test_retry_async_retry_after_beyond_remaining_time_gives_up_at_once(
    sleep_mock: AsyncMock,
) -> None:
    operation = AsyncMock(side_effect=_http_error(429, "30"))

    with pytest.raises(httpx.HTTPStatusError):
        await retry_async(operation, httpx_retry_info, timeout_seconds=5.0)

    assert operation.await_count == 1
    sleep_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_retry_async_backoff_beyond_remaining_time_gives_up_at_once(
    sleep_mock: AsyncMock,
) -> None:
    operation = AsyncMock(side_effect=_Transient())

    with pytest.raises(_Transient):
        await retry_async(operation, _classify, timeout_seconds=0.5)

    assert operation.await_count == 1
    sleep_mock.assert_not_awaited()


@pytest.mark.parametrize(
    ("value", "expected"),
    [("3", 3.0), (" 2.5 ", 2.5), ("0", 0.0), ("-1", None), ("soon", None), (None, None), (5, None)],
)
def test_parse_retry_after_accepts_only_non_negative_seconds(
    value: object, expected: float | None
) -> None:
    assert parse_retry_after(value) == expected


@pytest.mark.parametrize(
    ("status", "expected"),
    [(429, True), (500, True), (503, True), (400, False), (404, False), (200, False)],
)
def test_is_retryable_status_covers_429_and_5xx_only(status: int, expected: bool) -> None:
    assert is_retryable_status(status) is expected


def test_is_retryable_status_non_integer_is_not_retryable() -> None:
    assert is_retryable_status(MagicMock()) is False


@pytest.mark.parametrize(
    ("exc", "expected_retry"),
    [
        (_http_error(429), True),
        (_http_error(502), True),
        (_http_error(404), False),
        (httpx.ConnectError("down"), True),
        (httpx.ReadTimeout("slow"), False),
        (ValueError("other"), False),
    ],
)
def test_httpx_retry_info_classifies_errors(exc: Exception, expected_retry: bool) -> None:
    assert (httpx_retry_info(exc) is not None) is expected_retry


def test_httpx_retry_info_carries_retry_after_seconds() -> None:
    assert httpx_retry_info(_http_error(503, "4")) == RetryInfo(retry_after_seconds=4.0)


def _anthropic_status(error_class: type[anthropic.APIStatusError], status: int) -> Exception:
    response = httpx.Response(status, request=_REQUEST)
    return error_class("error", response=response, body=None)


@pytest.mark.parametrize(
    ("exc", "expected_retry"),
    [
        (_anthropic_status(anthropic.RateLimitError, 429), True),
        (_anthropic_status(anthropic.InternalServerError, 500), True),
        (_anthropic_status(anthropic.BadRequestError, 400), False),
        (anthropic.APIConnectionError(request=_REQUEST), True),
        (anthropic.APITimeoutError(request=_REQUEST), False),
        (ValueError("other"), False),
    ],
)
def test_anthropic_retry_info_classifies_errors(exc: Exception, expected_retry: bool) -> None:
    assert (anthropic_retry_info(exc) is not None) is expected_retry
