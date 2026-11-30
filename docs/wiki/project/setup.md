# Setup Guide

## Prerequisites

- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) (use `uv`, not pip directly)
- Node 22.13 or newer (web app only)
- An Anthropic API key in `ANTHROPIC_API_KEY`
- Docker (only to build or run the container image)
- GNU make (optional): the root `Makefile` wraps the commands below. On Windows use Git Bash with GNU make (`scoop install make` or `choco install make`) or WSL; the plain `uv` and `npm` commands work without it.

The repository is a monorepo: the Python backend lives in `apps/api`, the Vite web UI in `apps/web` and the container build in `infra/docker`. Run every command below from the repository root.

## Quick Start

1. Install dependencies, including dev tools (`make install` does both of these):

   ```bash
   uv --directory apps/api sync
   npm --prefix apps/web ci
   ```

2. Set the required key (PowerShell: `$env:ANTHROPIC_API_KEY = "..."`):

   ```bash
   export ANTHROPIC_API_KEY=your-anthropic-api-key
   ```

3. Run the CLI:

   ```bash
   uv --directory apps/api run market-intelligence "solid-state batteries"           # Markdown on stdout
   uv --directory apps/api run market-intelligence "solid-state batteries" --json    # full JSON report
   uv --directory apps/api run market-intelligence "solid-state batteries" --log-level INFO
   ```

4. Or run the API server (http://localhost:8000, docs at `/docs`):

   ```bash
   make dev-api       # uv --directory apps/api run uvicorn market_intelligence.api:app --reload --port 8000
   curl http://localhost:8000/health
   ```

5. Optional, the web UI in development (API must be running on port 8000):

   ```bash
   make dev-web       # npm --prefix apps/web run dev
                      # http://localhost:5173, proxies /analyze and /health to :8000
   ```

6. Run quality checks:

   ```bash
   make lint          # ruff check and ruff format --check on apps/api
   make typecheck     # mypy --strict on apps/api, tsc on apps/web
   make test          # pytest (fails below 90% coverage) and vitest
   make build         # tsc + vite build of apps/web
   ```

   Without make, the equivalent commands are:

   ```bash
   uv --directory apps/api run ruff check src tests
   uv --directory apps/api run ruff format --check src tests
   uv --directory apps/api run mypy src tests
   uv --directory apps/api run pytest tests/ --cov=src
   npm --prefix apps/web run typecheck
   npm --prefix apps/web test
   npm --prefix apps/web run build
   ```

## Environment Variables

Names only. Each app has its own template with placeholder values: `apps/api/.env.example` (backend variables), `apps/web/.env.example` (the Vite build-time variable) and a root `.env.example` that only holds the Docker Compose host port (`API_HOST_PORT`, default 8000). The backend does not load `.env` files itself; export the variables in your shell, pass them to Docker (`-e` or `--env-file`), or copy `apps/api/.env.example` to `apps/api/.env`, which `docker compose` passes to the container. Vite reads the web app's `.env` files at build time.

| Variable | Required | Default | Meaning |
| -------- | -------- | ------- | ------- |
| `ANTHROPIC_API_KEY` | Yes | none | Web search and synthesis. Checked by `config.check_env()` |
| `SUBAGENT_TIMEOUT_SECONDS` | No | `60` | Per-subagent timeout; positive integer, else falls back with a warning |
| `PIPELINE_TIMEOUT_SECONDS` | No | `150` | Whole-pipeline deadline; same validation |
| `CORS_ALLOWED_ORIGINS` | No | `http://localhost:5173` | Comma-separated origins; `*` is rejected at startup |
| `PATENTSVIEW_API_KEY` | No | unset | Without it, patent search is skipped and reported as a coverage gap |
| `FRONTEND_DIST_DIR` | No | none (see note) | Built UI served by the API when it contains `index.html`. The Docker image sets `/app/web/dist` |
| `VITE_API_BASE_URL` | No | empty (same origin) | Frontend build-time API base URL |

`FRONTEND_DIST_DIR` resolution (`get_frontend_dist_dir()` in `settings.py`): the variable wins when set and non-blank. Otherwise only an editable install (a source checkout run through `uv`) falls back to `apps/web/dist`, found by walking up from the package file, so it does not depend on the working directory. Any other install has no fallback and the app starts without the static UI. The image sets the variable explicitly.

## Common Issues

| Symptom | Cause / fix |
| ------- | ----------- |
| CLI exits with code 1, "ANTHROPIC_API_KEY not set" | Export the variable (see step 2). |
| CLI exits with code 2 | Topic is blank or longer than 200 characters. |
| `POST /analyze` returns 503 | `ConfigurationError` (for example missing key); details are in server logs. |
| Report lists "Patent search unavailable" | `PATENTSVIEW_API_KEY` is not set (expected) or the patent call failed. |
| Browser CORS error with a separate API origin | Add the UI origin to `CORS_ALLOWED_ORIGINS`. |
| UI not served by the API | Run `make build` (or `npm --prefix apps/web run build`) so `apps/web/dist/index.html` exists, or set `FRONTEND_DIST_DIR` for a non-editable install. |
| `make: command not found` on Windows | Install GNU make (`scoop install make` / `choco install make`) and run from Git Bash, or use WSL, or run the plain commands listed above. |
