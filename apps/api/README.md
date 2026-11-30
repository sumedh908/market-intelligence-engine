# Market Intelligence Engine API

Backend of the Market Intelligence Engine: a multi-agent research pipeline that investigates a
technology topic and produces a structured "Hype vs. Reality" Markdown report. It searches the
web with Claude, queries arXiv papers and USPTO PatentsView patents in parallel, and asks Claude
to synthesise the findings. Every finding carries a credibility label (`established`,
`contested` or `unverified`), and conflicting claims are surfaced rather than resolved.

It ships as a CLI (`market-intelligence`) and a FastAPI service (`GET /health`,
`POST /analyze`). See the repository root README for the full project overview, Docker usage,
the web UI and the complete configuration table.

## Requirements

- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/)
- An [Anthropic API key](https://console.anthropic.com/) in `ANTHROPIC_API_KEY`

## Usage

Run these commands from this directory (`apps/api`); from the repository root, prefix them with
`uv --directory apps/api` or use the root `Makefile` (`make install`, `make dev-api`, `make test`).

```bash
uv sync --locked                                   # install runtime and dev dependencies
export ANTHROPIC_API_KEY=your-anthropic-api-key

uv run market-intelligence "solid-state batteries"           # Markdown report on stdout
uv run market-intelligence "solid-state batteries" --json    # full JSON report
uv run uvicorn market_intelligence.api:app --reload --port 8000   # http://localhost:8000
```

On PowerShell use `$env:ANTHROPIC_API_KEY = "your-anthropic-api-key"`.

Topics are 1 to 200 characters (not blank). `POST /analyze` blocks until the report is ready
(up to `PIPELINE_TIMEOUT_SECONDS`, 150 seconds by default). Interactive API docs are served at
`/docs`.

## Configuration

All configuration is through environment variables; the app does not load `.env` files itself.
`.env.example` in this directory lists them with placeholder values; `docker compose` reads a
copy named `.env` and passes it to the container.

| Variable | Required | Default | Meaning |
| --- | --- | --- | --- |
| `ANTHROPIC_API_KEY` | Yes | none | Anthropic API key used for web search and synthesis. |
| `SUBAGENT_TIMEOUT_SECONDS` | No | `60` | Per-subagent timeout (positive integer). |
| `PIPELINE_TIMEOUT_SECONDS` | No | `150` | Deadline for the whole pipeline (positive integer). |
| `CORS_ALLOWED_ORIGINS` | No | `http://localhost:5173` | Comma-separated browser origins; `*` is rejected. |
| `PATENTSVIEW_API_KEY` | No | unset | When unset, patent search is skipped and reported as a coverage gap. |
| `FRONTEND_DIST_DIR` | No | none | Built web UI directory served by the API, if it contains `index.html`. When unset, only an editable install falls back to `apps/web/dist`; otherwise the app starts without the static UI. The Docker image sets `/app/web/dist`. |

## Testing and linting

```bash
uv run pytest tests/ --cov=src          # fails below 90% coverage; fixtures in tests/conftest.py
uv run ruff check src/ tests/ evals/
uv run ruff format --check src/ tests/ evals/
uv run mypy src/ tests/ evals/          # strict
```

The tests in `tests/` mock the Anthropic SDK and HTTP calls, so no API key or network access is
needed. The prompt evals below are the exception.

### Prompt evals

The evals in `evals/` call the real Anthropic API to check the web search and synthesis prompts.
**They cost money**, need `ANTHROPIC_API_KEY` and network access, and are not part of the test
command above or CI (the tests of their graders are). See
[when to run them](evals/README.md#when-to-run):

```bash
uv run pytest evals/ -m eval                    # all evals (root: make eval)
uv run pytest evals/ -m eval -k "synthesis"     # a selection (root: make eval K="synthesis")
```

See [`evals/README.md`](evals/README.md) for the cost, coverage limits and how to read failures.

### Formatting and hooks

From the repository root, `npm run format:api` applies the Ruff fixes and formatting. The
repository's git hooks do the same for staged files on commit and run `uv sync --locked` after a
pull or rebase; see the root README.

## Packaging

`uv build` produces a wheel and sdist. `README.md` and `LICENSE` in this directory are part of
the package metadata; `LICENSE` is a copy of the repository root `LICENSE` and must be kept in
sync with it.

## License

[MIT](LICENSE)
