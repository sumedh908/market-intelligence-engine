# Setup Guide

## Prerequisites

- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) (use `uv`, not pip directly)
- Node 22.13 or newer (frontend only)
- An Anthropic API key in `ANTHROPIC_API_KEY`
- Docker (only to build or run the container image)

## Quick Start

1. Install dependencies, including dev tools:

   ```bash
   uv sync
   ```

2. Set the required key (PowerShell: `$env:ANTHROPIC_API_KEY = "..."`):

   ```bash
   export ANTHROPIC_API_KEY=your-anthropic-api-key
   ```

3. Run the CLI:

   ```bash
   uv run market-intelligence "solid-state batteries"           # Markdown on stdout
   uv run market-intelligence "solid-state batteries" --json    # full JSON report
   uv run market-intelligence "solid-state batteries" --log-level INFO
   ```

4. Or run the API server (http://localhost:8000, docs at `/docs`):

   ```bash
   uv run fastapi dev src/market_intelligence/api.py
   curl http://localhost:8000/health
   ```

5. Optional, the web UI in development (API must be running on port 8000):

   ```bash
   cd frontend
   npm ci
   npm run dev        # http://localhost:5173, proxies /analyze and /health to :8000
   ```

6. Run quality checks:

   ```bash
   uv run pytest tests/ --cov=src    # fails below 90% coverage
   uv run ruff check src/ tests/
   uv run ruff format --check src/ tests/
   uv run mypy src/ tests/
   ```

   Frontend (from `frontend/`): `npm test`, `npm run typecheck`, `npm run build`.

## Environment Variables

Names only. `.env.example` lists them with placeholders. The app does not load `.env` files itself; export them in your shell or pass them to Docker (`-e` or `--env-file`).

| Variable | Required | Default | Meaning |
| -------- | -------- | ------- | ------- |
| `ANTHROPIC_API_KEY` | Yes | none | Web search and synthesis. Checked by `config.check_env()` |
| `SUBAGENT_TIMEOUT_SECONDS` | No | `60` | Per-subagent timeout; positive integer, else falls back with a warning |
| `PIPELINE_TIMEOUT_SECONDS` | No | `150` | Whole-pipeline deadline; same validation |
| `CORS_ALLOWED_ORIGINS` | No | `http://localhost:5173` | Comma-separated origins; `*` is rejected at startup |
| `PATENTSVIEW_API_KEY` | No | unset | Without it, patent search is skipped and reported as a coverage gap |
| `FRONTEND_DIST_DIR` | No | `frontend/dist` | Built UI served by the API when it contains `index.html` |
| `VITE_API_BASE_URL` | No | empty (same origin) | Frontend build-time API base URL |

## Common Issues

| Symptom | Cause / fix |
| ------- | ----------- |
| CLI exits with code 1, "ANTHROPIC_API_KEY not set" | Export the variable (see step 2). |
| CLI exits with code 2 | Topic is blank or longer than 200 characters. |
| `POST /analyze` returns 503 | `ConfigurationError` (for example missing key); details are in server logs. |
| Report lists "Patent search unavailable" | `PATENTSVIEW_API_KEY` is not set (expected) or the patent call failed. |
| Browser CORS error with a separate API origin | Add the UI origin to `CORS_ALLOWED_ORIGINS`. |
| UI not served by the API | Run `npm run build` in `frontend/` so `frontend/dist/index.html` exists. |
