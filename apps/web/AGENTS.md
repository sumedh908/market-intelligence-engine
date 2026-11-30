# Web UI (apps/web)

Commands, repository-wide rules and the fields shared with the backend are in the
[root AGENTS.md](../../AGENTS.md).

## Rules

- Plain TypeScript and DOM APIs, with no UI framework. Do not add one unless asked.
- API data and model output are untrusted. Build elements with `createElement` in `src/dom.ts`
  (text goes in as `textContent`). Render Markdown only with `renderMarkdown` in
  `src/markdown.ts`, which sanitises with DOMPurify. Do not assign them to `innerHTML`.
- Only `src/api-parse.ts` reads fields of the raw response body. It maps `snake_case` to
  `camelCase` and degrades bad or missing fields to empty values instead of throwing.
- Expected request failures are returned as `AnalyzeResult` values, not thrown.
- The client timeout is derived in `src/constants.ts` and must stay longer than the backend
  pipeline deadline.
- `VITE_API_BASE_URL` is read at build time. Empty means same origin, which the dev proxy and
  the API-served build both rely on.
- Dependencies are pinned to exact versions; commit `package-lock.json` with any change.

## Code conventions

- TypeScript is strict, with `noUncheckedIndexedAccess` (indexed reads may be `undefined`) and
  `verbatimModuleSyntax` (use `import type` for types).
- Use named exports, with explicit return types and TSDoc on each export.
- Shared constants go in `src/constants.ts`; styles go in `src/style.css`.

## Implementing common changes

### Show a new report field

1. `types.ts`: add the `camelCase` property.
2. `api-parse.ts`: parse it from the `snake_case` key, with a fallback.
3. `report-view.ts`: render it with a `render<Part>` function called from `renderReport` or
   `renderFinding`; add its class to `style.css`.
4. `test-fixtures.ts`: add the wire field to `wireReport` or `wireFinding`.
5. Cover present and malformed values in `api-client.test.ts` (parser behaviour) and the output
   in `report-view.test.ts`.

### Call a new endpoint

Add the path to `constants.ts` and to `PROXIED_PATHS` in `vite.config.ts`, parse the body in
`api-parse.ts`, and return a typed result from `api-client.ts`. A new failure category goes in
`ApiErrorKind`, `ERROR_MESSAGES` and `statusToErrorKind`.

### Add a control or UI state

In `app.ts`, create the element in `buildElements`, mount it in `createView`, and change it
through an `AppView` method defined in `bindView`. Give status and error regions an ARIA role
and give inputs a label.

## Tests

- Tests sit beside the source as `src/*.test.ts` (Vitest, jsdom).
- Fake the network with `stubFetch`, `jsonResponse` and `wireReport` from `test-fixtures.ts`.
  Mocks and stubbed globals are restored automatically; restore fake timers yourself.
- To check a change in a browser, run the API and the dev server (see root commands).
  Submitting a topic there makes a billed API call.
