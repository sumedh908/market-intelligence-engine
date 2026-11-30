# API and CLI: Technical

## Implementation

### API (`api.py`)

`create_app(frontend_dir=None)` builds `FastAPI(title="Market Intelligence Engine", version=__version__)`, adds `CORSMiddleware` (origins from `get_cors_origins()`, methods `GET`/`POST`, header `Content-Type`), registers routes, and mounts `SpaStaticFiles` at `/` only if the frontend directory contains `index.html`. The module exposes `app = create_app()`.

| Route | Behaviour |
| ----- | --------- |
| `GET /health` | `{"status": "ok"}` |
| `POST /analyze` | Body `AnalyzeRequest`; returns `AnalysisReport`. `ConfigurationError` -> 503 "The service is not configured correctly."; any other exception -> 500 "The analysis could not be completed."; both documented with `ErrorBody` |

`SpaStaticFiles` falls back to `index.html` on 404 so client-side routes survive a refresh. Because it mounts at `/`, API routes registered before it take precedence.

### CLI (`cli.py`, `__main__.py`)

- Entry point `market-intelligence` (`project.scripts`) -> `cli:main`; `python -m market_intelligence` calls the same `main`.
- Arguments: positional `topic`, `--json`, `--log-level` (`DEBUG|INFO|WARNING|ERROR`, default `WARNING`, logs to stderr).
- The topic is validated via `AnalyzeRequest`; invalid -> `parser.error` (exit 2).
- `asyncio.run(coordinator.run(topic))`; `ConfigurationError` -> message on stderr, exit 1; other exception -> "Pipeline failed: ..." on stderr, exit 1.
- Output: `report.model_dump_json(indent=2)` with `--json`, else `report.markdown_report`.

## Data Flow

Request body or argv -> `AnalyzeRequest` validation -> `coordinator.run` -> `AnalysisReport` -> JSON response or stdout.

## Key Files

| File | Description |
| ---- | ----------- |
| `apps/api/src/market_intelligence/api.py` | FastAPI app, error handling, SPA static serving |
| `apps/api/src/market_intelligence/cli.py` | Argparse CLI |
| `apps/api/src/market_intelligence/__main__.py` | `python -m` entry |
| `apps/api/tests/test_api.py`, `apps/api/tests/test_cli.py` | Tests |

## Edge Cases

- `POST /analyze` blocks up to `PIPELINE_TIMEOUT_SECONDS` (150s default); set proxy timeouts above that.
- No authentication or rate limiting exists; every call spends Anthropic credit.
- The `/` static mount is skipped silently if `index.html` is missing (the API still works).

## Tests

```bash
uv --directory apps/api run pytest tests/test_api.py tests/test_cli.py -v
```
