# Web UI: Technical

## Implementation

Vite + TypeScript single-page app in `apps/web/` (strict TypeScript, Vitest). `main.ts` mounts the app from `app.ts` into `#app`.

- `api-client.ts`: `analyzeTopic(topic, options)` POSTs `{topic}` to `/analyze` and returns an `AnalyzeResult` (`status: 'ok' | 'error'`), never throwing for expected failures. An `AbortController` cancels after `REQUEST_TIMEOUT_MS` (150s backend default + 30s margin = 180s). Status mapping: 422 -> `validation`, 503 -> `unavailable`, >=500 -> `server`, other non-2xx -> `http`; abort -> `timeout`; fetch failure -> `network`; bad body -> `invalid_response`.
- `api-parse.ts`: converts the snake_case payload into the camelCase `Report` type, degrading unexpected shapes to empty values.
- `report-view.ts`: `renderReport(report)` builds DOM in this order: coverage gaps (role `alert`), Markdown report, findings list (or empty state), latency line.
- `markdown.ts`: renders model-generated Markdown with `marked` and sanitises it with `DOMPurify`. Other text uses text nodes (`dom.ts` `createElement`).
- `config.ts`: `API_BASE_URL` from `VITE_API_BASE_URL` (empty means same origin).
- `types.ts`: `Finding`, `Latency`, `Report`, `ApiErrorKind`, `AnalyzeResult`.

Dev: `vite.config.ts` proxies `/analyze` and `/health` to `http://localhost:8000`. Production: `npm run build` emits `apps/web/dist`, which the API serves (Docker sets `FRONTEND_DIST_DIR=/app/web/dist`; an editable source checkout falls back to `apps/web/dist` on its own).

## Data Flow

Form submit -> trim/validate -> `analyzeTopic` -> `parseReport` -> `renderReport` -> DOM.

## Key Files

| File | Description |
| ---- | ----------- |
| `apps/web/src/main.ts`, `app.ts` | Bootstrap and UI wiring |
| `apps/web/src/api-client.ts`, `api-parse.ts` | API call and response normalisation |
| `apps/web/src/report-view.ts`, `markdown.ts`, `dom.ts` | Rendering and sanitising |
| `apps/web/src/constants.ts`, `config.ts`, `types.ts` | Constants, config, types |
| `apps/web/src/*.test.ts`, `test-fixtures.ts` | Vitest tests and fixtures |
| `apps/web/README.md` | Web app commands and notes |

## Edge Cases

- `REQUEST_TIMEOUT_MS` is derived from the backend default (150s); if `PIPELINE_TIMEOUT_SECONDS` is raised above it, the UI will time out first.
- Source URLs that are not `http(s)` render as plain text.
- `TOPIC_MAX_LENGTH` is duplicated in the frontend and in `models.py` (kept in sync by hand).

## Tests

From the repository root (or run the plain `npm` commands from `apps/web/`):

```bash
npm --prefix apps/web ci
npm --prefix apps/web test
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```
