# API and CLI: Overview

## Purpose

Two ways to run an analysis: a command-line tool for quick use and scripting, and an HTTP service for the web UI and other programs.

## User Stories

- As a developer, I run `market-intelligence "topic"` and read the Markdown report in my terminal, or add `--json` for the full report.
- As a client application, I `POST /analyze` with a topic and receive the structured report.
- As an operator, I call `GET /health` to check the service is up.

## Acceptance Criteria

- Topics are trimmed and must be 1 to 200 characters.
- CLI exit codes: 2 for an invalid topic, 1 for a missing `ANTHROPIC_API_KEY` or a pipeline failure.
- API: 200 with an `AnalysisReport`, 422 for an invalid body, 503 for a configuration problem, 500 for any other failure. Error bodies are generic and never include exception text.
- The API serves the built web UI when `FRONTEND_DIST_DIR` (or, for an editable source checkout, `apps/web/dist`) contains `index.html`.
- CORS allows only the configured origins; `*` is rejected at startup.

## Dependencies

- [research-pipeline](../research-pipeline/overview.md)
- Models: [analysis-report](../../domains/analysis-report/business-logic.md)
- Served UI: [web-ui](../web-ui/overview.md)
