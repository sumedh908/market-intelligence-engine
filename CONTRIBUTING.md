# Contributing

Thanks for your interest! This is a personal experiment, free to use and open to contributions.

## Setup

```bash
uv sync
cd frontend && npm ci
```

## Before opening a pull request

```bash
uv run pytest tests/ --cov=src
uv run ruff check src/ tests/
uv run ruff format --check src/ tests/
uv run mypy src/ tests/
cd frontend && npm test && npm run typecheck
```

- Keep code `mypy --strict` clean, 100-character lines, Python 3.12+.
- Add or update tests alongside changes; tests mock the Anthropic SDK and HTTP, so no API key is needed.
- Update `README.md` when you add or change configuration or features.
- Use conventional commit messages (`feat:`, `fix:`, `docs:`, ...).

## Reporting bugs and ideas

Open a GitHub issue with steps to reproduce. For security problems, see [SECURITY.md](SECURITY.md).

By contributing you agree your work is licensed under the [MIT License](LICENSE).
