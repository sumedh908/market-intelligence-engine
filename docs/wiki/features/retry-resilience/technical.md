# Retry and Resilience: Technical

## Implementation

### Retry (`agents/_retry.py`)

`retry_async(operation, classify, *, timeout_seconds, max_attempts=RETRY_MAX_ATTEMPTS)` calls `operation()` afresh each attempt. On exception, `_next_delay` decides:

- `classify(exc)` returns `None` -> not retryable, re-raise the original error.
- Attempt count reached `max_attempts` -> re-raise.
- Delay = the `Retry-After` seconds if given, else `min(1.0 * 2 ** (attempt - 1), 10.0)`.
- If delay exceeds the time left of `timeout_seconds` -> log a warning and re-raise.
- Otherwise log INFO and sleep, then retry.

Classifiers:

| Function | Retryable | Not retryable |
| -------- | --------- | ------------- |
| `httpx_retry_info` | `HTTPStatusError` 429/5xx (with `Retry-After`), other `TransportError` | `TimeoutException`, other 4xx |
| `anthropic_retry_info` | `APIConnectionError`, `APIStatusError` 429/5xx | `APITimeoutError`, other statuses |

Helpers: `is_retryable_status`, `parse_retry_after` (seconds only; HTTP dates and negatives give `None`), `RetryInfo`.

### Config (`config.py`)

| Constant | Value |
| -------- | ----- |
| `MODEL` | `claude-sonnet-4-6` |
| `RETRY_MAX_ATTEMPTS` | 2 (total tries including the first) |
| `RETRY_INITIAL_DELAY_SECONDS` / `RETRY_MAX_DELAY_SECONDS` | 1.0 / 10.0 |
| `ARXIV_MIN_INTERVAL_SECONDS` | 3.0 |
| `WEB_SEARCH_MAX_USES` / `WEB_SEARCH_MAX_CONTINUATIONS` | 5 / 2 |
| `SUBAGENT_TIMEOUT_SECONDS` | env, default 60 |
| `PIPELINE_TIMEOUT_SECONDS` | env, default 150 |

Functions: `parse_positive_int_env(name, default)` (never raises; warns and falls back), `check_env()` (raises `ConfigurationError` without `ANTHROPIC_API_KEY`), `get_cors_origins()` / `parse_cors_origins()` (rejects `*`), `get_frontend_dist_dir()` (env var wins; only an editable install falls back to `apps/web/dist`), `get_patentsview_api_key()` (blank counts as unset). These typed getters live in `settings.py`; `config.py` re-exports them and holds the retry and web search tunables.

## Data Flow

caller timeout budget -> `retry_async` -> classify -> sleep or raise -> caller's `asyncio.wait_for` enforces the hard limit.

## Key Files

| File | Description |
| ---- | ----------- |
| `apps/api/src/market_intelligence/agents/_retry.py` | Shared retry policy |
| `apps/api/src/market_intelligence/settings.py` | Typed env getters, `Settings` snapshot, `ConfigurationError` |
| `apps/api/src/market_intelligence/config.py` | Re-exports the getters; retry, arXiv and web search tunables |
| `apps/api/tests/test_retry.py` | Retry tests |
| `apps/api/tests/test_config.py` | Config tests |
| `apps/api/tests/test_settings.py` | Settings tests |

## Edge Cases

- Timeouts are never retried; they become `timeout` failures upstream.
- Timeout env vars are read at import time; each agent re-reads `SUBAGENT_TIMEOUT_SECONDS` via a `_timeout_seconds()` helper at call time so tests can override it.
- Anthropic clients use `max_retries=0` so the SDK does not retry on top of this policy.

## Tests

```bash
uv --directory apps/api run pytest tests/test_retry.py tests/test_config.py tests/test_settings.py -v
```
