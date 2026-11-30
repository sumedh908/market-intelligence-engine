# Contributing

Thanks for your interest! This is a personal experiment, free to use and open to contributions.

## Repository layout

The Python backend is in `apps/api`, the Vite web UI in `apps/web` and the container build in
`infra/docker`. Run every command from the repository root.

## Setup

```bash
make install
```

The `Makefile` is the command entrypoint (`make help` lists the targets). On Windows, `make`
needs Git Bash plus GNU make (for example `scoop install make` or `choco install make`) or
WSL. Without make, run the equivalent plain commands from the repository root:

| Make target | Equivalent commands |
| --- | --- |
| `make install` | `uv --directory apps/api sync` and `npm --prefix apps/web ci` |
| `make lint` | `uv --directory apps/api run ruff check src tests` and `uv --directory apps/api run ruff format --check src tests` |
| `make typecheck` | `uv --directory apps/api run mypy src tests` and `npm --prefix apps/web run typecheck` |
| `make test` | `uv --directory apps/api run pytest tests/ --cov=src` and `npm --prefix apps/web test` |
| `make build` | `npm --prefix apps/web run build` |
| `make dev-api` | `uv --directory apps/api run uvicorn market_intelligence.api:app --reload --port 8000` |
| `make dev-web` | `npm --prefix apps/web run dev` |
| `make docker-build` | `docker build -f infra/docker/Dockerfile -t market-intelligence-engine .` |

## Before opening a pull request

```bash
make lint
make typecheck
make test
```

- Keep code `mypy --strict` clean, 100-character lines, Python 3.12+.
- Add or update tests alongside changes; tests mock the Anthropic SDK and HTTP, so no API key is needed.
- Update `README.md` (and the per-app READMEs and `docs/wiki/`) in the same change when you add, rename or move files, configuration or features.
- Keep `apps/api/LICENSE` identical to the root `LICENSE`; CI checks it.
- CI path filters skip jobs for untouched apps, so branch protection should require only the `CI gate` check.
- Use conventional commit messages (`feat:`, `fix:`, `docs:`, ...).

## Reporting bugs and ideas

Open a GitHub issue with steps to reproduce. For security problems, see [SECURITY.md](SECURITY.md).

By contributing you agree your work is licensed under the [MIT License](LICENSE).
