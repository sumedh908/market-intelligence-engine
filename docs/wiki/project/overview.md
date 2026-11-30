# Project Overview

## Project

Market Intelligence Engine is a multi-agent research pipeline. Given a technology topic (for example "solid-state batteries"), it searches the web with Claude, queries academic papers (arXiv) and patents (USPTO PatentsView) in parallel, then asks Claude to synthesise everything into a structured "Hype vs. Reality" Markdown report. Every finding carries a credibility label (`established`, `contested` or `unverified`), and conflicting claims are surfaced rather than resolved.

It ships as a CLI, a FastAPI service (`GET /health`, `POST /analyze`) and a small single-page web UI that the API can serve.

## Goals

- Produce a sourced, structured Hype vs. Reality report for one topic on demand.
- Make source quality visible through a credibility label on every finding.
- Preserve conflicting claims instead of averaging or reconciling them.
- Keep working when a source fails: failures are reported as coverage gaps, not errors.
- Report parallel versus sequential-equivalent latency.

## Stakeholders

Personal open-source project by Sumedh Puntambekar (MIT). Contributions are welcome; see `CONTRIBUTING.md`.

## Scope

In scope:

- Single on-demand analysis of one topic (1 to 200 characters).
- Web search, arXiv papers, PatentsView patents, Claude synthesis.
- CLI, HTTP API, and a browser UI.

Out of scope (per [README](../../../README.md) "Known limitations"):

- Persistence: nothing is stored.
- Streaming or job queues: the request blocks until the report is ready (up to 150 seconds by default).
- Authentication and rate limiting on `POST /analyze`.
- Configurable model: the model is pinned in `config.py`.

## Status

Alpha (`Development Status :: 3 - Alpha` in `apps/api/pyproject.toml`, version 0.1.0).

## Tech Stack

| Area | Technology |
| ---- | ---------- |
| Language | Python 3.12+ |
| Package manager | `uv` |
| API | FastAPI, served with uvicorn |
| LLM | `AsyncAnthropic`, model `claude-sonnet-4-6` |
| HTTP | `httpx.AsyncClient` |
| Models | Pydantic v2 |
| Tests | pytest, pytest-asyncio (mode `auto`), pytest-mock, pytest-cov (90% minimum) |
| Prompt evals | pytest cases in `apps/api/evals/` that call the real Anthropic API (billed); run by hand with `make eval`, not in `make test` or CI. See [LLM prompt evals](../features/llm-prompt-evals/overview.md) and [Setup](setup.md#prompt-evals) |
| Quality | ruff, `mypy --strict` |
| Frontend | TypeScript + Vite, Vitest, `marked` + `DOMPurify` (`apps/web/`) |
| Layout | Monorepo: `apps/api` (uv), `apps/web` (npm), `infra/docker`, root `Makefile` |
| Packaging / CI | `infra/docker/Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` (required check: `CI gate`) |

See [Architecture](architecture.md) for how the pieces fit together.
