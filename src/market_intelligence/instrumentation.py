from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from .models import LatencyMs

__all__ = ["timed", "compute_latency"]

logger = logging.getLogger(__name__)

_MS_PER_SECOND = 1000


@asynccontextmanager
async def timed() -> AsyncIterator[list[int]]:
    """Async context manager that records wall-clock elapsed milliseconds.

    Yields a mutable list; after the block exits, index 0 holds the duration.

    Usage::

        async with timed() as ms:
            await some_work()
        duration = ms[0]
    """
    elapsed: list[int] = []
    start = time.perf_counter()
    try:
        yield elapsed
    finally:
        elapsed.append(max(0, int((time.perf_counter() - start) * _MS_PER_SECOND)))


def compute_latency(parallel_ms: int, individual_durations: list[int]) -> LatencyMs:
    """Build a LatencyMs from observed parallel wall time and per-agent durations.

    sequential_equivalent is the sum of all individual_durations.
    Both values are clamped to >= 0.
    """
    sequential = max(0, sum(individual_durations))
    return LatencyMs(
        parallel=max(0, parallel_ms),
        sequential_equivalent=sequential,
    )
