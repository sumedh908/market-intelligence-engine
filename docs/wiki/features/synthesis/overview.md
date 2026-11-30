# Synthesis: Overview

## Purpose

Turns the raw findings from all sources into the final "Hype vs. Reality" report. Claude reads the findings, labels each one by credibility, and writes a Markdown report with the sections Hype Claims, Reality Check, Contested Findings and Coverage Gaps.

## User Stories

- As an analyst, I want one readable report instead of a pile of raw findings.
- As an analyst, I want disagreements between sources shown, not smoothed over.
- As an analyst, I want every coverage gap listed in the report.

## Acceptance Criteria

- Conflicting claims are surfaced; statistics from different sources are never combined or averaged.
- Every provided finding appears in the report, and every coverage gap is listed verbatim under "Coverage Gaps".
- Each returned finding has a credibility label of `established`, `contested` or `unverified`.
- If the model call fails or returns something unusable, a short stub report is returned with the input findings unchanged and the failure listed as a gap. Evidence is never lost.
- With no findings at all, a "No findings available to synthesize" report is returned without calling the model.

## Dependencies

- Anthropic API, model `claude-sonnet-4-6`
- [retry-resilience](../retry-resilience/overview.md)
- Domain: [analysis-report](../../domains/analysis-report/business-logic.md)
