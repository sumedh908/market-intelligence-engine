# Research Pipeline: Overview

## Purpose

The research pipeline is the heart of the product. For one topic it launches the web search and the academic/patent search at the same time, collects what they find, notes anything that could not be searched, and hands everything to synthesis. The user gets one report even if part of the research failed.

## User Stories

- As an analyst, I enter a topic and receive one report that combines web, paper and patent evidence.
- As an analyst, I want to be told which sources failed so I know where the report may be incomplete.
- As an operator, I want to see how much time running in parallel saved.

## Acceptance Criteria

- Web and academic searches run concurrently, not one after the other.
- A failure or timeout in one source never stops the report; it appears as a coverage gap.
- If synthesis fails, a plain report listing the raw findings is returned with an extra coverage gap.
- If the whole run exceeds the pipeline deadline (150 seconds by default), the report contains only a timeout gap.
- The report includes `latency_ms.parallel` and `latency_ms.sequential_equivalent`.
- A missing `ANTHROPIC_API_KEY` is the one condition that raises (`ConfigurationError`).

## Dependencies

- [web-search](../web-search/overview.md), [academic-search](../academic-search/overview.md), [synthesis](../synthesis/overview.md)
- [retry-resilience](../retry-resilience/overview.md) for timeouts
- Domains: [subagent-results](../../domains/subagent-results/business-logic.md), [analysis-report](../../domains/analysis-report/business-logic.md)
