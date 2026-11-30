# Web Search: Technical

## Implementation

`web_search.run(topic)` times `_search(topic)` with `timed()` and returns the result with `duration_ms` set.

`_search` opens `anthropic.AsyncAnthropic(max_retries=0)` (the shared retry policy owns retrying) and runs `_call_model` under `asyncio.wait_for(..., SUBAGENT_TIMEOUT_SECONDS)`.

`_call_model`:

- User message: `Research market intelligence for: {topic}`.
- Tool: `{"type": "web_search_20250305", "name": "web_search", "max_uses": WEB_SEARCH_MAX_USES}` (5).
- `max_tokens` 4096; system prompt asks for a JSON object `{"findings": [...]}` only.
- If `stop_reason == "pause_turn"`, the assistant content is appended and the call repeated, up to `WEB_SEARCH_MAX_CONTINUATIONS` (2) extra times. Text from all turns is joined.
- Each API call goes through `retry_async(..., anthropic_retry_info, timeout_seconds=...)`.

Parsing (`_json_candidates`, `_extract_findings_list`, `_parse_findings`): tries the whole text, then fenced code blocks, then any embedded JSON object, taking the first dict with a `findings` list. Each item is validated with `Finding.model_validate`; invalid items are dropped.

`_result_from_output`: if `stop_reason` is `max_tokens` or `pause_turn`, returns an error `parse_error` with whatever findings could be parsed as `partial_results`; otherwise a normal `SubagentResult`.

Failure mapping (`_failure_for`): `TimeoutError`/`APITimeoutError` -> `timeout`; `RateLimitError` -> `rate_limited`; `APIConnectionError` -> `network_error`; other `APIError` -> `api_error`; `ValueError`/`TypeError` -> `parse_error`.

## Data Flow

topic -> Claude + web search tool (with retries, continuations) -> text -> JSON findings -> validated `Finding` list -> `SubagentResult`.

## Key Files

| File | Description |
| ---- | ----------- |
| `apps/api/src/market_intelligence/agents/web_search.py` | The web search subagent |
| `apps/api/src/market_intelligence/agents/_retry.py` | Retry helper used for the Claude call |
| `apps/api/tests/test_web_search.py` | Tests with the Anthropic SDK mocked |
| `apps/api/evals/test_web_search_eval.py` | Prompt eval: live cases (real API, billed) |
| `apps/api/evals/web_search_grading.py` | Case model and grading for the eval |
| `apps/api/evals/datasets/web_search.json` | Fixed topics and minimum finding counts for the eval |
| `apps/api/tests/test_eval_web_search_grading.py` | Offline tests of the eval grading |

## Edge Cases

- Fields not in the model's JSON default: `publication_date` -> `unknown`, `credibility_label` -> `unverified`; a finding with neither `source_url` nor `document_name` is invalid and dropped.
- Empty model text yields a successful result with no findings.
- Only the first parsable `findings` object is used.

## Tests

```bash
uv --directory apps/api run pytest tests/test_web_search.py -v
```

## Prompt Eval

Unlike the tests above, the eval cases do not mock the Anthropic SDK. They are billed and run by
hand; see [when to run them](../../../../apps/api/evals/README.md#when-to-run).

```bash
make eval K=web_search   # uv --directory apps/api run pytest evals/ -m eval -k web_search
```

- Sends the agent's own request (through `evals/runner.py`), limited by the agent's timeout (`SUBAGENT_TIMEOUT_SECONDS`), and grades the raw text and `stop_reason`.
- Three topics, one of them niche enough that zero findings is allowed (reported as a warning).
- Stricter than the parser: the text must be a bare JSON object, so fenced or prose-wrapped JSON fails, and every finding needs all five prompted keys, a `source_url` and a `YYYY-MM-DD` or `unknown` date.
- Timeouts, connection errors, rate limits, server errors and authentication errors are reported as an `infrastructure_failure`, tagged with the agent's failure type. A rejected request (400 or 404) raises an error instead, because it needs a code fix.
- Checks structure only: not whether findings are true or their URLs support them.
- Worst case per topic: 3 model calls (2 continuations), each with up to 5 searches and one retry.

Shared harness and grading detail: [LLM prompt evals](../llm-prompt-evals/technical.md). Full guide: [evals README](../../../../apps/api/evals/README.md).
