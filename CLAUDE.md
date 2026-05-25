# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

**Package manager:** `uv` (not pip directly)

```bash
uv sync                          # Install all deps including dev
uv run market-intelligence "topic"          # Run CLI
uv run market-intelligence "topic" --json   # CLI with JSON output
uv run fastapi dev src/market_intelligence/api.py  # Run API server

uv run pytest tests/                         # All tests
uv run pytest tests/test_coordinator.py      # Single test file
uv run pytest tests/ -v --cov=src            # With coverage

uv run ruff check src/          # Lint
uv run ruff format src/         # Format
uv run mypy src/                # Type check (strict mode)
```

**Required env var:** `ANTHROPIC_API_KEY` — checked at startup via `config.py:check_env()`.  
**Optional:** `SUBAGENT_TIMEOUT_SECONDS` (default: 60).

## Architecture

A multi-agent research pipeline that investigates a topic and produces a structured "Hype vs. Reality" Markdown report.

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

**Key modules:**

| File | Role |
|------|------|
| `agents/coordinator.py` | Runs subagents in parallel via `asyncio.gather()`; captures errors as `coverage_gaps` |
| `agents/web_search.py` | Calls Claude with `web_search_20250305` tool; parses JSON findings |
| `agents/academic.py` | Queries arXiv (`export.arxiv.org/api/query`) and USPTO PatentsView; no auth needed |
| `agents/synthesis.py` | Calls Claude to synthesize all findings; extracts Markdown + annotated `Finding` list |
| `models.py` | Pydantic v2 domain models: `Finding`, `SubagentResult`, `SubagentError`, `AnalysisReport` |
| `config.py` | Reads env vars; pins model to `claude-sonnet-4-6` |
| `instrumentation.py` | Tracks `parallel` wall-clock vs. `sequential_equivalent` latency sum |
| `api.py` | FastAPI app — `GET /health`, `POST /analyze` |
| `cli.py` | Argparse entrypoint; `--json` and `--log-level` flags |

## Design Decisions

- **Error resilience:** Subagent timeout/failure is caught and stored as `SubagentError`; the pipeline continues. Coverage gaps are reported in the final output, not raised as exceptions.
- **Conflict preservation:** Synthesis surfaces conflicting claims rather than resolving them. The `credibility_label` field (`established | contested | unverified`) is the primary classification mechanism.
- **No database:** Single on-demand queries; no persistence.
- **Async everywhere:** All Claude SDK and HTTP calls use `AsyncAnthropic` + `httpx.AsyncClient`.
- **Strict mypy:** Enabled from day one — all new code must pass `mypy --strict`.

## Testing Conventions

- One test file per source module; fixtures live in `tests/conftest.py`.
- Tests use `pytest-mock` for patching Claude SDK calls and `pytest-asyncio` (mode: `auto`) for async tests.
- Do not mock the Pydantic models or `config.py`; patch at the SDK/HTTP boundary.

## Code Conventions

The `.claude/rules/` directory contains Python-specific conventions enforced in this project. Key points:
- Line length: 100 chars (ruff)
- Target: Python 3.12 (`|` union syntax, modern type hints)
- `src/` layout — imports use `market_intelligence.*` package paths
