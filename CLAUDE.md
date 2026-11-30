# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

**Layout:** monorepo with the Python backend in `apps/api` (uv), the Vite web UI in `apps/web` (npm)
and the container build in `infra/docker`. **Package managers:** `uv` (not pip directly) and `npm`.
Run every command from the **repository root**; the root `Makefile` is the entrypoint and each
target delegates to `uv --directory apps/api ...` or `npm --prefix apps/web ...`.

```bash
make install       # uv sync (apps/api) + npm ci (apps/web and root, installs git hooks)
make lint          # ruff (apps/api) + ESLint and Prettier checks (apps/web)
make format        # apply lint fixes and formatting to both apps
make typecheck     # mypy --strict (apps/api) + tsc (apps/web)
make test          # pytest with coverage gate (fail_under 90) + vitest
make eval          # live prompt evals in apps/api/evals (billed API calls); K=<expression> narrows
make build         # tsc + vite build of apps/web
make dev-api       # uvicorn market_intelligence.api:app --reload --port 8000
make dev-web       # Vite dev server on port 5173
make docker-build  # docker build -f infra/docker/Dockerfile from the repo root
docker compose up --build   # local run of the image (single api service)

uv --directory apps/api run market-intelligence "topic"          # Run CLI
uv --directory apps/api run market-intelligence "topic" --json   # CLI with JSON output

uv --directory apps/api run pytest tests/                        # All backend tests
uv --directory apps/api run pytest tests/test_coordinator.py     # Single test file
uv --directory apps/api run pytest tests/ -v --cov=src           # With coverage
npm --prefix apps/web test                                       # Web tests

npm run lint                                                     # Same as make lint
npm run format                                                   # Same as make format
uv --directory apps/api run mypy src tests evals                 # Type check (strict mode)
```

**Git hooks** (Lefthook, `lefthook.yml`, installed by `npm install` at the root): `pre-commit`
fixes and re-stages staged files in both apps; `post-merge` and `post-rewrite` (rebase only) run
`uv sync --locked`. The root `package.json` holds repository tooling only.

`uv run fastapi dev` is not used; `make dev-api` runs uvicorn directly. On Windows `make` needs
Git Bash plus GNU make (scoop/choco) or WSL; see `CONTRIBUTING.md` for the plain equivalents.

**Required env var:** `ANTHROPIC_API_KEY` — checked at startup via `config.py:check_env()`.  
**Optional:** `SUBAGENT_TIMEOUT_SECONDS` (default: 60), `PIPELINE_TIMEOUT_SECONDS` (default: 150),
`CORS_ALLOWED_ORIGINS`, `PATENTSVIEW_API_KEY`, `FRONTEND_DIST_DIR`.  
**Env templates:** `apps/api/.env.example` (backend), `apps/web/.env.example` (Vite build-time
`VITE_API_BASE_URL`) and a root `.env.example` that only holds the Compose host port
(`API_HOST_PORT`). The backend does not load `.env` files itself; `docker compose` passes
`apps/api/.env` to the container.

## Architecture

A multi-agent research pipeline that investigates a topic and produces a structured "Hype vs. Reality" Markdown report.

```
apps/api/    Python package (src/market_intelligence/, tests/, evals/, pyproject.toml, uv.lock)
apps/web/    Vite + TypeScript UI
infra/docker/  Dockerfile, Dockerfile.dockerignore, docker-entrypoint.sh
Makefile, docker-compose.yml, .github/workflows/ci.yml
```

Backend pipeline (paths relative to `apps/api/src/market_intelligence/`):

```
CLI / POST /analyze (topic: str)
        ↓
    coordinator.py  ← asyncio.gather()
        ↓
  ┌─────────────────┬──────────────────────┐
  ↓                 ↓
web_search.py     academic.py
(Claude + built-in  (httpx → arXiv XML +
 web_search tool)    USPTO PatentsView JSON)
  ↓                 ↓
  └─────────────────┴──→ synthesis.py (Claude)
                               ↓
                         AnalysisReport
                         (models.py Pydantic)
```

**Key modules** (under `apps/api/src/market_intelligence/`):

| File | Role |
|------|------|
| `agents/coordinator.py` | Runs subagents in parallel via `asyncio.gather()`; captures errors as `coverage_gaps` |
| `agents/web_search.py` | Calls Claude with `web_search_20250305` tool; parses JSON findings |
| `agents/academic.py` | Queries arXiv (`export.arxiv.org/api/query`) and USPTO PatentsView; no auth needed |
| `agents/synthesis.py` | Calls Claude to synthesize all findings; extracts Markdown + annotated `Finding` list |
| `models.py` | Pydantic v2 domain models: `Finding`, `SubagentResult`, `SubagentError`, `AnalysisReport` |
| `settings.py` | Typed env getters (`get_*`, `check_env`, `Settings`, `ConfigurationError`); resolves `FRONTEND_DIST_DIR` |
| `config.py` | Re-exports `settings.py` names; retry/arXiv/web-search tunables; pins model to `claude-sonnet-4-6` |
| `instrumentation.py` | Tracks `parallel` wall-clock vs. `sequential_equivalent` latency sum |
| `api.py` | FastAPI app — `GET /health`, `POST /analyze` |
| `cli.py` | Argparse entrypoint; `--json` and `--log-level` flags |

## Design Decisions

- **Error resilience:** Subagent timeout/failure is caught and stored as `SubagentError`; the pipeline continues. Coverage gaps are reported in the final output, not raised as exceptions.
- **Conflict preservation:** Synthesis surfaces conflicting claims rather than resolving them. The `credibility_label` field (`established | contested | unverified`) is the primary classification mechanism.
- **No database:** Single on-demand queries; no persistence.
- **Async everywhere:** All Claude SDK and HTTP calls use `AsyncAnthropic` + `httpx.AsyncClient`.
- **Frontend dist resolution:** `FRONTEND_DIST_DIR` wins when set (the image sets `/app/web/dist`). Otherwise only an editable install falls back to `apps/web/dist`; any other install has no fallback and the app starts without the static mount.
- **Single worker, single replica:** the arXiv rate limiter lives in process memory, so run exactly one container and one uvicorn worker (`--workers 1` in `infra/docker/docker-entrypoint.sh`; never scale the Compose service).
- **CI:** `.github/workflows/ci.yml` uses path filters, so branch protection should require only the `CI gate` job, which always runs.
- **Strict mypy:** Enabled from day one — all new code must pass `mypy --strict`.

## Testing Conventions

- Backend tests live in `apps/api/tests/`: one test file per source module; fixtures live in `apps/api/tests/conftest.py`. Web tests are co-located in `apps/web/src/*.test.ts` (Vitest).
- Tests use `pytest-mock` for patching Claude SDK calls and `pytest-asyncio` (mode: `auto`) for async tests.
- Do not mock the Pydantic models or `config.py`; patch at the SDK/HTTP boundary.
- Live prompt evals in `apps/api/evals/` are the exception to mocking: they call the real Anthropic API, are billed, and run only via `make eval` (never in `make test` or CI). See "When to run" in `apps/api/evals/README.md`. Tests of their graders are `apps/api/tests/test_eval_*.py`, run by `make test` without a key or network.

## Code Conventions

The `.claude/rules/` directory contains Python-specific conventions enforced in this project. Key points:
- Line length: 100 chars (ruff)
- Target: Python 3.12 (`|` union syntax, modern type hints)
- `src/` layout under `apps/api/` (`apps/api/src/market_intelligence/`) — imports use `market_intelligence.*` package paths
