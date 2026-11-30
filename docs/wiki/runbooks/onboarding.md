# Onboarding

## Welcome

Market Intelligence Engine investigates a technology topic with Claude web search, arXiv papers and PatentsView patents, then produces a "Hype vs. Reality" report where every finding is labelled `established`, `contested` or `unverified`. Start with the [Overview](../project/overview.md) and [Architecture](../project/architecture.md).

## First Day

1. Clone the repository and install `uv` and Node 22.13+.
2. `uv sync` to install dependencies.
3. Export `ANTHROPIC_API_KEY` (see [Setup](../project/setup.md)).
4. Run `uv run pytest tests/ --cov=src` (tests need no key or network).
5. Try `uv run market-intelligence "solid-state batteries" --log-level INFO`.
6. Start the API (`uv run fastapi dev src/market_intelligence/api.py`) and the UI (`cd frontend && npm ci && npm run dev`).
7. Read `CLAUDE.md`, the [design decisions](../project/architecture.md#design-decisions) and the two [domains](../domains/README.md).
8. Skim `.claude/rules/` for the enforced coding conventions (100-char lines, Python 3.12 syntax, strict typing).

## Key Contacts

[TBD — fill in after reviewing team structure; no contacts are recorded in the repository (`pyproject.toml` lists author Sumedh Puntambekar).]

## Useful Commands

```bash
uv sync                                      # install deps
uv run market-intelligence "topic" --json    # CLI, JSON output
uv run fastapi dev src/market_intelligence/api.py   # API server
uv run pytest tests/ -v --cov=src            # tests with coverage (min 90%)
uv run pytest tests/test_coordinator.py      # one test file
uv run ruff check src/ tests/                # lint
uv run ruff format src/ tests/               # format
uv run mypy src/ tests/                      # strict type check
docker build -t market-intelligence-engine . # image
```

Frontend (in `frontend/`): `npm ci`, `npm run dev`, `npm test`, `npm run typecheck`, `npm run build`.

## Where to Find Things

| Path | Purpose |
| ---- | ------- |
| `src/market_intelligence/agents/` | Coordinator, web search, academic, synthesis, retry |
| `src/market_intelligence/models.py` | Domain models |
| `src/market_intelligence/config.py` | Env vars, constants, pinned model |
| `src/market_intelligence/api.py`, `cli.py` | Entry points |
| `tests/` | One test file per module; fixtures in `tests/conftest.py` |
| `frontend/` | Vite + TypeScript UI |
| `Dockerfile`, `docker-entrypoint.sh` | Container image |
| `.github/workflows/ci.yml` | CI |
| `docs/wiki/` | This wiki; see the [code-to-page map](../README.md#code-to-page-map) |

Testing conventions: patch at the Anthropic SDK or HTTP boundary with `pytest-mock`; never mock Pydantic models or `config.py`.
