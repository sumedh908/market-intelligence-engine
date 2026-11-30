# Onboarding

## Welcome

Market Intelligence Engine investigates a technology topic with Claude web search, arXiv papers and PatentsView patents, then produces a "Hype vs. Reality" report where every finding is labelled `established`, `contested` or `unverified`. Start with the [Overview](../project/overview.md) and [Architecture](../project/architecture.md).

## First Day

1. Clone the repository and install `uv` and Node 22.13+ (and GNU make; on Windows use Git Bash plus GNU make via scoop or choco, or WSL; see `CONTRIBUTING.md`).
2. `make install` from the repository root to install the API (`uv sync` in `apps/api`) and web (`npm ci` in `apps/web`) dependencies.
3. Export `ANTHROPIC_API_KEY` (see [Setup](../project/setup.md)).
4. Run `make test` (these tests need no key or network). The prompt evals (`make eval`) are separate: they call the real API and cost money, so run them only [when needed](../../../apps/api/evals/README.md#when-to-run) (see [Prompt Evals](../project/setup.md#prompt-evals)).
5. Try `uv --directory apps/api run market-intelligence "solid-state batteries" --log-level INFO`.
6. Start the API (`make dev-api`) and the UI (`make dev-web`) in two terminals.
7. Read the [design decisions](../project/architecture.md#design-decisions) and the two [domains](../domains/README.md).
8. Skim the project conventions in the root [`AGENTS.md`](../../../AGENTS.md), [`apps/api/AGENTS.md`](../../../apps/api/AGENTS.md) and [`apps/web/AGENTS.md`](../../../apps/web/AGENTS.md) (see [Working with AI assistants](../../../CONTRIBUTING.md#working-with-ai-assistants)).

## Key Contacts

Maintainer: Sumedh Puntambekar. Use GitHub issues for questions and bug reports.

## Useful Commands

```bash
make install       # uv sync (apps/api) and npm ci (apps/web)
make lint          # ruff (API) and ESLint/Prettier (web)
make typecheck     # mypy --strict and tsc
make test          # pytest (min 90% coverage) and vitest
make eval          # live prompt evals (billed API calls); K=<expression> narrows them
make build         # build the web app
make dev-api       # API on port 8000 with auto-reload
make dev-web       # Vite dev server on port 5173
make docker-build  # image from infra/docker/Dockerfile

uv --directory apps/api run market-intelligence "topic" --json        # CLI, JSON output
uv --directory apps/api run pytest tests/test_coordinator.py          # one test file
uv --directory apps/api run ruff format src tests evals               # apply formatting
npm --prefix apps/web test                                            # web tests
```

Without make, every target maps to the `uv --directory apps/api ...` or `npm --prefix apps/web ...` commands shown in the root `Makefile` and in [CONTRIBUTING.md](../../../CONTRIBUTING.md).

## Where to Find Things

| Path | Purpose |
| ---- | ------- |
| `apps/api/src/market_intelligence/agents/` | Coordinator, web search, academic, synthesis, retry |
| `apps/api/src/market_intelligence/models.py` | Domain models |
| `apps/api/src/market_intelligence/settings.py`, `config.py` | Typed env getters and pinned model; tunables |
| `apps/api/src/market_intelligence/api.py`, `cli.py` | Entry points |
| `apps/api/tests/` | One test file per module; fixtures in `apps/api/tests/conftest.py` |
| `apps/api/evals/` | Live prompt evals, datasets and graders; see its [README](../../../apps/api/evals/README.md) |
| `apps/web/` | Vite + TypeScript UI |
| `infra/docker/`, `docker-compose.yml` | Container image and local Compose file |
| `Makefile` | Root command entrypoint |
| `.github/workflows/ci.yml` | CI; require the `CI gate` job in branch protection |
| `docs/wiki/` | This wiki; see the [code-to-page map](../README.md#code-to-page-map) |

Testing conventions: in `apps/api/tests/`, patch at the Anthropic SDK or HTTP boundary with `pytest-mock`; never mock Pydantic models or `config.py`. The eval cases in `apps/api/evals/` are the exception: they call the real Anthropic API.
