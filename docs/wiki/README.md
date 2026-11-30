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
| Run prompt evals | [Setup Guide](project/setup.md#prompt-evals) |
| Deploy guide    | [Deployment](runbooks/deployment.md) |
| Design decisions | [Architecture](project/architecture.md#design-decisions) |

## Code-to-Page Map

Paths are relative to the repository root. Use this to find which wiki page to update when code changes.

| Source / tests | Wiki page |
| -------------- | --------- |
| `apps/api/src/market_intelligence/agents/coordinator.py`, `instrumentation.py`; `apps/api/tests/test_coordinator.py`, `apps/api/tests/test_instrumentation.py`, `apps/api/tests/test_pipeline_e2e.py` | [research-pipeline](features/research-pipeline/technical.md) |
| `apps/api/src/market_intelligence/agents/web_search.py`; `apps/api/tests/test_web_search.py` | [web-search](features/web-search/technical.md) |
| `apps/api/src/market_intelligence/agents/academic.py`; `apps/api/tests/test_academic.py` | [academic-search](features/academic-search/technical.md) |
| `apps/api/src/market_intelligence/agents/synthesis.py`; `apps/api/tests/test_synthesis.py` | [synthesis](features/synthesis/technical.md) |
| `apps/api/src/market_intelligence/agents/_retry.py`, `config.py`, `settings.py`; `apps/api/tests/test_retry.py`, `apps/api/tests/test_config.py`, `apps/api/tests/test_settings.py` | [retry-resilience](features/retry-resilience/technical.md) |
| `apps/api/src/market_intelligence/api.py`, `cli.py`, `__main__.py`; `apps/api/tests/test_api.py`, `apps/api/tests/test_cli.py` | [api-and-cli](features/api-and-cli/technical.md) |
| `apps/web/src/*`, `apps/web/README.md` | [web-ui](features/web-ui/technical.md) |
| `apps/api/evals/` (including `README.md`); `apps/api/tests/test_eval_*.py` | [llm-prompt-evals](features/llm-prompt-evals/technical.md), [synthesis](features/synthesis/technical.md#prompt-eval), [web-search](features/web-search/technical.md#prompt-eval), [Setup Guide](project/setup.md#prompt-evals) |
| `apps/api/src/market_intelligence/models.py` (`Finding`, `AnalysisReport`, `LatencyMs`, `AnalyzeRequest`); `apps/api/tests/test_models.py` | [analysis-report](domains/analysis-report/business-logic.md), [data model](domains/analysis-report/data-model.md) |
| `apps/api/src/market_intelligence/models.py` (`SubagentResult`, `SubagentError`); coverage-gap logic in `agents/coordinator.py` | [subagent-results](domains/subagent-results/business-logic.md), [data model](domains/subagent-results/data-model.md) |
| `infra/docker/*`, `docker-compose.yml`, `Makefile`, `.github/workflows/ci.yml` | [Deployment](runbooks/deployment.md) |
| `apps/api/pyproject.toml`, `README.md`, `apps/api/README.md`, `apps/web/README.md`, `CONTRIBUTING.md`, `apps/api/.env.example`, `apps/web/.env.example`, `.env.example` | [Setup Guide](project/setup.md) |
