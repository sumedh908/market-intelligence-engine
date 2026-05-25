# Requirements: "Hype vs. Reality" Market Intelligence Engine
**Date:** 2026-05-25
**Status:** draft

## Problem Statement
Venture capitalists and product managers evaluating emerging technology trends are bombarded with marketing claims that are rarely cross-checked against peer-reviewed research, patent filings, or analyst data. Manually triangulating across these source types is time-consuming and error-prone. This tool automates that investigation — given a topic like "Solid-state batteries in 2026", it orchestrates multiple research subagents, surfaces conflicts between sources, preserves full provenance, and delivers a structured "Hype vs. Reality" report that distinguishes well-established facts from contested claims.

## Requirements

- R1. The system must expose a **CLI entrypoint** that accepts a topic string and returns a rendered Markdown report to stdout.
- R2. The system must expose a **FastAPI REST endpoint** (`POST /analyze`) that accepts a topic string and returns a JSON response containing the full report payload and embedded Markdown.
- R3. A **coordinator agent** must orchestrate all subagents; its `allowedTools` must include `Task`. It must pass research findings explicitly in each subagent's prompt — no reliance on implicit context inheritance.
- R4. The coordinator must **emit all subagent Task calls in a single response** (parallel execution). A latency comparison between parallel and sequential execution must be logged and included in the JSON metadata.
- R5. Each finding produced by a subagent must be a **structured object** containing: `claim` (string), `evidence_excerpt` (string), `source_url` or `document_name` (string), and `publication_date` (ISO 8601 or `"unknown"`).
- R6. The synthesis subagent must **preserve source attribution** when combining findings — it must never merge or flatten claims from different sources without retaining individual provenance.
- R7. The system must implement **error propagation**: if a subagent times out or fails, the coordinator receives a structured error object with `failure_type`, `attempted_query`, and `partial_results`. The coordinator must continue with available results and annotate the final report with a **Coverage Gaps** section.
- R8. When two or more credible sources report **conflicting statistics or conclusions** on the same claim, the synthesis output must preserve both values with full attribution rather than selecting one, and must classify the finding as `"contested"` rather than `"established"`.
- R9. All data sources accessed must be **free and publicly accessible** — no paid subscriptions, paywalled APIs, or authenticated data providers. Targeted source categories: news & blogs, academic preprints (arXiv), patent databases (USPTO/EPO public search), and free financial/analyst reports.
- R10. The project must use **Python 3.12**, **uv** as the package manager, and the **Claude Agent SDK** operating within a Claude Code session (no explicit API key passing required).
- R11. CLI output must be **Markdown**; API output must be **JSON with an embedded `markdown_report` string field** alongside structured metadata (sources, findings, coverage gaps, latency stats).

## Actors

- A1. **VC / Product Manager** — end user who submits a technology topic and consumes the final Hype vs. Reality report.
- A2. **Coordinator Agent** — the top-level Claude agent that plans the research, delegates to subagents, aggregates results, handles errors, and drives the synthesis step.
- A3. **Web Search Subagent** — searches news sites, blogs, and financial/analyst sources for marketing claims and industry narratives about the topic.
- A4. **Academic & Patent Subagent** — queries arXiv, USPTO, and EPO public search for peer-reviewed papers and patent filings relevant to the topic.
- A5. **Synthesis Subagent** — receives structured findings from A3 and A4, resolves or flags conflicts, classifies claims as `established` / `contested` / `unverified`, and writes the final report sections.
- A6. **FastAPI Server** — runtime process that wraps the pipeline and serves A1 over HTTP.

## Acceptance Examples

- AE1. Given A1 submits `"Solid-state batteries in 2026"` via CLI, when the pipeline completes successfully, then stdout contains a Markdown report with at minimum three sections: **Hype Claims**, **Reality Check**, and **Contested Findings**, and each claim cites at least one source with a URL or document name and publication date.
- AE2. Given A1 submits the same topic via `POST /analyze`, when the pipeline completes, then the response is valid JSON containing a `markdown_report` string, a `findings` array where each element has `claim`, `evidence_excerpt`, `source_url`, and `publication_date` fields, and a `latency_ms` field comparing parallel vs. sequential execution time.
- AE3. Given the coordinator emits two subagent Task calls in one response (A3 and A4 in parallel), when both complete, then the `latency_ms.parallel` value logged is less than the sum of individual subagent durations, confirming true parallel execution.
- AE4. Given A3 returns a timeout error during execution, when the coordinator receives the structured error with `failure_type: "timeout"` and `partial_results`, then the final report includes a **Coverage Gaps** section noting that web/news sources were unavailable, and the rest of the report is generated from A4's results.
- AE5. Given two sources report different energy density figures for solid-state batteries (e.g., Source A: 400 Wh/kg, Source B: 250 Wh/kg), when the synthesis subagent processes both findings, then the output preserves both values with individual source attributions and classifies this claim as `"contested"` — it must not select or average the values.
- AE6. Given A1 queries a topic where no academic preprints are found on arXiv, when the Academic & Patent Subagent reports zero results, then the coordinator annotates the Coverage Gaps section with `"No academic preprints found for this topic"` and proceeds without failing the entire pipeline.

## Out of Scope

- Paid or authenticated data sources (Bloomberg, Gartner paywalled reports, PitchBook, etc.).
- A frontend UI or web dashboard — CLI and FastAPI only for this iteration.
- PDF ingestion or local document upload — all sources accessed via public web URLs.
- User authentication, multi-tenancy, or report persistence (database storage).
- Scheduled / recurring research runs — single on-demand queries only.
- Fine-tuning or training any models.

## Open Questions

- [ ] What timeout threshold (seconds) should trigger the structured timeout error in R7 — and should it be configurable per subagent?
- [ ] For patent searches, should the tool parse patent claim text directly (complex) or surface only metadata (title, filing date, assignee, abstract)?
- [ ] How should `publication_date` be handled for sources that don't expose it (e.g., undated blog posts) — use crawl date, scrape page metadata, or mark as `"unknown"`?
- [ ] Should the latency benchmark (R4) run a sequential simulation at startup, or rely on pre-measured baseline values stored in config?
