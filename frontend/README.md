# Market Intelligence Frontend

Single-page Vite + TypeScript UI for the Market Intelligence Engine. It submits a topic to
`POST /analyze`, shows a loading state while the (blocking) request runs, and renders the
Markdown report, findings with credibility labels, coverage gaps and latency.

Requires Node 22.13 or newer. Dependencies are pinned to exact versions in `package.json`;
`package-lock.json` is committed.

## Commands

Run from this directory.

| Command             | Purpose                                   |
| ------------------- | ----------------------------------------- |
| `npm ci`            | Install exact locked dependencies         |
| `npm run dev`       | Start the Vite dev server on port 5173    |
| `npm test`          | Run the Vitest suite (`fetch` is mocked)  |
| `npm run typecheck` | Type-check with `tsc` (strict mode)       |
| `npm run build`     | Type-check, then build to `frontend/dist` |

## Development with the backend

1. Start the API: `uv run fastapi dev src/market_intelligence/api.py` (listens on port 8000;
   requires `ANTHROPIC_API_KEY`).
2. Start the UI: `npm run dev` and open <http://localhost:5173>.

`vite.config.ts` proxies `/analyze` and `/health` to `http://localhost:8000`, so the browser
only talks to the Vite origin and no CORS configuration is needed in development. The API
also allows CORS from `http://localhost:5173` for setups that bypass the proxy.

## Configuration

| Variable            | Default            | Meaning                                              |
| ------------------- | ------------------ | ---------------------------------------------------- |
| `VITE_API_BASE_URL` | empty (same origin) | Base URL of the API, read at build time by Vite     |

Leave it empty when the backend serves the built `frontend/dist` (Docker) or when using the
dev proxy. Set it (for example in `frontend/.env.local`) to call a backend on another origin;
that origin must then be in the backend's CORS allowlist.

## Behaviour notes

- Topics are trimmed and limited to 200 characters, matching the backend limit.
- The request is cancelled with `AbortController` after 180 seconds (the server's pipeline
  deadline is 150 seconds). Deployers should set any reverse-proxy timeout above 150 seconds.
- The report Markdown is model-generated, so it is rendered with `marked` and sanitised with
  `DOMPurify` before it reaches the DOM. Other text is inserted as text nodes.
- An unexpected response shape (for example no `findings`) degrades to empty values instead
  of throwing; a non-object body is reported as an unreadable response.
