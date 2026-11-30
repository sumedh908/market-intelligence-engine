# Research Pipeline: Technical

## Implementation

`coordinator.run(topic)`:

1. Calls `check_env()` (raises `ConfigurationError` if `ANTHROPIC_API_KEY` is missing).
2. Wraps `_pipeline(topic)` in `asyncio.wait_for(..., timeout=PIPELINE_TIMEOUT_SECONDS)`. On `TimeoutError` it returns `_timeout_report`: an `AnalysisReport` with one gap ("Analysis timed out after {seconds}s ..."), a fallback Markdown body, and `latency_ms.parallel` set to the deadline.

`_pipeline`:

1. Inside `async with timed()`, runs `_guarded_web_search` and `_guarded_academic` with `asyncio.gather`. Each guard catches `Exception` and converts it with `_crash_result` (`TimeoutError` becomes `timeout`, anything else `api_error`).
2. Builds the findings list from `_usable_findings`: for a result with an error, its `partial_results`; otherwise its `findings`.
3. `_collect_gaps` adds a gap per failed subagent (label "Web/news search" or "Academic/patent search", failure phrase, impact), a "No academic preprints found" gap when the academic result has no finding with a `source_url`, and the gaps returned by the academic agent (patent gaps).
4. `_synthesize` calls `synthesis.run`; on any exception it returns `_fallback_markdown` (title, bulleted claims, Coverage Gaps), the raw findings, and appends the synthesis-failed gap.
5. `compute_latency(wall_ms, [web.duration_ms, academic.duration_ms])` and `log_latency` (INFO) fill `LatencyMs`.

Failure phrases by `FailureType`: `timeout` ("timed out after {SUBAGENT_TIMEOUT_SECONDS}s"), `api_error`, `parse_error`, `network_error`, `rate_limited`.

### Instrumentation (`instrumentation.py`)

| Function | Behaviour |
| -------- | --------- |
| `timed()` | Async context manager; yields a list whose index 0 holds elapsed ms after the block (never negative) |
| `compute_latency(parallel_ms, durations)` | `LatencyMs(parallel, sequential_equivalent=sum(durations))`, both clamped to >= 0 |
| `log_latency(latency)` | INFO line `pipeline latency: parallel=...ms sequential_equivalent=...ms` |

## Data Flow

topic -> `check_env` -> gather(web, academic) -> merge findings + gaps -> synthesis (or fallback) -> `AnalysisReport`.

## Key Files

| File | Description |
| ---- | ----------- |
| `apps/api/src/market_intelligence/agents/coordinator.py` | Orchestration, gap messages, fallback report, pipeline deadline |
| `apps/api/src/market_intelligence/instrumentation.py` | Latency timing helpers |
| `apps/api/tests/test_coordinator.py` | Coordinator behaviour |
| `apps/api/tests/test_instrumentation.py` | Timing helpers |
| `apps/api/tests/test_pipeline_e2e.py` | End-to-end pipeline test |

## Edge Cases

- Because the deadline cancels the whole pipeline, a timeout report has no findings even if a subagent had finished.
- With the default timeouts, 60s per subagent plus synthesis can approach the 150s deadline.
- The pipeline deadline and `SUBAGENT_TIMEOUT_SECONDS` are read from the environment at import time.
- A "no preprints" gap is added when the academic agent succeeded with no arXiv results, since patents carry no source URL.

## Tests

```bash
uv --directory apps/api run pytest tests/test_coordinator.py tests/test_instrumentation.py tests/test_pipeline_e2e.py -v
```

Tests patch at the SDK/HTTP boundary; do not mock `config.py` or the Pydantic models (see [`apps/api/AGENTS.md`](../../../../apps/api/AGENTS.md#tests)).
