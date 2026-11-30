# Web UI: Overview

## Purpose

A small browser page where a user types a topic, waits while the analysis runs, and reads the result: coverage gaps, the Markdown report, the list of findings with credibility badges, and a latency summary.

## User Stories

- As an analyst, I enter a topic and read the report without using a terminal.
- As an analyst, I see which findings are established, contested or unverified at a glance.
- As an analyst, I see a clear error message if the request fails or takes too long.

## Acceptance Criteria

- Topics are trimmed and limited to 200 characters, matching the backend.
- A loading state is shown while the blocking request runs.
- Coverage gaps appear first, styled as an alert, when present.
- Failures show a readable message for: network error, timeout, rejected topic, server error, service unavailable, unreadable response.
- Links only open for `http:` and `https:` sources.

## Dependencies

- `POST /analyze` from [api-and-cli](../api-and-cli/overview.md)
- Served by the API (Docker) or the Vite dev server
