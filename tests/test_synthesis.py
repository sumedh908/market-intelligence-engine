from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from market_intelligence.agents import synthesis
from market_intelligence.models import Finding

__all__: list[str] = []


def _make_tool_response(markdown_report: str, findings_data: list[dict]) -> MagicMock:  # type: ignore[type-arg]
    tool_block = MagicMock()
    tool_block.type = "tool_use"
    tool_block.name = "synthesis_result"
    tool_block.input = {
        "markdown_report": markdown_report,
        "annotated_findings": findings_data,
    }
    response = MagicMock()
    response.content = [tool_block]
    return response


@pytest.mark.asyncio
async def test_run_non_conflicting_findings_both_cited(
    mock_anthropic_client, sample_findings
) -> None:
    """Non-conflicting findings should all appear cited in the generated report."""
    report_text = "# Solid-State Batteries\n\n## Key Findings\n" + "\n".join(
        f"- {f.claim}" for f in sample_findings
    )
    findings_data = [f.model_dump() for f in sample_findings]
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_tool_response(report_text, findings_data)
    )

    markdown, annotated = await synthesis.run("solid-state batteries", sample_findings)

    for finding in sample_findings:
        assert finding.claim in markdown
    assert len(annotated) == len(sample_findings)


@pytest.mark.asyncio
async def test_run_unknown_dates_renders_without_error(
    mock_anthropic_client, sample_findings
) -> None:
    """Findings with publication_date='unknown' should render cleanly without raising."""
    # sample_findings already has entries with publication_date defaults
    findings_data = [f.model_dump() for f in sample_findings]
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_tool_response("# Report\n\nAll findings synthesized.", findings_data)
    )

    markdown, annotated = await synthesis.run("batteries", sample_findings)

    assert isinstance(markdown, str)
    assert len(annotated) == len(sample_findings)


@pytest.mark.asyncio
async def test_run_conflicting_values_both_preserved_not_averaged(
    mock_anthropic_client,
) -> None:
    """Conflicting numeric claims must both appear in the report, not averaged."""
    f1 = Finding(
        claim="Energy density reaches 300 Wh/kg.",
        evidence_excerpt="Lab result A reports 300 Wh/kg.",
        source_url="https://example.com/source-a",
        credibility_label="established",
    )
    f2 = Finding(
        claim="Energy density reaches 500 Wh/kg.",
        evidence_excerpt="Lab result B reports 500 Wh/kg.",
        source_url="https://example.com/source-b",
        credibility_label="contested",
    )
    findings = [f1, f2]
    report_text = (
        "# Battery Report\n\n"
        "## Conflicts & Contested Claims\n"
        "- Source A claims 300 Wh/kg\n"
        "- Source B claims 500 Wh/kg\n"
    )
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_tool_response(report_text, [f.model_dump() for f in findings])
    )

    markdown, annotated = await synthesis.run("battery energy density", findings)

    assert "300 Wh/kg" in markdown
    assert "500 Wh/kg" in markdown
    assert len(annotated) == 2


@pytest.mark.asyncio
async def test_run_no_silent_drop_of_minority_source(
    mock_anthropic_client, sample_findings
) -> None:
    """A minority-view finding must appear in the report even when outvoted."""
    minority_claim = sample_findings[2].claim
    report_text = "# Report\n\n## Key Findings\n" + "\n".join(
        f"- {f.claim}" for f in sample_findings
    )
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        return_value=_make_tool_response(report_text, [f.model_dump() for f in sample_findings])
    )

    markdown, annotated = await synthesis.run("solid-state batteries", sample_findings)

    assert minority_claim in markdown
    assert any(f.claim == minority_claim for f in annotated)
