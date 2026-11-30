from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import anthropic
import httpx
import pytest
from pytest_mock import MockerFixture

from market_intelligence.agents import synthesis
from market_intelligence.models import Finding

__all__: list[str] = []

_GAP = "Web/news search timed out after 60s — marketing claim coverage may be incomplete"
_OTHER_GAP = "Academic/patent search returned an unparseable response"


@pytest.fixture(autouse=True)
def _instant_retry_backoff(mocker: MockerFixture) -> None:
    mocker.patch("market_intelligence.agents._retry._sleep", new=AsyncMock())


def _make_tool_response(markdown_report: str, findings_data: object) -> MagicMock:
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
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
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
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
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
    mock_anthropic_client: MagicMock,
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
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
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


@pytest.mark.asyncio
async def test_run_sends_literal_values_and_no_averaging_rule_to_model(
    mock_anthropic_client: MagicMock,
) -> None:
    """Both contested values reach the model verbatim, with an explicit never-combine rule."""
    findings = [
        Finding(
            claim="Energy density is 400 Wh/kg.",
            evidence_excerpt="Vendor claim of 400 Wh/kg.",
            source_url="https://example.com/vendor",
        ),
        Finding(
            claim="Energy density is 250 Wh/kg.",
            evidence_excerpt="Independent test measured 250 Wh/kg.",
            document_name="independent-test.pdf",
        ),
    ]
    report_text = "## Contested Findings\n- 400 Wh/kg (vendor)\n- 250 Wh/kg (independent)\n"
    create = AsyncMock(return_value=_make_tool_response(report_text, []))
    mock_anthropic_client.return_value.messages.create = create

    markdown, annotated = await synthesis.run("battery energy density", findings)

    assert create.await_args is not None
    kwargs = create.await_args.kwargs
    assert "never combine" in kwargs["system"]
    assert "400 Wh/kg" in kwargs["messages"][0]["content"]
    assert "250 Wh/kg" in kwargs["messages"][0]["content"]
    assert "325" not in markdown
    assert annotated == findings  # empty model annotations fall back to the inputs


