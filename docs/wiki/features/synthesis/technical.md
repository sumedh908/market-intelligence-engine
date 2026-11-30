# Synthesis: Technical

## Implementation

`synthesis.run(topic, findings, coverage_gaps=())` returns `(markdown_report, annotated_findings)`.

1. No findings: returns `# {topic}\n\nNo findings available to synthesize.` plus gaps, and `[]`. No API call.
2. Otherwise opens `AsyncAnthropic(max_retries=0)` and calls `messages.create` with `max_tokens=8192`, the system prompt, one forced tool (`tool_choice` = `synthesis_result`) and a user message built by `_build_user_content`: topic, findings as JSON, and a bulleted gap list when present. The call is wrapped in `retry_async(... anthropic_retry_info ...)` inside `asyncio.wait_for(..., SUBAGENT_TIMEOUT_SECONDS)`.
3. The `synthesis_result` tool schema requires `markdown_report` (string) and `annotated_findings` (array of findings with `credibility_label` enum). `_interpret` reads that tool block; a missing block, empty Markdown or non-list findings fall back via `_fallback`.
4. `_with_coverage_gaps` ensures every gap string appears in the report: it appends missing gaps to an existing "Coverage Gaps" heading, or adds a `## Coverage Gaps` section.
5. `_parse_annotated` validates items one by one and skips malformed ones; if none are valid, the input findings are returned.

System prompt rules (summary): surface conflicts; never combine, average or reconcile statistics; label all sources of a conflict `contested`; classify credibility from source quality and corroboration; include every finding; list gaps verbatim.

`_fallback`: stub `# {topic}\n\nSynthesis unavailable ({reason}).` plus a gap `Synthesis {reason} — findings are not analysed for conflicts`; reasons: timed out after Ns, was rate limited, failed with a network error, failed with an API error, returned no usable result, returned a malformed result. Only `TimeoutError` and `anthropic.APIError` are caught.

## Data Flow

findings + gaps -> prompt -> forced tool call -> `markdown_report` + `annotated_findings` -> gaps guaranteed present -> `(str, list[Finding])`.

## Key Files

| File | Description |
| ---- | ----------- |
| `apps/api/src/market_intelligence/agents/synthesis.py` | Synthesis agent, tool schema, gap enforcement |
| `apps/api/tests/test_synthesis.py` | Tests with the Anthropic SDK mocked |

## Edge Cases

- Gap enforcement is a plain substring check (`gap not in markdown`).
- Synthesis can fail without the pipeline failing: the coordinator additionally catches any exception from `synthesis.run` (see [research-pipeline](../research-pipeline/technical.md)).
- The conflict rules rely on the prompt; the code only validates shape, not that conflicts were labelled correctly.

## Tests

```bash
uv --directory apps/api run pytest tests/test_synthesis.py -v
```
