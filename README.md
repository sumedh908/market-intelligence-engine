# Market Intelligence Engine

A multi-agent research pipeline that investigates a technology topic and produces a structured
"Hype vs. Reality" Markdown report. Given a topic, it searches the web with Claude, queries
academic papers (arXiv) and patents (USPTO PatentsView) in parallel, and then asks Claude to
synthesise the findings. Every finding carries a credibility label (`established`, `contested`
or `unverified`), and conflicting claims are surfaced rather than resolved.

It ships as a CLI, a FastAPI service (`GET /health`, `POST /analyze`) and a small single-page
web UI (in `frontend/`) that the API can serve.

## Requirements

- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/)
- Node 22.13 or newer (only for the frontend)
- An [Anthropic API key](https://console.anthropic.com/) in `ANTHROPIC_API_KEY`

## Quick start

```bash
uv sync                                   # install runtime and dev dependencies
export ANTHROPIC_API_KEY=your-anthropic-api-key
```

On PowerShell use `$env:ANTHROPIC_API_KEY = "your-anthropic-api-key"`.

### CLI

```bash
uv run market-intelligence --help
uv run market-intelligence "solid-state batteries"           # Markdown report on stdout
uv run market-intelligence "solid-state batteries" --json    # full JSON report
uv run market-intelligence "solid-state batteries" --log-level INFO
```

Topics are 1 to 200 characters (not blank). The CLI exits with code 2 for an invalid topic and
code 1 when `ANTHROPIC_API_KEY` is missing or the pipeline fails.

### API server

```bash
uv run fastapi dev src/market_intelligence/api.py       # http://localhost:8000
curl http://localhost:8000/health
curl -X POST http://localhost:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{"topic": "solid-state batteries"}'
```

`POST /analyze` blocks until the report is ready (up to `PIPELINE_TIMEOUT_SECONDS`, 150 seconds
by default). Interactive API docs are served at `/docs`.

### Frontend (development)

With the API running on port 8000:

```bash
cd frontend
npm ci
npm run dev                                              # http://localhost:5173
```

The Vite dev server proxies `/analyze` and `/health` to `http://localhost:8000`. See
[`frontend/README.md`](frontend/README.md) for details. To let the API serve the UI itself, run
`npm run build` in `frontend/` and start the API from the repository root; it serves
`frontend/dist` (see `FRONTEND_DIST_DIR`) alongside the API routes.

## Docker

The image builds the frontend, installs the locked Python dependencies and serves both from a
single process as a non-root user.

```bash
docker build -t market-intelligence-engine .
docker run --rm -p 8000:8000 -e ANTHROPIC_API_KEY=your-anthropic-api-key market-intelligence-engine
```

Then open <http://localhost:8000> or call `http://localhost:8000/health`. Pass further settings
with `-e NAME=value` or `--env-file`. If `ANTHROPIC_API_KEY` is missing the container exits
immediately with a message naming the variable. The image has a `HEALTHCHECK` on `/health`.

**Run exactly one container instance and one uvicorn worker.** The arXiv rate limiter
(one request every three seconds, per arXiv's terms of use) lives in process memory, so each
extra worker or replica multiplies the request rate. The image starts uvicorn with
`--workers 1`; do not raise it.

**Proxy timeouts.** A request can take up to 150 seconds. Set any reverse-proxy or load-balancer
timeout above that (for example 180 seconds or more), or clients will see gateway timeouts.

## Configuration

All configuration is through environment variables. `.env.example` lists them with safe
placeholder values. The app does not load `.env` files itself; export the variables in your
shell or pass them to Docker.

| Variable | Required | Default | Meaning |
| --- | --- | --- | --- |
| `ANTHROPIC_API_KEY` | Yes | none | Anthropic API key used for web search and synthesis. |
| `SUBAGENT_TIMEOUT_SECONDS` | No | `60` | Per-subagent timeout. Must be a positive integer; invalid values fall back to the default with a warning. |
| `PIPELINE_TIMEOUT_SECONDS` | No | `150` | Deadline for the whole pipeline. Same validation as above. |
| `CORS_ALLOWED_ORIGINS` | No | `http://localhost:5173` | Comma-separated browser origins allowed to call the API. The wildcard `*` is rejected at startup. |
| `PATENTSVIEW_API_KEY` | No | unset | PatentsView API key. When unset, patent search is skipped and reported as a coverage gap. |
| `FRONTEND_DIST_DIR` | No | `frontend/dist` | Directory of the built frontend served by the API. Static files are served only if it contains `index.html`. The Docker image sets it to `/app/frontend/dist`. |
| `VITE_API_BASE_URL` | No | empty (same origin) | Frontend only, read by Vite at build time. Set it to call an API on another origin, which must then be in `CORS_ALLOWED_ORIGINS`. |

## Architecture

```
CLI / POST /analyze (topic: str)
        |
    coordinator.py   (asyncio.gather)
        |
  +-----------------+----------------------+
  |                                        |
web_search.py                          academic.py
(Claude + built-in web_search tool)    (httpx -> arXiv XML + USPTO PatentsView JSON)
  |                                        |
  +-----------------+----------------------+
                    |
              synthesis.py (Claude)
                    |
              AnalysisReport (Pydantic)
```

| File (under `src/market_intelligence/`) | Role |
| --- | --- |
| `agents/coordinator.py` | Runs the subagents in parallel and records failures as `coverage_gaps`. |
| `agents/web_search.py` | Calls Claude with the web search tool and parses JSON findings. |
| `agents/academic.py` | Queries arXiv and PatentsView. |
| `agents/synthesis.py` | Calls Claude to synthesise the Markdown report and annotated findings. |
| `models.py` | Pydantic v2 domain models (`Finding`, `SubagentResult`, `AnalysisReport`, ...). |
| `config.py` | Reads and validates environment variables; pins the model to `claude-sonnet-4-6`. |
| `instrumentation.py` | Tracks parallel wall-clock versus sequential-equivalent latency. |
| `api.py` | FastAPI app: `GET /health`, `POST /analyze`, optional static frontend. |
| `cli.py` | Argparse entry point (`--json`, `--log-level`). |

Design decisions: a subagent timeout or failure is captured and reported as a coverage gap
instead of failing the request; conflicting claims are preserved and labelled; there is no
database (each query is on demand); all network calls are async.

## Testing and linting

```bash
uv run pytest tests/ --cov=src          # backend tests; fails below 90% coverage
uv run ruff check src/ tests/           # lint
uv run ruff format --check src/ tests/  # formatting
uv run mypy src/ tests/                 # strict type check
```

Frontend (from `frontend/`):

```bash
npm ci
npm test
npm run typecheck
npm run build
```

Tests mock the Anthropic SDK and HTTP calls, so no API key or network access is needed. The CI
workflow in `.github/workflows/ci.yml` runs all of the above on every push and pull request.

## Known limitations

- A report takes up to 150 seconds and the request blocks until it is done; there is no
  streaming or job queue.
- Patent search needs a `PATENTSVIEW_API_KEY`; without one, patents are skipped and noted as a
  coverage gap.
- arXiv allows one request every three seconds, enforced per process, so run a single instance
  (see Docker above).
- `POST /analyze` has no authentication or rate limiting. Each call spends Anthropic API credit,
  so put the service behind your own access control before exposing it publicly.
- Results come from a language model with live web search; findings can be incomplete or wrong
  and should be checked against their sources.
- Nothing is persisted, and the model is pinned in `config.py` rather than configurable.

## Contributing

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE)
