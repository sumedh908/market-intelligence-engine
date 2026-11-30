# Market Intelligence Engine Wiki

Project documentation index. See each section for details.

## Navigation

- [Project Overview](project/overview.md)
- [Architecture](project/architecture.md)
- [Setup Guide](project/setup.md)
- [Features](features/README.md)
- [Domains](domains/README.md)
- [Runbooks](runbooks/deployment.md)

## Quick Links

| Area            | File                                 |
| --------------- | ------------------------------------ |
| Getting started | [Setup Guide](project/setup.md)      |
| New team member | [Onboarding](runbooks/onboarding.md) |
| Deploy guide    | [Deployment](runbooks/deployment.md) |
| Design decisions | [Architecture](project/architecture.md#design-decisions) |

## Code-to-Page Map

Paths are relative to the repository root. Use this to find which wiki page to update when code changes.

| Source / tests | Wiki page |
| -------------- | --------- |
| `src/market_intelligence/agents/coordinator.py`, `instrumentation.py`; `tests/test_coordinator.py`, `tests/test_instrumentation.py`, `tests/test_pipeline_e2e.py` | [research-pipeline](features/research-pipeline/technical.md) |
| `src/market_intelligence/agents/web_search.py`; `tests/test_web_search.py` | [web-search](features/web-search/technical.md) |
| `src/market_intelligence/agents/academic.py`; `tests/test_academic.py` | [academic-search](features/academic-search/technical.md) |
| `src/market_intelligence/agents/synthesis.py`; `tests/test_synthesis.py` | [synthesis](features/synthesis/technical.md) |
| `src/market_intelligence/agents/_retry.py`, `config.py`; `tests/test_retry.py`, `tests/test_config.py` | [retry-resilience](features/retry-resilience/technical.md) |
| `src/market_intelligence/api.py`, `cli.py`, `__main__.py`; `tests/test_api.py`, `tests/test_cli.py` | [api-and-cli](features/api-and-cli/technical.md) |
| `frontend/src/*`, `frontend/README.md` | [web-ui](features/web-ui/technical.md) |
| `src/market_intelligence/models.py` (`Finding`, `AnalysisReport`, `LatencyMs`, `AnalyzeRequest`); `tests/test_models.py` | [analysis-report](domains/analysis-report/business-logic.md), [data model](domains/analysis-report/data-model.md) |
| `src/market_intelligence/models.py` (`SubagentResult`, `SubagentError`); coverage-gap logic in `agents/coordinator.py` | [subagent-results](domains/subagent-results/business-logic.md), [data model](domains/subagent-results/data-model.md) |
| `Dockerfile`, `docker-entrypoint.sh`, `.github/workflows/ci.yml` | [Deployment](runbooks/deployment.md) |
| `pyproject.toml`, `README.md`, `.env.example` | [Setup Guide](project/setup.md) |
