from __future__ import annotations

import pytest
from pydantic import ValidationError

from market_intelligence.models import AnalyzeRequest, Finding

__all__: list[str] = []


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
