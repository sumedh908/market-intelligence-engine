# Contributing

Thanks for your interest! This is a personal experiment, free to use and open to contributions.

## Repository layout

The Python backend is in `apps/api`, the Vite web UI in `apps/web` and the container build in
`infra/docker`. Run every command from the repository root.

## Setup

```bash
make install
```

This installs the dependencies of both apps and the git hooks. The `Makefile` is the command entrypoint (`make help` lists the targets). On Windows, `make`
needs Git Bash plus GNU make (for example `scoop install make` or `choco install make`) or
WSL. Without make, run the equivalent plain commands from the repository root:

| Make target | Equivalent commands |
| --- | --- |
| `make install` | `uv --directory apps/api sync`, `npm --prefix apps/web ci` and `npm ci` |
| `make hooks` | `npm ci` |
| `make lint` | `npm run lint` |
| `make lint-api` | `npm run lint:api` |
| `make lint-web` | `npm run lint:web` |
| `make format` | `npm run format` |
| `make typecheck` | `uv --directory apps/api run mypy src tests evals` and `npm --prefix apps/web run typecheck` |
| `make test` | `uv --directory apps/api run pytest tests/ --cov=src` and `npm --prefix apps/web test` |
| `make eval` | `uv --directory apps/api run pytest evals/ -m eval` (for `K=<expression>`, add `-k "<expression>"`) |
| `make build` | `npm --prefix apps/web run build` |
| `make dev-api` | `uv --directory apps/api run uvicorn market_intelligence.api:app --reload --port 8000` |
| `make dev-web` | `npm --prefix apps/web run dev` |
| `make docker-build` | `docker build -f infra/docker/Dockerfile -t market-intelligence-engine .` |

## Git hooks

Lefthook formats and lints staged files on commit, and runs `uv sync --locked` after a pull or
rebase. See [Git hooks](README.md#git-hooks) for details and how to skip them.

## Before opening a pull request

```bash
make lint
make typecheck
make test
```

- Keep code `mypy --strict` clean, 100-character lines, Python 3.12+.
- Web code must pass ESLint and Prettier; `make format` applies the fixes.
- Add or update tests alongside changes. The tests run by `make test` mock the Anthropic SDK and HTTP, so no API key is needed. The [prompt evals](#prompt-evals) are the exception.
- Before merging, check whether your change needs the [prompt evals](#prompt-evals).
- Update `README.md` (and the per-app READMEs and `docs/wiki/`) in the same change when you add, rename or move files, configuration or features.
- Keep `apps/api/LICENSE` identical to the root `LICENSE`; CI checks it.
- CI path filters skip jobs for untouched apps, so branch protection should require only the `CI gate` check.
- Use conventional commit messages (`feat:`, `fix:`, `docs:`, ...).

## Prompt evals

The evals in `apps/api/evals/` are separate from `make test` and CI. They call the real Anthropic
API without mocks, so **they cost money**. Run them by hand; the evals guide lists
[when to run them](apps/api/evals/README.md#when-to-run).

```bash
export ANTHROPIC_API_KEY=your-anthropic-api-key   # PowerShell: $env:ANTHROPIC_API_KEY = "..."
make eval                      # all evals
make eval K="synthesis"        # pytest -k selection
```

See the [evals guide](apps/api/evals/README.md) for the cost per case, what the evals check and
do not cover, and how to read failures.

## Working with AI assistants

Instructions for coding agents are in `AGENTS.md` files, an [open Markdown format](https://agents.md/)
that many tools read. They are committed next to the code they describe:

| File | Covers |
| --- | --- |
| [`AGENTS.md`](AGENTS.md) | Repository-wide: commands, finishing a change, security, the contract between the apps |
| [`apps/api/AGENTS.md`](apps/api/AGENTS.md) | Backend design rules, how to add sources, fields and routes, tests |
| [`apps/web/AGENTS.md`](apps/web/AGENTS.md) | Web UI rules, how to add fields, calls and controls, tests |
| [`apps/api/evals/AGENTS.md`](apps/api/evals/AGENTS.md), [`datasets/AGENTS.md`](apps/api/evals/datasets/AGENTS.md) | Prompt evals and their case files |

[Claude Code](https://code.claude.com/docs/en/memory) reads the `CLAUDE.md` beside each of these
files, which imports it.

- Edit `AGENTS.md`. Put something in a `CLAUDE.md` only if it applies to Claude Code alone.
- A new directory with its own instructions needs both files, and a row in the root `AGENTS.md`.
- Add a line when an assistant makes the same mistake twice or a review catches something it
  should have known. Remove lines that are no longer true.
- Write down what the code does not show: commands, deliberate choices, files that must change
  together. Leave out directory listings and descriptions of what each module does.
- Keep each file short and give each fact one home; link to it instead of repeating it. Codex
  stops adding instruction files after 32 KiB combined by default.
- Use plain Markdown links in `AGENTS.md`; `@file` imports are a Claude Code feature.
- Aider does not pick the file up by itself: add `read: AGENTS.md` to `.aider.conf.yml`.
- Put personal Claude Code preferences in `CLAUDE.local.md`, which is git-ignored.
- `.claude/settings.json` (shared permissions) is committed; the rest of `.claude/` stays local.
  Its permission rules apply to Claude Code only.

## Reporting bugs and ideas

Open a GitHub issue with steps to reproduce. For security problems, see [SECURITY.md](SECURITY.md).

By contributing you agree your work is licensed under the [MIT License](LICENSE).
