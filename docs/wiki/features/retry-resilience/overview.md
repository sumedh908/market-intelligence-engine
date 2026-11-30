# Retry and Resilience: Overview

## Purpose

External services (Claude, arXiv, PatentsView) sometimes fail briefly. This feature retries those short-lived failures once, and puts time limits on every call so a slow service cannot hang a request.

## User Stories

- As an analyst, I want a brief rate limit or server hiccup not to ruin my report.
- As an operator, I want to tune timeouts without changing code.

## Acceptance Criteria

- Only HTTP 429, 5xx and connection errors are retried; other 4xx errors and timeouts are not.
- At most 2 tries in total per call, with a 1 second initial wait (capped at 10 seconds); a `Retry-After` hint is honoured.
- A retry is skipped when its wait would not fit in the remaining time budget.
- Invalid timeout settings never crash startup; they fall back to defaults with a warning.

## Dependencies

- Used by [web-search](../web-search/overview.md), [academic-search](../academic-search/overview.md), [synthesis](../synthesis/overview.md)
- Environment variables `SUBAGENT_TIMEOUT_SECONDS`, `PIPELINE_TIMEOUT_SECONDS` (see [Setup](../../project/setup.md))
