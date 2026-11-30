from __future__ import annotations

from collections.abc import Callable
from unittest.mock import MagicMock

import anthropic
import httpx
import pytest
from pytest_mock import MockerFixture

from market_intelligence.models import Finding, SubagentError, SubagentResult

__all__: list[str] = []


@pytest.fixture()
def anthropic_request() -> httpx.Request:
    """The request object needed to build Anthropic SDK errors by hand."""
    return httpx.Request("POST", "https://api.anthropic.com/v1/messages")


@pytest.fixture()
def make_status_error(
    anthropic_request: httpx.Request,
) -> Callable[[type[anthropic.APIStatusError], int], anthropic.APIStatusError]:
    """Factory for SDK status errors; ``retry-after: 0`` keeps the agents' retry instant."""

    def make(error_type: type[anthropic.APIStatusError], status: int) -> anthropic.APIStatusError:
        response = httpx.Response(status, headers={"retry-after": "0"}, request=anthropic_request)
        return error_type(f"status {status}", response=response, body=None)

    return make


@pytest.fixture()
def raw_web_finding() -> dict[str, object]:
    """One finding as the web search prompt asks the model to write it."""
    return {
        "claim": "Cells reach 300 Wh/kg.",
        "evidence_excerpt": "Measured in a lab.",
        "source_url": "https://example.com/a",
        "publication_date": "2026-01-31",
        "credibility_label": "established",
    }


@pytest.fixture()
def mock_anthropic_client(mocker: MockerFixture) -> MagicMock:
    """Patch anthropic.AsyncAnthropic and return the resulting mock."""
    mock: MagicMock = mocker.patch("anthropic.AsyncAnthropic", autospec=True)
    # Agents use ``async with AsyncAnthropic(...) as client``; entering must yield the same mock.
    mock.return_value.__aenter__.return_value = mock.return_value
    return mock


@pytest.fixture()
def sample_findings() -> list[Finding]:
    """Three representative findings covering all credibility labels."""
    return [
        Finding(
            claim="Solid-state batteries have reached commercial viability.",
            evidence_excerpt="Several OEMs have begun volume production.",
            source_url="https://example.com/solid-state-2024",
            credibility_label="established",
        ),
        Finding(
            claim="Energy density of 400 Wh/kg is achievable at scale.",
            evidence_excerpt="Lab results suggest 400 Wh/kg but scale-up is unproven.",
            source_url="https://example.com/energy-density-contested",
            credibility_label="contested",
        ),
        Finding(
            claim="Solid-state batteries will replace lithium-ion by 2026.",
            evidence_excerpt="Analyst forecast without cited methodology.",
            document_name="MarketForecast2024.pdf",
            credibility_label="unverified",
        ),
    ]


@pytest.fixture()
def timeout_error_result() -> SubagentResult:
    """A SubagentResult representing a timeout failure with no partial results."""
    return SubagentResult(
        error=SubagentError(
            failure_type="timeout",
            attempted_query="test",
            partial_results=[],
        )
    )
