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

## Edge Cases

- Fields not in the model's JSON default: `publication_date` -> `unknown`, `credibility_label` -> `unverified`; a finding with neither `source_url` nor `document_name` is invalid and dropped.
- Empty model text yields a successful result with no findings.
- Only the first parsable `findings` object is used.

## Tests

```bash
uv --directory apps/api run pytest tests/test_web_search.py -v
```
