# Backend (apps/api)

Commands and repository-wide rules are in the [root AGENTS.md](../../AGENTS.md). Module paths
below are relative to `src/market_intelligence/`.

## Design rules

These are deliberate. Keep them even where a generic standard says otherwise.

- Source failures do not propagate. Agents return a `SubagentError` or a coverage gap. The broad
  `except Exception` blocks in `agents/coordinator.py`, `api.py` and `cli.py` are intentional
  boundaries.
- Conflicting claims are surfaced, never merged, deduplicated, averaged or reconciled.
- External calls go through `retry_async` in `agents/_retry.py`. Build Anthropic clients with
  `AsyncAnthropic(max_retries=0)` inside `async with`, so retries are not doubled.
- All network I/O is async (`AsyncAnthropic`, `httpx.AsyncClient`).
- Nothing is persisted; do not add a database or cache without being asked.
- Every arXiv request waits on `_ARXIV_LIMITER` (one request per 3 seconds).
- Patents are optional: a missing `PATENTSVIEW_API_KEY` or a failed call becomes a coverage gap.

## HTTP API

This API overrides generic REST standards. Do not convert it to them unless asked.

- Routes are unversioned (`GET /health`, `POST /analyze`) and unauthenticated.
- JSON fields are `snake_case`.
- Errors use FastAPI's `{"detail": ...}` shape. 500 and 503 return a fixed message, never
  exception text.

## Implementing common changes

### Add a research source

1. Add `agents/<source>.py` with `async def run(topic) -> SubagentResult`. Expected failures come
   back as a `SubagentError`, the call is bounded by `SUBAGENT_TIMEOUT_SECONDS`, and
   `duration_ms` is set with `timed()`.
2. In `agents/coordinator.py`, add a label, its `_GAP_IMPACT` entry and a `_guarded_<source>`
   wrapper. Then include the result in `asyncio.gather`, the merged findings, `_collect_gaps` and
   the `compute_latency` durations. Missing the last three loses data without an error.
3. Add `tests/test_<source>.py`, and patch the new agent in `tests/test_coordinator.py`
   (`_patched_agents`). Check `tests/test_pipeline_e2e.py` still makes no real request.

A new `FailureType` value also needs a phrase in the coordinator's `_FAILURE_PHRASE`.

### Add a field to `Finding`

Synthesis replaces the input findings with the ones the model returns. Add the field to
`_SYNTHESIS_TOOL` in `agents/synthesis.py` (and to the web search prompt if that agent should
fill it), or it is silently dropped from the report. Then update the web UI (root contract table).

### Add an API route

1. Put request and response models in `models.py`.
2. Add an `_add_<name>_route` helper in `api.py` and call it in `create_app` before the static
   mount; the mount at `/` shadows anything registered after it.
3. Declare error responses with `ErrorBody` and map exceptions to a fixed message.
4. A method other than GET or POST must be added to `ALLOWED_METHODS`, or CORS blocks it.
5. Add the path to `PROXIED_PATHS` in `apps/web/vite.config.ts`.

## Configuration

- `MODEL` is defined in `settings.py` and pinned on purpose. Change it only when asked.
- A new environment variable needs a getter in `settings.py`, an entry in `.env.example`, and a
  row in the configuration tables of both `README.md` files (root and `apps/api`). If you cannot
  edit `.env.example`, give the user the line to add.
- Retry, arXiv and web search tunables live in `config.py`.
- `SUBAGENT_TIMEOUT_SECONDS` and `PIPELINE_TIMEOUT_SECONDS` are read once at import. Agents
  import them by name, so a test overrides one on the module that uses it:
  `mocker.patch.object(academic, "SUBAGENT_TIMEOUT_SECONDS", 0.01)`.

## Code conventions

- All code passes `mypy --strict`; Python 3.12 syntax; 100-character lines.
- Modules declare `__all__` and start with `from __future__ import annotations`
  (`__init__.py` and `__main__.py` are exempt).
- Public functions and classes have Google-style docstrings (`Args`, `Returns`, `Raises`).
- Log with `logging` and lazy `%s` arguments. `print` is only for CLI output in `cli.py`.

## Tests

- One test file per source module in `tests/`; shared fixtures in `tests/conftest.py`.
  `asyncio_mode` is `auto`.
- Tests in `tests/` need no API key or network. Patch at the Anthropic SDK or HTTP boundary
  (`mock_anthropic_client`); do not mock the Pydantic models or replace `config.py`.
- Keep retry tests instant: use the `make_status_error` fixture (`retry-after: 0`) or patch
  `market_intelligence.agents._retry._sleep`. Bypass the arXiv spacing by patching
  `_ARXIV_LIMITER` with `RateLimiter(0.0)`.

## Prompts and evals

- Changing a system prompt, the synthesis tool schema, `MODEL`, how a model request is built, or
  the eval datasets or graders needs a live eval run before merge (billed, so ask first).
- `evals/runner.py` uses private members of the agents. After renaming one, update `runner.py`;
  the mypy command covers it.
