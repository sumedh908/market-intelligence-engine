# AGENTS.md

Instructions for AI coding agents working in this repository.

Multi-agent research pipeline that turns a technology topic into a "Hype vs. Reality" Markdown
report. Python backend in `apps/api` (use `uv`, not pip), Vite + TypeScript UI in `apps/web`
(npm), container build in `infra/docker`.

## Area instructions

Before changing files in one of these directories, read its instructions. Some tools load only
this file when started at the repository root.

| Directory | Instructions |
|-----------|--------------|
| `apps/api` | [apps/api/AGENTS.md](apps/api/AGENTS.md) |
| `apps/web` | [apps/web/AGENTS.md](apps/web/AGENTS.md) |
| `apps/api/evals` | [apps/api/evals/AGENTS.md](apps/api/evals/AGENTS.md) |
| `apps/api/evals/datasets` | [apps/api/evals/datasets/AGENTS.md](apps/api/evals/datasets/AGENTS.md) |

## Commands

Run from the repository root. The `Makefile` wraps these (`make help`), but GNU make is often
missing on Windows, so the forms below are the portable ones.

```bash
# Setup
npm install                 # root tooling and git hooks
npm run setup               # dependencies of both apps

# Checks: offline, no API key needed
npm run lint                # Ruff + ESLint + Prettier, both apps
npm run format              # apply fixes, both apps
uv --directory apps/api run mypy src tests evals
uv --directory apps/api run pytest tests/ --cov=src            # fails below 90% coverage
uv --directory apps/api run pytest tests/test_coordinator.py   # one backend test file
npm --prefix apps/web run typecheck
npm --prefix apps/web test
npm --prefix apps/web test -- src/markdown.test.ts             # one web test file
npm --prefix apps/web run build

# Run locally
uv --directory apps/api run uvicorn market_intelligence.api:app --reload --port 8000
npm --prefix apps/web run dev                                  # port 5173, proxies to 8000
uv --directory apps/api run market-intelligence "topic" --json
docker build -f infra/docker/Dockerfile -t market-intelligence-engine .
```

## Finishing a change

- Run lint, type check and tests for every app you touched, and report the results. For web
  changes, also run the web build (CI does). For changes to `infra/docker` or
  `docker-compose.yml`, also build the image if Docker is available.
- When behaviour, configuration or file layout changes, update the docs in the same change:
  `README.md`, the app READMEs, `.env.example` files, `CONTRIBUTING.md` and `docs/wiki/`
  (`docs/wiki/README.md` maps source files to wiki pages). If you cannot edit a `.env.example`
  file, give the user the lines to add.
- Commit or push only when asked. Use conventional commit messages (`feat:`, `fix:`, `docs:`,
  ...).

## Calls that cost money

Running the CLI, calling `POST /analyze` and `make eval` all call the real Anthropic API. Ask
before running any of them. `apps/api/evals/README.md` ("When to run") lists the changes that
need evals before merge; say so when yours is one.

## Security

- Do not read, print or commit `.env` files; they hold secrets. `.env.example` templates carry
  placeholders only.
- `POST /analyze` has no authentication or rate limit and spends API credit. Do not expose it
  publicly.

## Contract between the apps

The backend and web UI share no generated types. Change both sides together. Backend paths are
under `apps/api/src/market_intelligence/`, web paths under `apps/web/src/`.

| Backend change | Also update |
|----------------|-------------|
| Response fields in `models.py` | `types.ts`, `api-parse.ts`, `report-view.ts`, `test-fixtures.ts` |
| `CredibilityLabel` values | the tool schema and system prompt in `agents/synthesis.py`, the prompt in `agents/web_search.py`, the labels set in `agents/academic.py`, the case files in `apps/api/evals/datasets/`, `types.ts`, the default in `api-parse.ts`, `style.css` |
| `TOPIC_MAX_LENGTH` | `constants.ts` |
| Default pipeline timeout in `settings.py` | `PIPELINE_TIMEOUT_SECONDS_BACKEND_DEFAULT` in `constants.ts` |
| New API route | `PROXIED_PATHS` in `apps/web/vite.config.ts` |
| New error status code | `statusToErrorKind` in `api-client.ts` |

## Repository gotchas

- Run exactly one container and one uvicorn worker: the arXiv rate limiter is held in process
  memory. Keep `--workers 1` and never scale the Compose service.
- `apps/api/LICENSE` must stay identical to the root `LICENSE` (CI checks it).
- CI runs jobs by changed path (`changes` job in `ci.yml`). A new top-level input to a build
  needs adding to that filter. Branch protection requires only `CI gate`.
- CI installs from `apps/api/uv.lock` as committed. After a dependency change, run
  `uv --directory apps/api lock` and commit the lockfile.
- The backend does not load `.env` files; export variables or use `docker compose`.

## Further reading

Architecture and design decisions: `docs/wiki/project/architecture.md`. Configuration table:
`README.md`. Contributor workflow: `CONTRIBUTING.md`.
