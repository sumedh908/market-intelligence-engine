# Analysis Report: Business Logic

## Domain Purpose

Owns what the product delivers: a sourced, credibility-labelled "Hype vs. Reality" report for one topic, with conflicting claims kept visible.

## Core Rules

- **Sourced claims only.** A `Finding` must have at least one of `source_url` or `document_name`; otherwise validation fails (and the item is dropped by the agents that parse model output).
- **Credibility labels.** Exactly `established`, `contested` or `unverified`. Default is `unverified`. Meaning: established = well-sourced or corroborated, contested = sources disagree, unverified = not corroborated. The model assigns labels during synthesis from source quality and corroboration; the first-pass labels from the agents are: arXiv papers `unverified`, patents `established`, web findings as returned by the model.
- **Conflict preservation.** Synthesis never combines, averages or reconciles statistics from different sources; each literal value is quoted with its own source. When sources conflict on the same claim, all of them are labelled `contested`.
- **Nothing is dropped.** Every provided finding must appear in the report; duplicates are not removed.
- **Coverage gaps are always visible.** Every gap is listed verbatim in the report's "Coverage Gaps" section; the code enforces this after the model responds.
- **Topic validation.** `AnalyzeRequest.topic` is stripped of whitespace and must be 1 to 200 characters (`TOPIC_MAX_LENGTH`).
- **Latency.** `latency_ms.parallel` is wall-clock time of the parallel subagent stage; `sequential_equivalent` is the sum of the subagent durations.

## Workflows

1. A topic is validated as an `AnalyzeRequest`.
2. Subagents gather findings (see [subagent-results](../subagent-results/business-logic.md)).
3. Synthesis returns Markdown with sections Hype Claims, Reality Check, Contested Findings, Coverage Gaps, plus annotated findings.
4. The coordinator packages `topic`, `findings`, `coverage_gaps`, `latency_ms`, `markdown_report` into an `AnalysisReport`.

## Edge Cases

- If synthesis fails, `markdown_report` is a stub or raw-findings listing, and findings keep their agent-assigned labels (no conflict analysis).
- If the whole pipeline times out, the report has no findings and one timeout gap.
- If synthesis returns no valid annotated findings, the input findings are used instead.
- `publication_date` defaults to the string `unknown`; it is free text, not a date type.
- The synthesis conflict rules are enforced by the prompt. The manually run [synthesis prompt eval](../../features/synthesis/technical.md#prompt-eval) checks the `contested` labels for fixed cases, but nothing checks them at runtime; [TBD — needs product decision: should the code verify that conflicting findings were all labelled `contested`?]
