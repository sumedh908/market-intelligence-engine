# Market Intelligence Engine

[![CI](https://github.com/sumedh908/market-intelligence-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/sumedh908/market-intelligence-engine/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A multi-agent research pipeline that turns a technology topic into a "Hype vs. Reality" report.

Given a topic, it searches the web with Claude, queries academic papers (arXiv) and patents (USPTO
PatentsView) in parallel, and then asks Claude to synthesise the findings into a Markdown report.

## Features

- **Parallel research:** web search and academic/patent search run concurrently.
- **Credibility labels:** every finding is marked `established`, `contested` or `unverified`.
- **Conflicts preserved:** conflicting claims are surfaced rather than resolved.
- **Graceful degradation:** a failed or slow source is reported as a coverage gap instead of
  failing the whole request.
- **Three interfaces:** a CLI, a FastAPI service (`GET /health`, `POST /analyze`) and a
  single-page web UI that the API can serve.

## Table of contents

- [Security](#security)
- [How it works](#how-it-works)
- [Repository layout](#repository-layout)
- [Installation](#installation)
- [Usage](#usage)
- [Docker](#docker)
- [Configuration](#configuration)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)
- [Getting help](#getting-help)
- [Maintainer](#maintainer)
- [Contributing](#contributing)
- [License](#license)

## Security

`POST /analyze` has **no authentication or rate limiting**, and each call spends Anthropic API
credit. Put the service behind your own access control before exposing it publicly. Report
vulnerabilities as described in [SECURITY.md](SECURITY.md).

## How it works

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

| File (under `apps/api/src/market_intelligence/`) | Role |
| --- | --- |
| `agents/coordinator.py` | Runs the subagents in parallel and records failures as `coverage_gaps`. |
| `agents/web_search.py` | Calls Claude with the web search tool and parses JSON findings. |
| `agents/academic.py` | Queries arXiv and PatentsView. |
| `agents/synthesis.py` | Calls Claude to synthesise the Markdown report and annotated findings. |
| `models.py` | Pydantic v2 domain models (`Finding`, `SubagentResult`, `AnalysisReport`, ...). |
| `settings.py` | Typed, validated environment getters; pins the model to `claude-sonnet-4-6`; resolves the web UI directory. |
| `config.py` | Re-exports the `settings.py` names; holds retry, arXiv and web search tunables. |
| `instrumentation.py` | Tracks parallel wall-clock versus sequential-equivalent latency. |
| `api.py` | FastAPI app: `GET /health`, `POST /analyze`, optional static web UI. |
| `cli.py` | Argparse entry point (`--json`, `--log-level`). |

There is no database (each query is on demand) and all network calls are async.

## Repository layout

```
apps/api/            Python backend: src/market_intelligence/, tests/, evals/, pyproject.toml, uv.lock
apps/web/            Vite + TypeScript single-page UI
infra/docker/        Dockerfile, Dockerfile.dockerignore, docker-entrypoint.sh
docs/wiki/           Longer project documentation
scripts/             Helper scripts used by the git hooks
docker-compose.yml   Local run of the image (single api service)
lefthook.yml         Git hook definitions
package.json         Repository tooling: git hooks, lint and format scripts
Makefile             Command entrypoint (run `make help`)
```

More detail is in the [project wiki](docs/wiki/README.md).

## Installation

### Requirements

- [Git](https://git-scm.com/)
- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/)
- Node 22.13 or newer (web UI, git hooks and repository scripts)
- An [Anthropic API key](https://console.anthropic.com/) to run an analysis or the prompt evals
- Optional: Docker, and GNU make

### Setup

```bash
git clone https://github.com/sumedh908/market-intelligence-engine.git
cd market-intelligence-engine
npm install          # installs Lefthook and the git hooks
npm run setup        # uv sync (apps/api) and npm ci (apps/web)
```

With GNU make, `make install` does all of the above after the clone. On Windows, `make` needs Git
Bash plus GNU make (via scoop or choco) or WSL; every command also has a plain equivalent, listed
in [CONTRIBUTING.md](CONTRIBUTING.md).

Then set your API key:

```bash
export ANTHROPIC_API_KEY=your-anthropic-api-key
```

On PowerShell use `$env:ANTHROPIC_API_KEY = "your-anthropic-api-key"`.

## Usage

Run every command from the repository root.

### CLI

```bash
uv --directory apps/api run market-intelligence --help
uv --directory apps/api run market-intelligence "solid-state batteries"           # Markdown report on stdout
uv --directory apps/api run market-intelligence "solid-state batteries" --json    # full JSON report
uv --directory apps/api run market-intelligence "solid-state batteries" --log-level INFO
```

Topics are 1 to 200 characters (not blank). The CLI exits with code 2 for an invalid topic and
code 1 when `ANTHROPIC_API_KEY` is missing or the pipeline fails.

### API server

```bash
uv --directory apps/api run uvicorn market_intelligence.api:app --reload --port 8000   # or: make dev-api
```

```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{"topic": "solid-state batteries"}'
```

`POST /analyze` blocks until the report is ready (up to `PIPELINE_TIMEOUT_SECONDS`, 150 seconds
by default). Interactive API docs are served at `/docs`.

A successful response looks like this (values are illustrative):

```json
{
  "topic": "solid-state batteries",
  "findings": [
    {
      "claim": "An example claim",
      "evidence_excerpt": "The passage that supports the claim",
      "source_url": "https://example.com/article",
      "document_name": null,
      "publication_date": "unknown",
      "credibility_label": "contested"
    }
  ],
  "coverage_gaps": ["A description of a source that could not be searched"],
  "latency_ms": { "parallel": 41000, "sequential_equivalent": 66000 },
  "markdown_report": "# Hype vs. Reality ..."
}
```

| Status | Meaning |
| --- | --- |
| `200` | Report produced. Check `coverage_gaps` for sources that failed. |
| `422` | Invalid request, for example a blank or over-long topic. |
| `500` | The analysis could not be completed. |
| `503` | The service is not configured correctly (for example a missing API key). |

### Web UI

With the API running on port 8000:

```bash
npm --prefix apps/web run dev        # or: make dev-web   (http://localhost:5173)
```

The Vite dev server proxies `/analyze` and `/health` to `http://localhost:8000`. See
[the web app README](apps/web/README.md) for details.

To let the API serve the UI itself, run `npm --prefix apps/web run build` and start the API. An
editable source checkout serves `apps/web/dist` automatically; any other setup must set
`FRONTEND_DIST_DIR` (see [Configuration](#configuration)).

## Docker

The image builds the web UI, installs the locked Python dependencies and serves both from a
single process as a non-root user. The build context is the repository root and the Dockerfile
lives in `infra/docker/`.

```bash
docker build -f infra/docker/Dockerfile -t market-intelligence-engine .   # or: make docker-build
docker run --rm -p 8000:8000 -e ANTHROPIC_API_KEY=your-anthropic-api-key market-intelligence-engine
```

Or use Docker Compose, which reads optional settings from `apps/api/.env` (copy
`apps/api/.env.example`) and the host port from `API_HOST_PORT` (default 8000, see the root
`.env.example`):

```bash
docker compose up --build
```

Then open <http://localhost:8000> or call `http://localhost:8000/health`. Pass further settings
to `docker run` with `-e NAME=value` or `--env-file`. If `ANTHROPIC_API_KEY` is missing the
container exits immediately with a message naming the variable. The image has a `HEALTHCHECK` on
`/health`.

**Run exactly one container instance and one uvicorn worker.** The arXiv rate limiter
(one request every three seconds, per arXiv's terms of use) lives in process memory, so each
extra worker or replica multiplies the request rate. The image starts uvicorn with
`--workers 1`; do not raise it, and do not scale the Compose `api` service.

**Proxy timeouts.** A request can take up to 150 seconds. Set any reverse-proxy or load-balancer
timeout above that (for example 180 seconds or more), or clients will see gateway timeouts.

## Configuration

All configuration is through environment variables. Each app has its own template with safe
placeholder values: `apps/api/.env.example` (backend) and `apps/web/.env.example` (the Vite
build-time variable). The root `.env.example` only holds the Compose host port `API_HOST_PORT`.
The backend does not load `.env` files itself; export the variables in your shell, pass them to
Docker, or let `docker compose` read `apps/api/.env`.

| Variable | Required | Default | Meaning |
| --- | --- | --- | --- |
| `ANTHROPIC_API_KEY` | Yes | none | Anthropic API key used for web search and synthesis. |
| `SUBAGENT_TIMEOUT_SECONDS` | No | `60` | Per-subagent timeout. Must be a positive integer; invalid values fall back to the default with a warning. |
| `PIPELINE_TIMEOUT_SECONDS` | No | `150` | Deadline for the whole pipeline. Same validation as above. |
| `CORS_ALLOWED_ORIGINS` | No | `http://localhost:5173` | Comma-separated browser origins allowed to call the API. The wildcard `*` is rejected at startup. |
| `PATENTSVIEW_API_KEY` | No | unset | PatentsView API key. When unset, patent search is skipped and reported as a coverage gap. |
| `FRONTEND_DIST_DIR` | No | none | Directory of the built web UI served by the API; static files are served only if it contains `index.html`. When unset, an editable install falls back to `apps/web/dist`; any other install has no fallback and starts without the UI. The Docker image sets it to `/app/web/dist`. |
| `VITE_API_BASE_URL` | No | empty (same origin) | Web UI only, read by Vite at build time. Set it to call an API on another origin, which must then be in `CORS_ALLOWED_ORIGINS`. |

## Development

### Lint and format

ESLint and Prettier cover the web app; Ruff covers the API.

| Task | Command | Make target |
| --- | --- | --- |
| Check both apps | `npm run lint` | `make lint` |
| Check one app | `npm run lint:api` or `npm run lint:web` | `make lint-api` or `make lint-web` |
| Fix and format both apps | `npm run format` | `make format` |
| Fix and format one app | `npm run format:api` or `npm run format:web` | none |

### Git hooks

[Lefthook](https://lefthook.dev/) runs the hooks defined in [`lefthook.yml`](lefthook.yml).
`npm install` at the repository root installs them.

| Hook | When it runs | What it does |
| --- | --- | --- |
| `pre-commit` | `git commit` | Lints and formats the staged files of each app and re-stages the fixes. An error that cannot be fixed automatically blocks the commit. |
| `post-merge` | `git merge`, or a `git pull` that merges or fast-forwards | Runs `uv sync --locked` for the API. |
| `post-rewrite` | `git pull --rebase` or `git rebase` that rewrites commits | Runs `uv sync --locked` for the API. Does nothing after `git commit --amend`. |

- The post-pull hooks sync Python dependencies only. When `apps/web/package-lock.json` changes,
  run `npm --prefix apps/web ci`; when the root `package-lock.json` changes, run `npm install`.
- Git does not run `post-merge` when a merge stops on conflicts. After resolving them, run
  `npm run sync:api`.
- To skip all hooks for one command, set `LEFTHOOK=0` (for example `LEFTHOOK=0 git commit`, or
  `$env:LEFTHOOK = "0"` on PowerShell).

### Tests and type checks

```bash
uv --directory apps/api run pytest tests/ --cov=src    # fails below 90% coverage
uv --directory apps/api run mypy src tests evals       # strict
npm --prefix apps/web test
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```

`make test`, `make typecheck` and `make build` wrap these. These tests mock the Anthropic SDK and
HTTP calls, so no API key or network access is needed. The prompt evals below are the exception.

### Prompt evals

The evals in `apps/api/evals/` check that the web search and synthesis prompts still get the
output they ask for. They call the real Anthropic API, so **they cost money**, need
`ANTHROPIC_API_KEY` and network access, and can vary between runs. `make test` and CI do not run
them; run them by hand ([when to run](apps/api/evals/README.md#when-to-run)).

```bash
make eval                      # uv --directory apps/api run pytest evals/ -m eval
make eval K="web_search"       # pytest -k selection
```

The [evals guide](apps/api/evals/README.md) describes the cost, what is and is not covered, and
how to read failures.

### Continuous integration

The workflow in [`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs lint, formatting,
type checks, tests, the web build and a Docker image smoke test on pull requests and pushes to
`main`, skipping jobs for apps a change does not touch. Branch protection should require only the
`CI gate` job, which always runs and fails if any non-skipped job fails.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| Hooks do not run | Run `npm install` at the repository root, and check that `LEFTHOOK` is not set to `0`. |
| `pre-commit` cannot find `eslint` or `prettier` | Run `npm --prefix apps/web ci`. |
| `uv sync --locked` fails after a pull | If the lockfile is out of date, run `uv --directory apps/api lock` and commit the result. If files are in use (common on Windows), stop the running API and run `npm run sync:api`. |
| Prettier reports every line of a file on Windows | An older checkout still has CRLF line endings. Run `npm run format:web` to rewrite them. |
| `make: command not found` | Use the `npm run` scripts or the plain commands in [CONTRIBUTING.md](CONTRIBUTING.md). |

## Known limitations

- A report takes up to 150 seconds and the request blocks until it is done; there is no
  streaming or job queue.
- Patent search needs a `PATENTSVIEW_API_KEY`; without one, patents are skipped and noted as a
  coverage gap.
- arXiv allows one request every three seconds, enforced per process, so run a single instance
  (see [Docker](#docker)).
- Results come from a language model with live web search; findings can be incomplete or wrong
  and should be checked against their sources.
- Nothing is persisted, and the model is pinned in `settings.py` rather than configurable.

## Getting help

Open a [GitHub issue](https://github.com/sumedh908/market-intelligence-engine/issues) with the
steps to reproduce the problem.

## Maintainer

[Sumedh Puntambekar](https://github.com/sumedh908)

## Contributing

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE)
