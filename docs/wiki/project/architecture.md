# Architecture

## System Overview

A request (from the CLI or `POST /analyze`) carries a topic string to `agents/coordinator.py`. The coordinator runs two subagents concurrently with `asyncio.gather()`: web search (Claude with the built-in `web_search_20250305` tool) and academic search (arXiv and PatentsView over httpx). Their findings, plus any coverage gaps, go to `agents/synthesis.py` (Claude), which returns the Markdown report and credibility-annotated findings. The coordinator assembles an `AnalysisReport`.

```
CLI / POST /analyze (topic: str)
        |
    coordinator.py   (asyncio.gather, bounded by PIPELINE_TIMEOUT_SECONDS)
        |
  +-----------------+----------------------+
  |                                        |
web_search.py                          academic.py
(Claude + built-in web_search tool)    (httpx -> arXiv XML + PatentsView JSON)
  |                                        |
  +-----------------+----------------------+
                    |
              synthesis.py (Claude)
                    |
              AnalysisReport (Pydantic)
```

## Component Map

The repository is a monorepo:

```
apps/
  api/                    Python package (uv): src/market_intelligence/, tests/, evals/, pyproject.toml, uv.lock
  web/                    Vite + TypeScript UI (npm)
infra/docker/             Dockerfile, Dockerfile.dockerignore, docker-entrypoint.sh
docker-compose.yml        Single api service (never scale beyond one replica)
Makefile                  Command entrypoint (install, lint, typecheck, test, eval, build, dev-api, dev-web, docker-build)
.github/workflows/ci.yml  CI; the `CI gate` job is the single required check
```

Component paths are under `apps/api/src/market_intelligence/` unless noted.

| Component | Role | Wiki |
| --------- | ---- | ---- |
| `agents/coordinator.py` | Runs subagents in parallel, builds coverage gaps, applies the pipeline deadline | [research-pipeline](../features/research-pipeline/overview.md) |
| `agents/web_search.py` | Claude + web search tool; parses JSON findings | [web-search](../features/web-search/overview.md) |
| `agents/academic.py` | arXiv papers and PatentsView patents | [academic-search](../features/academic-search/overview.md) |
| `agents/synthesis.py` | Claude synthesis into Markdown + annotated findings | [synthesis](../features/synthesis/overview.md) |
| `agents/_retry.py` | Shared retry policy for external calls | [retry-resilience](../features/retry-resilience/overview.md) |
| `models.py` | Pydantic v2 domain models | [analysis-report](../domains/analysis-report/business-logic.md), [subagent-results](../domains/subagent-results/business-logic.md) |
| `settings.py` | Typed env getters, `Settings` snapshot, `ConfigurationError`, pinned model, frontend dist directory resolution | [retry-resilience](../features/retry-resilience/technical.md) |
| `config.py` | Re-exports `settings.py` names; retry, arXiv and web search tunables | [retry-resilience](../features/retry-resilience/technical.md) |
| `instrumentation.py` | `timed()`, `compute_latency()`, `log_latency()` | [research-pipeline](../features/research-pipeline/technical.md) |
| `api.py` | FastAPI app: `/health`, `/analyze`, optional static UI | [api-and-cli](../features/api-and-cli/overview.md) |
| `cli.py`, `__main__.py` | Argparse entry point (`--json`, `--log-level`) | [api-and-cli](../features/api-and-cli/overview.md) |
| `apps/web/` | Vite + TypeScript single-page UI | [web-ui](../features/web-ui/overview.md) |

## Design Decisions

Recorded in ADR style and cross-checked against the code. The working rules that follow from them are in [`apps/api/AGENTS.md`](../../../apps/api/AGENTS.md).

### ADR-1: Error resilience

- **Status:** Accepted
- **Decision:** A subagent timeout or failure is caught and stored as a `SubagentError`; the pipeline continues. Coverage gaps are reported in the final output, not raised as exceptions.
- **Consequences:** Callers always get a report, possibly with gaps. Boundaries that catch broad `Exception` (coordinator guards, API last-resort handler) are deliberate. If the whole pipeline exceeds `PIPELINE_TIMEOUT_SECONDS`, a report holding only a timeout gap is returned. See [subagent-results](../domains/subagent-results/business-logic.md).

### ADR-2: Conflict preservation

- **Status:** Accepted
- **Decision:** Synthesis surfaces conflicting claims rather than resolving them. `credibility_label` (`established | contested | unverified`) is the primary classification mechanism.
- **Consequences:** The synthesis prompt forbids combining, averaging or reconciling statistics from different sources, requires every finding to appear, and requires all conflicting sources to be labelled `contested`. See [analysis-report](../domains/analysis-report/business-logic.md).

### ADR-3: No database

- **Status:** Accepted
- **Decision:** Single on-demand queries; no persistence.
- **Consequences:** No migrations or data store to operate. Nothing is cached or reusable between requests. The arXiv rate limiter also lives in process memory, so only one container and one uvicorn worker may run (see [Deployment](../runbooks/deployment.md)). The Compose file and Dockerfile enforce one replica and `--workers 1`.

### ADR-4: Async everywhere

- **Status:** Accepted
- **Decision:** All Claude SDK and HTTP calls use `AsyncAnthropic` and `httpx.AsyncClient`.
- **Consequences:** Independent work runs concurrently (`asyncio.gather` for the two subagents, and for arXiv versus patents inside the academic agent). Anthropic clients are created with `max_retries=0` because the shared retry policy owns retrying.

### ADR-5: Strict mypy

- **Status:** Accepted
- **Decision:** `mypy --strict` from day one; all new code must pass (`strict = true` in `apps/api/pyproject.toml`).
- **Consequences:** Full type hints everywhere. CI runs `uv --directory apps/api run mypy src tests evals`, so tests and prompt evals are type-checked too.

## External Dependencies

| Service | Used by | Auth |
| ------- | ------- | ---- |
| Anthropic API (`claude-sonnet-4-6`) | web search, synthesis | `ANTHROPIC_API_KEY` (required) |
| arXiv API `https://export.arxiv.org/api/query` | academic search | none; limited to one request per 3 seconds |
| PatentsView PatentSearch `https://search.patentsview.org/api/v1/patent/` | academic search | `PATENTSVIEW_API_KEY` (optional; patents skipped without it) |

## Data Flow

1. The topic is validated (`AnalyzeRequest`: stripped, 1 to 200 characters).
2. `coordinator.run` checks `ANTHROPIC_API_KEY`, then runs web search and academic search concurrently.
3. Each subagent returns a `SubagentResult` (findings or an error with partial results) with `duration_ms`.
4. The coordinator merges usable findings and builds coverage gap messages.
5. `synthesis.run` produces the Markdown report and annotated findings; on failure a raw-findings fallback report and an extra gap are used.
6. `AnalysisReport` is returned with `latency_ms` (`parallel` and `sequential_equivalent`).
