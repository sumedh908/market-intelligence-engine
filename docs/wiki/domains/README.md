# Domains

| Domain | Business Logic | Data Model |
| ------ | -------------- | ---------- |
| [analysis-report](analysis-report/business-logic.md) | Findings, credibility labels, conflict preservation, the final report | [Data model](analysis-report/data-model.md) |
| [subagent-results](subagent-results/business-logic.md) | Subagent outcomes, errors, coverage gaps, error resilience | [Data model](subagent-results/data-model.md) |

There is no database; all entities are Pydantic v2 models in `apps/api/src/market_intelligence/models.py`.
