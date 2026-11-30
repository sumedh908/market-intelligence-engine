# Subagent Results: Data Model

Pydantic v2 models in `apps/api/src/market_intelligence/models.py`. No persistence.

## Entities

| Entity | Fields | Constraints |
| ------ | ------ | ----------- |
| `SubagentResult` | `findings: list[Finding] = []`, `error: SubagentError \| None = None`, `duration_ms: int = 0` | Agents fill `duration_ms` via `model_copy(update=...)` |
| `SubagentError` | `failure_type: FailureType`, `attempted_query: str`, `partial_results: list[Finding] = []` | `failure_type` is `timeout \| api_error \| parse_error \| network_error \| rate_limited` |

`Finding` is documented in [analysis-report data model](../analysis-report/data-model.md).

## Relationships

- `SubagentResult` has zero or more `Finding` and at most one `SubagentError`.
- `SubagentError` has zero or more partial `Finding`.
- The academic agent additionally returns a separate `list[str]` of gap messages next to its `SubagentResult` (`run_with_gaps`).

## Key Queries

- Usable findings: `error.partial_results if error else findings` (coordinator `_usable_findings`).
- Sourced check for the "no preprints" gap: any `findings` item with a truthy `source_url`.
- Latency input: `duration_ms` of both results is summed into `latency_ms.sequential_equivalent`.
