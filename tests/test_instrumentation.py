from __future__ import annotations

import pytest

from market_intelligence.instrumentation import compute_latency, timed
from market_intelligence.models import LatencyMs

__all__: list[str] = []


@pytest.mark.asyncio
async def test_parallel_less_than_sequential_equivalent() -> None:
    """parallel_ms should be less than sequential_equivalent when agents ran concurrently."""
    latency = compute_latency(parallel_ms=300, individual_durations=[200, 250])
    assert latency.parallel < latency.sequential_equivalent


@pytest.mark.asyncio
async def test_single_subagent_sequential_equals_duration() -> None:
    """With one subagent, sequential_equivalent should equal its individual duration."""
    latency = compute_latency(parallel_ms=150, individual_durations=[150])
    assert latency.sequential_equivalent == 150


@pytest.mark.asyncio
async def test_negative_delta_clamped_to_zero() -> None:
    """Negative inputs for parallel_ms or individual durations are clamped to zero."""
    latency = compute_latency(parallel_ms=-10, individual_durations=[-5, -3])
    assert latency.parallel == 0
    assert latency.sequential_equivalent == 0
