# Analysis Report: Data Model

All models are Pydantic v2 classes in `apps/api/src/market_intelligence/models.py`. There is no database or migration; models are created per request and serialised to JSON.

## Entities

| Entity | Fields | Constraints |
| ------ | ------ | ----------- |
| `Finding` | `claim: str`, `evidence_excerpt: str`, `source_url: str \| None = None`, `document_name: str \| None = None`, `publication_date: str = "unknown"`, `credibility_label: CredibilityLabel = "unverified"` | Validator: at least one of `source_url`/`document_name` |
| `LatencyMs` | `parallel: int`, `sequential_equivalent: int` | Both required |
| `AnalyzeRequest` | `topic: str` | `str_strip_whitespace=True`, length 1..`TOPIC_MAX_LENGTH` (200) |
| `AnalysisReport` | `topic: str`, `findings: list[Finding] = []`, `coverage_gaps: list[str] = []`, `latency_ms: LatencyMs`, `markdown_report: str = ""` | `latency_ms` required |

Types: `CredibilityLabel = Literal["established", "contested", "unverified"]`.

## Relationships

- `AnalysisReport` contains many `Finding` and one `LatencyMs`.
- `AnalyzeRequest.topic` becomes `AnalysisReport.topic`.
- Findings originate from `SubagentResult` objects (see [subagent-results](../subagent-results/data-model.md)) and are re-labelled by synthesis.

## Key Queries

No queries. Access patterns:

- API returns `AnalysisReport` as the `POST /analyze` response model; the frontend reads it with camelCase names (see [web-ui](../../features/web-ui/technical.md)).
- CLI prints `markdown_report`, or `model_dump_json(indent=2)` with `--json`.
- `TOPIC_MAX_LENGTH` is the single backend source for the limit, reused by the API and CLI; the frontend keeps its own copy.
