"""Shared retry policy for every agent that calls an external service.

Policy: retry only on HTTP 429, 5xx and connection errors; at most ``RETRY_MAX_ATTEMPTS`` tries
in total; exponential backoff from ``RETRY_INITIAL_DELAY_SECONDS`` capped at
``RETRY_MAX_DELAY_SECONDS``; a ``Retry-After`` hint is honoured. If the wait would not fit in the
time left of the caller's timeout, the original error is re-raised at once. Other 4xx responses
and timeouts are never retried.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from http import HTTPStatus
from typing import Final

import anthropic
import httpx

from ..config import RETRY_INITIAL_DELAY_SECONDS, RETRY_MAX_ATTEMPTS, RETRY_MAX_DELAY_SECONDS

__all__ = [
    "RetryInfo",
    "anthropic_retry_info",
    "httpx_retry_info",
    "is_retryable_status",
    "parse_retry_after",
    "retry_async",
]

logger = logging.getLogger(__name__)

_RETRY_AFTER_HEADER: Final = "retry-after"
_BACKOFF_FACTOR: Final = 2


@dataclass(frozen=True)
class RetryInfo:
    """Marks an error as retryable, optionally with the server's ``Retry-After`` seconds."""

    retry_after_seconds: float | None = None


Classifier = Callable[[Exception], RetryInfo | None]


def is_retryable_status(status_code: object) -> bool:
    """Return True for HTTP 429 and 5xx; False for anything else, including non-integers."""
    if not isinstance(status_code, int):
        return False
    return (
        status_code == HTTPStatus.TOO_MANY_REQUESTS
        or status_code >= HTTPStatus.INTERNAL_SERVER_ERROR
    )


def parse_retry_after(value: object) -> float | None:
    """Parse a ``Retry-After`` header given in seconds.

    Args:
        value: Raw header value.

    Returns:
        Non-negative seconds, or None when absent, not a number (e.g. an HTTP date) or negative.
    """
    if not isinstance(value, str):
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    return seconds if seconds >= 0 else None


def httpx_retry_info(exc: Exception) -> RetryInfo | None:
    """Classify an httpx error: retry on 429/5xx and connection failures, never on timeouts."""
    if isinstance(exc, httpx.HTTPStatusError):
        if not is_retryable_status(exc.response.status_code):
            return None
        return RetryInfo(parse_retry_after(exc.response.headers.get(_RETRY_AFTER_HEADER)))
    if isinstance(exc, httpx.TimeoutException):
        return None
    return RetryInfo() if isinstance(exc, httpx.TransportError) else None


def anthropic_retry_info(exc: Exception) -> RetryInfo | None:
    """Classify an Anthropic SDK error with the same rules as :func:`httpx_retry_info`."""
    if isinstance(exc, anthropic.APITimeoutError):
        return None
    if isinstance(exc, anthropic.APIConnectionError):
        return RetryInfo()
    if isinstance(exc, anthropic.APIStatusError) and is_retryable_status(exc.status_code):
        return RetryInfo(parse_retry_after(exc.response.headers.get(_RETRY_AFTER_HEADER)))
    return None


async def _sleep(delay_seconds: float) -> None:
    await asyncio.sleep(delay_seconds)


def _next_delay(
    exc: Exception, classify: Classifier, attempt: int, max_attempts: int, remaining: float
) -> float | None:
    """Return seconds to wait before the next attempt, or None to give up."""
    info = classify(exc)
    if info is None or attempt >= max_attempts:
        return None
    if info.retry_after_seconds is not None:
        delay = info.retry_after_seconds
    else:
        delay = min(
            RETRY_INITIAL_DELAY_SECONDS * _BACKOFF_FACTOR ** (attempt - 1), RETRY_MAX_DELAY_SECONDS
        )
    if delay > remaining:
        logger.warning("retry: wait of %.1fs exceeds the %.1fs left; giving up", delay, remaining)
        return None
    return delay


async def retry_async[T](
    operation: Callable[[], Awaitable[T]],
    classify: Classifier,
    *,
    timeout_seconds: float,
    max_attempts: int = RETRY_MAX_ATTEMPTS,
) -> T:
    """Run ``operation``, retrying errors that ``classify`` marks as retryable.

    Args:
        operation: Zero-argument async callable; invoked afresh on every attempt.
        classify: Maps an exception to a :class:`RetryInfo` (retryable) or None (not retryable).
        timeout_seconds: The caller's overall time budget; a retry wait that cannot fit in the
            time left gives up immediately.
        max_attempts: Total number of tries, including the first.

    Returns:
        The result of the first successful attempt.

    Raises:
        Exception: The original error of the last attempt, unchanged, when it is not
            retryable, attempts are exhausted, or the wait would exceed the time left.
    """
    started = time.monotonic()
    attempt = 0
    while True:
        attempt += 1
        try:
            return await operation()
        except Exception as exc:
            remaining = timeout_seconds - (time.monotonic() - started)
            delay = _next_delay(exc, classify, attempt, max_attempts, remaining)
            if delay is None:
                raise
            logger.info("retry: attempt %d failed (%s); retrying in %.1fs", attempt, exc, delay)
            await _sleep(delay)