@pytest.mark.asyncio
async def test_run_api_error_falls_back_to_input_findings(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """A synthesis API failure must not lose evidence or raise."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(
        side_effect=anthropic.APIConnectionError(request=MagicMock())
    )

    markdown, annotated = await synthesis.run("topic", sample_findings)

    assert "Synthesis unavailable" in markdown
    assert annotated == sample_findings


@pytest.mark.asyncio
async def test_run_empty_findings_skips_model_call(mock_anthropic_client: MagicMock) -> None:
    """With nothing to synthesize, no API call is made."""
    create = AsyncMock()
    mock_anthropic_client.return_value.messages.create = create

    markdown, annotated = await synthesis.run("topic", [])

    create.assert_not_awaited()
    assert annotated == []
    assert "No findings" in markdown


def _create_returning(mock_client: MagicMock, response: MagicMock) -> AsyncMock:
    create = AsyncMock(return_value=response)
    mock_client.return_value.messages.create = create
    return create


@pytest.mark.asyncio
async def test_run_coverage_gaps_appear_in_coverage_gaps_section(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """Gaps passed in are rendered under the report's Coverage Gaps heading (AE4)."""
    report = "# Report\n\n## Coverage Gaps\nNone reported.\n\n## Appendix\nExtra.\n"
    create = _create_returning(mock_anthropic_client, _make_tool_response(report, []))

    markdown, _ = await synthesis.run("topic", sample_findings, [_GAP, _OTHER_GAP])

    section = markdown.split("## Coverage Gaps")[1].split("## Appendix")[0]
    assert f"- {_GAP}" in section
    assert f"- {_OTHER_GAP}" in section
    assert markdown.endswith("Extra.\n")
    assert create.await_args is not None
    assert _GAP in create.await_args.kwargs["messages"][0]["content"]


@pytest.mark.asyncio
async def test_run_coverage_gaps_get_a_section_when_model_omits_it(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """If the model leaves out the Coverage Gaps section, it is appended."""
    _create_returning(mock_anthropic_client, _make_tool_response("# Report\n\nBody.", []))

    markdown, _ = await synthesis.run("topic", sample_findings, [_GAP])

    assert markdown.rstrip().endswith(f"## Coverage Gaps\n- {_GAP}")


@pytest.mark.asyncio
async def test_run_gap_already_in_report_is_not_duplicated(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """A gap the model already wrote verbatim is left alone."""
    report = f"# Report\n\n## Coverage Gaps\n- {_GAP}\n"
    _create_returning(mock_anthropic_client, _make_tool_response(report, []))

    markdown, _ = await synthesis.run("topic", sample_findings, [_GAP])

    assert markdown == report


@pytest.mark.asyncio
async def test_run_without_gaps_argument_leaves_report_untouched(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """The gaps parameter is optional so existing callers keep working."""
    create = _create_returning(mock_anthropic_client, _make_tool_response("# Report\n", []))

    markdown, _ = await synthesis.run("topic", sample_findings)

    assert markdown == "# Report\n"
    assert create.await_args is not None
    assert "Coverage gaps to report" not in create.await_args.kwargs["messages"][0]["content"]


@pytest.mark.asyncio
async def test_run_empty_findings_still_reports_coverage_gaps(
    mock_anthropic_client: MagicMock,
) -> None:
    """When every source failed, the stub report still lists why."""
    markdown, annotated = await synthesis.run("topic", [], [_GAP])

    assert annotated == []
    assert f"- {_GAP}" in markdown


@pytest.mark.asyncio
async def test_run_no_tool_block_falls_back_to_stub_and_input_findings(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """A response without the synthesis tool call yields the stub, keeping the evidence."""
    text_block = MagicMock()
    text_block.type = "text"
    response = MagicMock()
    response.content = [text_block]
    _create_returning(mock_anthropic_client, response)

    markdown, annotated = await synthesis.run("topic", sample_findings, [_GAP])

    assert "Synthesis unavailable" in markdown
    assert f"- {_GAP}" in markdown
    assert annotated == sample_findings


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_findings", ["oops", {"claim": "x"}, None])
async def test_run_non_list_annotated_findings_falls_back_to_stub(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding], bad_findings: object
) -> None:
    """A non-list annotated_findings is unusable: stub report, input findings."""
    _create_returning(mock_anthropic_client, _make_tool_response("# Model report\n", bad_findings))

    markdown, annotated = await synthesis.run("topic", sample_findings)

    assert "Synthesis unavailable" in markdown
    assert "Model report" not in markdown
    assert annotated == sample_findings


@pytest.mark.asyncio
async def test_run_blank_markdown_falls_back_to_stub(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """An empty report from the model is not shown to the user."""
    _create_returning(mock_anthropic_client, _make_tool_response("   ", []))

    markdown, annotated = await synthesis.run("topic", sample_findings)

    assert "Synthesis unavailable" in markdown
    assert annotated == sample_findings


@pytest.mark.asyncio
async def test_run_malformed_annotated_item_is_skipped_and_rest_kept(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """One bad annotated item does not discard the valid ones."""
    items: list[object] = [
        sample_findings[0].model_dump(),
        {"claim": "no evidence or source"},
        "not an object",
        sample_findings[1].model_dump(),
    ]
    _create_returning(mock_anthropic_client, _make_tool_response("# Report\n", items))

    _, annotated = await synthesis.run("topic", sample_findings)

    assert annotated == sample_findings[:2]


@pytest.mark.asyncio
async def test_run_call_exceeding_timeout_falls_back_with_gap(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding], mocker: MockerFixture
) -> None:
    """A model call that outlives SUBAGENT_TIMEOUT_SECONDS yields the fallback, not a raise."""
    mocker.patch.object(synthesis, "SUBAGENT_TIMEOUT_SECONDS", 0.01)

    async def _never_returns(**_: object) -> MagicMock:
        await asyncio.sleep(5)
        return _make_tool_response("# late", [])

    mock_anthropic_client.return_value.messages.create = _never_returns

    markdown, annotated = await synthesis.run("topic", sample_findings, [_GAP])

    assert "Synthesis timed out" in markdown
    assert f"- {_GAP}" in markdown
    assert annotated == sample_findings


@pytest.mark.asyncio
async def test_run_connection_error_falls_back_with_gap_after_one_retry(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """APIConnectionError is retried once, then the fallback lists a network-error gap."""
    create = AsyncMock(side_effect=anthropic.APIConnectionError(request=MagicMock()))
    mock_anthropic_client.return_value.messages.create = create

    markdown, annotated = await synthesis.run("topic", sample_findings)

    assert "Synthesis failed with a network error" in markdown
    assert annotated == sample_findings
    assert create.await_count == 2


@pytest.mark.asyncio
async def test_run_rate_limit_error_falls_back_with_gap(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """RateLimitError never propagates; the fallback lists a rate-limit gap."""
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.RateLimitError(
        "slow down", response=httpx.Response(429, request=request), body=None
    )
    mock_anthropic_client.return_value.messages.create = AsyncMock(side_effect=error)

    markdown, annotated = await synthesis.run("topic", sample_findings)

    assert "Synthesis was rate limited" in markdown
    assert "## Coverage Gaps" in markdown
    assert annotated == sample_findings


@pytest.mark.asyncio
async def test_run_closes_the_anthropic_client_on_failure(
    mock_anthropic_client: MagicMock, sample_findings: list[Finding]
) -> None:
    """The client is released even when the model call fails and the fallback is returned."""
    mock_anthropic_client.return_value.messages.create = AsyncMock(side_effect=TimeoutError())

    await synthesis.run("batteries", sample_findings)

    mock_anthropic_client.return_value.__aexit__.assert_awaited_once()


def test_build_user_content_without_gaps_omits_gap_section(
    sample_findings: list[Finding],
) -> None:
    """Without gaps the message holds only the topic and the findings JSON."""
    content = synthesis._build_user_content("batteries", sample_findings, [])

    assert content.startswith("Topic: batteries\n\nFindings to synthesize:\n")
    assert sample_findings[0].claim in content
    assert "Coverage gaps to report" not in content


def test_build_user_content_with_gaps_lists_each_gap_as_bullet(
    sample_findings: list[Finding],
) -> None:
    """Every gap is appended as its own bullet under the coverage-gap heading."""
    content = synthesis._build_user_content("batteries", sample_findings, [_GAP, _OTHER_GAP])

    assert content.endswith(f"Coverage gaps to report:\n- {_GAP}\n- {_OTHER_GAP}")
