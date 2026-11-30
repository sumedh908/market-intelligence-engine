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
| `apps/api/evals/test_synthesis_eval.py` | Prompt eval: live cases (real API, billed) |
| `apps/api/evals/synthesis_grading.py` | Case model and grading for the eval |
| `apps/api/evals/datasets/synthesis.json` | Fixed findings, gaps and forbidden values for the eval |
| `apps/api/tests/test_eval_synthesis_grading.py` | Offline tests of the eval grading |

## Edge Cases

- Gap enforcement is a plain substring check (`gap not in markdown`).
- Synthesis can fail without the pipeline failing: the coordinator additionally catches any exception from `synthesis.run` (see [research-pipeline](../research-pipeline/technical.md)).
- The conflict rules rely on the prompt; at runtime the code only validates shape, not that conflicts were labelled correctly. The [prompt eval](#prompt-eval) checks this for fixed cases, on demand.

## Tests

```bash
uv --directory apps/api run pytest tests/test_synthesis.py -v
```

## Prompt Eval

Unlike the tests above, the eval cases do not mock the Anthropic SDK. They are billed and run by
hand; see [when to run them](../../../../apps/api/evals/README.md#when-to-run).

```bash
make eval K=synthesis   # uv --directory apps/api run pytest evals/ -m eval -k synthesis
```

- Sends the agent's own request (through `evals/runner.py`) and grades the raw `tool_use` input, bypassing `run`, `_interpret`, `_with_coverage_gaps` and `_fallback`, so repairs cannot hide a prompt failure.
- Four cases: two conflicting adoption statistics; one dissenting source among four; two sources reporting the same figure against a third; and conflicting market forecasts beside an unrelated finding. Every conflicting claim must be labelled `contested`.
- Checks that every input claim is kept with exactly the same text, each input value appears in the report, the listed averages do not appear, and each gap is verbatim under `Coverage Gaps`.
- A call that exceeds `SUBAGENT_TIMEOUT_SECONDS` is reported as an `infrastructure_failure`. A rejected request (400 or 404) raises an error instead, because it needs a code fix.
- Does not judge report quality, other sections or labels without an expected value.

Shared harness and grading detail: [LLM prompt evals](../llm-prompt-evals/technical.md). Full guide: [evals README](../../../../apps/api/evals/README.md).
