from __future__ import annotations

import pytest
from pydantic import ValidationError

from market_intelligence.models import TOPIC_MAX_LENGTH, AnalyzeRequest, Finding, SubagentError

__all__: list[str] = []

EXPECTED_TOPIC_MAX_LENGTH = 200


def test_finding_roundtrip() -> None:
    """A Finding constructed from kwargs should survive model_validate round-trip."""
    data = {
        "claim": "Test claim",
        "evidence_excerpt": "Test evidence",
        "source_url": "https://example.com",
        "credibility_label": "established",
    }
    finding = Finding.model_validate(data)
    assert finding.claim == data["claim"]
    assert finding.source_url == data["source_url"]


def test_finding_requires_source_or_document() -> None:
    """Constructing a Finding with both source_url and document_name as None raises ValueError."""
    with pytest.raises((ValueError, ValidationError)):
        Finding(
            claim="Orphan claim",
            evidence_excerpt="No source at all",
            source_url=None,
            document_name=None,
        )


def test_finding_invalid_credibility_label() -> None:
    """An unrecognised credibility_label value should raise ValidationError."""
    with pytest.raises(ValidationError):
        Finding(
            claim="Some claim",
            evidence_excerpt="Some evidence",
            source_url="https://example.com",
            credibility_label="fabricated",  # type: ignore[arg-type]
        )


def test_analyze_request_empty_topic() -> None:
    """An AnalyzeRequest with an empty string topic should raise ValidationError."""
    with pytest.raises(ValidationError):
        AnalyzeRequest(topic="")


def test_topic_max_length_constant_is_200() -> None:
    assert TOPIC_MAX_LENGTH == EXPECTED_TOPIC_MAX_LENGTH


def test_analyze_request_topic_with_surrounding_spaces_is_stripped() -> None:
    assert AnalyzeRequest(topic="  quantum computing \n").topic == "quantum computing"


@pytest.mark.parametrize("topic", ["   ", "\t\n", "  "])
def test_analyze_request_whitespace_only_topic_rejected(topic: str) -> None:
    with pytest.raises(ValidationError):
        AnalyzeRequest(topic=topic)


def test_analyze_request_topic_at_max_length_accepted() -> None:
    topic = "a" * TOPIC_MAX_LENGTH
    assert AnalyzeRequest(topic=topic).topic == topic


def test_analyze_request_topic_over_max_length_rejected() -> None:
    with pytest.raises(ValidationError):
        AnalyzeRequest(topic="a" * (TOPIC_MAX_LENGTH + 1))


def test_analyze_request_padded_topic_length_checked_after_strip() -> None:
    topic = "a" * TOPIC_MAX_LENGTH
    assert AnalyzeRequest(topic=f"  {topic}  ").topic == topic


@pytest.mark.parametrize("failure_type", ["network_error", "rate_limited"])
def test_subagent_error_new_failure_types_valid(failure_type: str) -> None:
    error = SubagentError.model_validate(
        {"failure_type": failure_type, "attempted_query": "quantum computing"}
    )
    assert error.failure_type == failure_type


def test_subagent_error_unknown_failure_type_rejected() -> None:
    with pytest.raises(ValidationError):
        SubagentError.model_validate({"failure_type": "meltdown", "attempted_query": "q"})
