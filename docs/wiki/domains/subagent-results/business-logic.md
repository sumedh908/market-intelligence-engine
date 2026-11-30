# Subagent Results: Business Logic

## Domain Purpose

Defines how the outcome of each research subagent is represented, and how failures turn into coverage gaps instead of errors. This is the "error resilience" rule from [architecture ADR-1](../../project/architecture.md#adr-1-error-resilience).

## Core Rules

- Subagents (`web_search.run`, `academic.run_with_gaps`) never raise for API, network, timeout, rate-limit or parse failures; they return a `SubagentResult` whose `error` is a `SubagentError`.
- `failure_type` is one of `timeout`, `api_error`, `parse_error`, `network_error`, `rate_limited`.
- An error keeps `partial_results` (findings gathered before the failure). The coordinator uses them: for a result with an error, `partial_results` are used; otherwise `findings`.
- The coordinator also guards each subagent: an unexpected exception becomes an error result (`timeout` for `TimeoutError`, else `api_error`).
- Each failed subagent produces a coverage gap: `{label} {phrase} — {impact}`.

| Label | Impact text |
| ----- | ----------- |
| Web/news search | marketing claim coverage may be incomplete |
| Academic/patent search | peer-reviewed and patent coverage may be incomplete |

| `failure_type` | Phrase |
| -------------- | ------ |
| `timeout` | timed out after {SUBAGENT_TIMEOUT_SECONDS}s |
| `api_error` | failed with an API error |
| `parse_error` | returned an unparseable response |
| `network_error` | could not reach the network |
| `rate_limited` | was rate limited |

- Extra gaps: "No academic preprints found for this topic" when the academic search succeeded but no finding has a `source_url`; patent gaps returned by the academic agent; "Synthesis failed ..." when synthesis raises.
- Gaps are reported in `AnalysisReport.coverage_gaps` and in the report's Coverage Gaps section, never raised.
- The only exception that escapes the coordinator is `ConfigurationError` (missing `ANTHROPIC_API_KEY`).

## Workflows

1. Coordinator launches both subagents with `asyncio.gather`.
2. Each returns a `SubagentResult` with `duration_ms`.
3. For each error, a gap is built; usable findings (partial or full) are merged.
4. Synthesis receives findings and gaps.
5. If the pipeline deadline passes, a timeout-only report replaces everything.

## Edge Cases

- A crash result has no partial results and `duration_ms` 0.
- An incomplete web search response (token limit, unfinished paused turn) is a `parse_error` with parsed findings kept as partial results.
- If arXiv fails, patent findings are kept as partial results of the academic error.
- Retries are not recorded in the result; see [retry-resilience](../../features/retry-resilience/technical.md).
