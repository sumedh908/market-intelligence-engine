# Academic Search: Technical

## Implementation

`run_with_gaps(topic)` returns `(SubagentResult, list[str])`; `run(topic)` is a wrapper that drops the gaps. The coordinator uses `run_with_gaps`.

`_research` opens one `httpx.AsyncClient(timeout=SUBAGENT_TIMEOUT_SECONDS)` and runs `_fetch_arxiv` and `_fetch_patents` concurrently. If arXiv failed, the result is an error with `partial_results = patent findings`; otherwise findings are `[*papers, *patents]`. Gaps come only from patents.

### arXiv

- GET `https://export.arxiv.org/api/query` with `search_query` (`all:"multi word"` as an exact phrase, or `all:word`), `max_results=5`, `sortBy=submittedDate`, `sortOrder=descending`.
- Each attempt first calls `_ARXIV_LIMITER.wait_turn(timeout)`. `RateLimiter` is a process-wide limiter with `ARXIV_MIN_INTERVAL_SECONDS = 3.0`; if the wait would exceed the allowed time it raises `RateLimitExceededError` (mapped to `rate_limited`).
- The Atom XML is parsed with `xml.etree.ElementTree`. Entries without a summary are skipped. Each becomes a `Finding` with `claim` and `document_name` = title, excerpt = first 500 characters of the summary, `source_url` = alternate link, date = first 10 characters of `published`, label `unverified`.

### Patents

- POST `https://search.patentsview.org/api/v1/patent/` with header `X-Api-Key`, body query `{"_text_any": {"patent_title": topic}}`, fields `patent_id, patent_title, patent_abstract, patent_date`, size 5.
- Each patent becomes a `Finding` with title as claim and `document_name`, no `source_url`, label `established`.
- No key: logs INFO, returns gap `Patent search unavailable — patent coverage may be incomplete`. Failure: gap `Patent search unavailable ({reason}) — ...`.

Both calls use `retry_async(..., httpx_retry_info, ...)` inside `asyncio.wait_for`.

Failure mapping (`_failure_type`): timeouts -> `timeout`; `RateLimitExceededError` or HTTP 429 -> `rate_limited`; other HTTP status errors -> `api_error`; transport errors -> `network_error`; `ET.ParseError`/`ValueError` -> `parse_error`.

## Data Flow

topic -> (arXiv XML -> findings) and (PatentsView JSON -> findings) -> `SubagentResult` + gap list.

## Key Files

| File | Description |
| ---- | ----------- |
| `apps/api/src/market_intelligence/agents/academic.py` | arXiv and PatentsView agent, `RateLimiter` |
| `apps/api/tests/test_academic.py` | Tests with httpx mocked |

## Edge Cases

- The rate limiter is per process: run one container and one uvicorn worker.
- Patent findings have no URL, so the coordinator does not count them as "sourced" when deciding the "No academic preprints found" gap.
- A patent failure never makes the academic result an error.

## Tests

```bash
uv --directory apps/api run pytest tests/test_academic.py -v
```
