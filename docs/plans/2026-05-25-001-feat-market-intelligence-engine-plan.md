# Plan: "Hype vs. Reality" Market Intelligence Engine
**Date:** 2026-05-25
**Status:** draft
**Origin:** docs/brainstorms/2026-05-25-market-intelligence-engine-requirements.md

---

## Context & Decisions

- **D1. Claude SDK auth via environment only.** Use `anthropic` Python SDK (`Anthropic()` constructor). `ANTHROPIC_API_KEY` is read from the environment — set automatically by the Claude Code session. No `.env` file, no hardcoded keys, no secret files.
- **D2. `Task` is implemented as a custom tool definition on the coordinator.** The coordinator model receives a `Task` tool in its tools list. When it calls `Task`, the orchestrator layer executes a new `messages.create()` call with the delegated prompt and returns the result. This is the "allowedTools includes Task" requirement made concrete in the `anthropic` SDK.
- **D3. Parallel execution via concurrent `messages.create()` calls.** When the coordinator emits two `Task` calls in one response, the orchestrator runs both in `asyncio.gather()`. Sequential-equivalent latency is computed as the sum of individual subagent wall-clock durations — no second sequential research pass is needed.
- **D4. Subagent timeout is 60 seconds, configurable via `SUBAGENT_TIMEOUT_SECONDS` env var.** A timed-out subagent raises a structured `SubagentError` with `failure_type="timeout"`. The coordinator proceeds with results from the surviving subagents.
- **D5. Patent search returns metadata only** (title, filing date, assignee, abstract). Full claim text parsing is out of scope for this iteration.
- **D6. Undated sources get `publication_date: "unknown"`.** No crawl-date fallback or page-metadata scraping.
- **D7. Free data sources only; EPO OPS is out of scope for MVP.** Web search uses the `web_search` built-in tool available via the Claude API (no third-party search API key required). Academic data uses the arXiv API (no auth). Patent data uses the USPTO PatentsView API (free, no auth) only. EPO OPS requires a free registered client ID/secret — that credential management adds scope without significant MVP value; a future iteration can add it. EPO is excluded, not deferred-pending-decision.
- **D11. `POST /analyze` blocks until the full report is ready; SSE streaming is out of scope for MVP.** The target users (VCs, PMs) query on-demand in low volume — long-poll latency is acceptable. Adding SSE requires streaming infrastructure (event generators, client reconnect logic) that is disproportionate to MVP needs. This decision is revisited when concurrent usage or latency SLAs require it.
- **D12. Model is pinned to `claude-sonnet-4-6` across all agents.** This model supports the `web_search` built-in tool. The model string is set once in `src/market_intelligence/config.py` and imported everywhere — no scattered string literals. U1 scaffold includes `config.py` with a startup check that raises `RuntimeError` if the model is unavailable.
- **D8. All domain shapes use Pydantic `BaseModel`.** FastAPI serialization and structured prompt injection both benefit from Pydantic's schema/dict export. `frozen=True` is not used because findings are assembled incrementally.
- **D9. Source layout is `src/market_intelligence/` with a mirrored `tests/` tree.** PEP 517 editable install via `uv`. All Coditas Python conventions (ruff, mypy, 100-char lines, `from __future__ import annotations`, `__all__`) are enforced from day one.
- **D10. CLI output is Markdown printed to stdout; FastAPI output is a JSON envelope** with a `markdown_report` string field plus structured `findings`, `coverage_gaps`, and `latency_ms` fields.

---

## Scope

**In scope:**
- uv project scaffold, `pyproject.toml`, ruff + mypy config
- Pydantic domain models: `Finding`, `SubagentError`, `ResearchResult`, `AnalysisReport`
- Web Search Subagent: news/blogs and free financial sources via Claude `web_search` tool
- Academic & Patent Subagent: arXiv API + USPTO PatentsView API (EPO OPS excluded per D7)
- Coordinator Agent: parallel `Task` emission, structured error propagation, context passing via explicit prompt injection
- Synthesis Subagent: provenance preservation, `established` / `contested` / `unverified` classification, Coverage Gaps section
- Latency instrumentation: parallel wall-clock time vs. sequential-equivalent sum, embedded in report metadata
- CLI entrypoint (`python -m market_intelligence` or `market-intelligence` console script)
- FastAPI server with `POST /analyze` endpoint
- pytest suite mirroring all units with happy path / edge / error scenarios

**Out of scope:**
- Frontend UI or web dashboard
- Local PDF or document file upload
- User authentication or multi-tenancy
- Database persistence or report storage
- Scheduled or recurring research runs
- Paid/authenticated data sources
- Full patent claim text parsing
- Fine-tuning or model training

---

## Implementation Units

- **U1. Project Scaffold** — Initialize uv project, `pyproject.toml`, `src/` layout, ruff + mypy config, central config module, and directory skeleton.
  - Files: `pyproject.toml`, `src/market_intelligence/__init__.py`, `src/market_intelligence/py.typed`, `src/market_intelligence/config.py`, `tests/conftest.py`, `.python-version`, `ruff.toml` (or `[tool.ruff]` in pyproject)
  - `config.py` responsibilities: define `MODEL = "claude-sonnet-4-6"` and `SUBAGENT_TIMEOUT_SECONDS` (read from env, default 60); expose a `check_env()` function that raises `RuntimeError` with a clear message if `ANTHROPIC_API_KEY` is absent.
  - Depends on: —
  - Test scenarios:
    - Happy path: `uv run python -c "import market_intelligence"` exits 0 with no import errors.
    - Edge case: `uv run ruff check src/` on the initial scaffold returns zero violations.
    - Error path: `uv run mypy src/` on the initial scaffold returns zero type errors.

- **U2. Domain Data Models** — Define all Pydantic models shared across the pipeline.
  - Files: `src/market_intelligence/models.py`
  - Depends on: U1
  - Shapes to define:
    - `Finding`: `claim`, `evidence_excerpt`, `source_url | None`, `document_name | None`, `publication_date` (ISO string or `"unknown"`), `credibility_label` (`"established"` | `"contested"` | `"unverified"`)
    - `SubagentError`: `failure_type` (`"timeout"` | `"api_error"` | `"parse_error"`), `attempted_query`, `partial_results: list[Finding]`
    - `SubagentResult`: `findings: list[Finding]`, `error: SubagentError | None`, `duration_ms: int`
    - `AnalysisReport`: `topic`, `findings`, `coverage_gaps: list[str]`, `latency_ms` (`parallel`, `sequential_equivalent`), `markdown_report`
  - Test scenarios:
    - Happy path: Constructing a `Finding` with all required fields serializes to dict and round-trips via `model_validate`.
    - Edge case: `Finding` with both `source_url=None` and `document_name=None` fails Pydantic validation (add a model validator enforcing at least one is non-null).
    - Error path: Passing an unrecognized `credibility_label` value raises a `ValidationError`, not a silent coercion.

- **U3. Web Search Subagent** — Subagent that uses Claude's built-in `web_search` tool to gather hype claims from news, blogs, and free analyst sources.
  - Files: `src/market_intelligence/agents/web_search.py`
  - Depends on: U2
  - Responsibilities: receive topic string, run `messages.create()` with `web_search` in tools, parse assistant output into `list[Finding]`, return `SubagentResult`.
  - Test scenarios:
    - Happy path: Given topic `"solid-state batteries 2026"`, the subagent returns a `SubagentResult` with at least one `Finding` whose `source_url` is non-null.
    - Edge case: Given a highly obscure topic with zero search results, the subagent returns `SubagentResult(findings=[], error=None)` rather than raising.
    - Error path (timeout): When the Claude API call raises `anthropic.APITimeoutError`, the subagent catches it and returns `SubagentResult(findings=[], error=SubagentError(failure_type="timeout", ...))`.
    - Error path (parse failure): When the model returns a response that cannot be parsed into `list[Finding]` (e.g., malformed JSON or missing required fields), the subagent returns `SubagentResult(findings=[], error=SubagentError(failure_type="parse_error", attempted_query=topic, partial_results=[]))` — it must not raise an unhandled exception.
    - Error path (non-timeout API error): When the Claude API raises `anthropic.APIStatusError` (e.g., HTTP 429 or 500), the subagent returns `SubagentResult(findings=[], error=SubagentError(failure_type="api_error", ...))`.

- **U4. Academic & Patent Subagent** — Subagent that queries arXiv, USPTO PatentsView, and EPO OPS for peer-reviewed and patent evidence.
  - Files: `src/market_intelligence/agents/academic.py`
  - Depends on: U2
  - Responsibilities: query arXiv Search API (`export.arxiv.org/api/query`) and USPTO PatentsView API (`api.patentsview.org`) with `httpx`; parse responses into `list[Finding]` with `document_name` set to paper/patent title; respect rate limits with `asyncio.sleep`.
  - Test scenarios:
    - Happy path: Given topic `"solid-state battery electrolyte"`, the subagent returns findings where `document_name` is populated and `publication_date` matches the arXiv submission date format.
    - Edge case: Given a topic with no arXiv results but USPTO hits, the subagent returns only patent findings and does not fail or return an error.
    - Error path: When arXiv returns HTTP 503, the subagent retries once, then captures the failure in `SubagentError(failure_type="api_error", ...)` while returning any already-collected patent findings as `partial_results`.

- **U5. Coordinator Agent** — Top-level orchestrator that emits parallel `Task` tool calls, collects `SubagentResult` objects, and handles error propagation.
  - Files: `src/market_intelligence/agents/coordinator.py`
  - Depends on: U2, U3, U4
  - Key behaviors:
    - Define a `Task` tool in the coordinator's tools list; when called, dispatch to the appropriate subagent function.
    - Emit both U3 and U4 Task calls in a single `messages.create()` response; execute them via `asyncio.gather()`.
    - Each subagent receives its topic and any prior research context explicitly in its prompt string — no automatic context inheritance.
    - On subagent `SubagentError`, add a human-readable coverage gap string and continue.
    - Collect all `SubagentResult` objects and pass findings list explicitly to the synthesis subagent (U6).
  - Test scenarios:
    - Happy path: Both subagents succeed; coordinator passes the merged findings list to synthesis; final `AnalysisReport` has no coverage gaps.
    - Happy path (startup check): When `config.check_env()` is called at coordinator init and `ANTHROPIC_API_KEY` is set, no exception is raised and `MODEL` resolves to `"claude-sonnet-4-6"`.
    - Edge case: One subagent returns zero findings but no error; coordinator proceeds and the report reflects reduced evidence without a coverage gap annotation.
    - Error path: U3 times out; coordinator receives `SubagentError(failure_type="timeout")`; final report includes a `coverage_gaps` entry like `"Web/news search timed out after 60s — marketing claim coverage may be incomplete"`.
    - Error path (startup): When `ANTHROPIC_API_KEY` is absent, `config.check_env()` raises `RuntimeError` with a message containing `"ANTHROPIC_API_KEY"` before any API call is made.

- **U6. Synthesis Subagent** — Subagent that receives all findings, classifies each as established/contested/unverified, preserves attribution, and writes the Markdown report body.
  - Files: `src/market_intelligence/agents/synthesis.py`
  - Depends on: U2
  - Responsibilities:
    - Receive a JSON-serialized findings list in its prompt (no implicit context).
    - Group findings by claim topic; when two sources report conflicting values on the same claim, classify both as `"contested"` and preserve both with full attribution.
    - Output the Markdown body with sections: **Hype Claims**, **Reality Check**, **Contested Findings**, **Coverage Gaps** (if any).
    - Return the Markdown string and the annotated `list[Finding]` (with `credibility_label` set) as a structured response.
  - Test scenarios:
    - Happy path: Given two non-conflicting findings from different sources, both appear in the report with source citations; neither is dropped.
    - Edge case: Given findings where `publication_date` is `"unknown"` for all, the report renders without dates rather than erroring.
    - Error path (conflict preservation): Given two findings with contradictory numerical claims (e.g., 400 Wh/kg vs 250 Wh/kg from different sources), the output must contain both literal values with individual source attributions AND must not contain any synthesized or averaged value (e.g., assert `"325"` does not appear in the report, assert `"400"` and `"250"` both appear, assert both are labelled `"contested"`).
    - Error path (no silent drop): Given three findings on the same claim where one is from a known-hype source and two from academic sources, all three must appear in the output — none may be silently discarded as "duplicates".

- **U7. Latency Instrumentation** — Measure and record parallel wall-clock time and sequential-equivalent time for each pipeline run.
  - Files: `src/market_intelligence/instrumentation.py`
  - Depends on: U2
  - Responsibilities:
    - Wrap async subagent calls with `time.perf_counter()` to record individual durations.
    - Compute `sequential_equivalent_ms` as the sum of individual subagent durations.
    - Compute `parallel_ms` as the wall-clock time of the `asyncio.gather()` call.
    - Attach both values to `AnalysisReport.latency_ms`.
    - Emit a structured log line at `INFO` level after each run.
  - Test scenarios:
    - Happy path: After a run with two subagents taking ~2s each in parallel, `latency_ms.parallel` < `latency_ms.sequential_equivalent`.
    - Edge case: If only one subagent runs (the other errored before starting), `sequential_equivalent_ms` equals that single subagent's duration.
    - Error path: If `perf_counter` wraps or returns a negative delta (clock skew), the instrumentation clamps to 0 rather than emitting a negative value.

- **U8. CLI Entrypoint** — Accept a topic string from the command line and render the Markdown report to stdout.
  - Files: `src/market_intelligence/cli.py`
  - Depends on: U5, U6, U7
  - Responsibilities:
    - Accept topic as a positional argument; `--json` flag switches output to raw JSON (same payload as FastAPI).
    - Run `asyncio.run(coordinator.run(topic))` to execute the pipeline.
    - Print `AnalysisReport.markdown_report` to stdout; all logs go to stderr.
    - Exit with code 0 on success, 1 on unhandled errors.
  - Test scenarios:
    - Happy path: `python -m market_intelligence "AI software engineers"` prints a non-empty Markdown string to stdout and exits 0.
    - Edge case: `python -m market_intelligence ""` (empty string) exits 1 with a usage error message to stderr, no API calls made.
    - Error path: When `ANTHROPIC_API_KEY` is unset, CLI exits 1 with a clear message (`"ANTHROPIC_API_KEY not set in environment"`), not a raw SDK traceback.

- **U9. FastAPI Server** — Serve the pipeline over HTTP with `POST /analyze` returning a structured JSON response.
  - Files: `src/market_intelligence/api.py`
  - Depends on: U5, U6, U7
  - Endpoints:
    - `POST /analyze` — body: `{"topic": str}`; response: `AnalysisReport` as JSON (Pydantic `.model_dump()`).
    - `GET /health` — returns `{"status": "ok"}` for liveness checks.
  - Responsibilities:
    - Run the coordinator pipeline in an `asyncio` background task; FastAPI's `async def` handler awaits it directly.
    - All validation errors (empty topic, missing field) return HTTP 422 via FastAPI's default Pydantic integration.
  - Test scenarios:
    - Happy path: `POST /analyze {"topic": "solid-state batteries 2026"}` returns HTTP 200 with a JSON body containing `findings`, `coverage_gaps`, `latency_ms`, and `markdown_report` fields.
    - Edge case: `POST /analyze {"topic": ""}` returns HTTP 422 (Pydantic validation error, topic cannot be empty string — add `min_length=1` constraint).
    - Error path: `POST /analyze {}` (missing `topic` field) returns HTTP 422 with a field-level error message, not HTTP 500.

- **U10. Integration & Unit Test Suite** — Full pytest suite mirroring the `src/` tree, covering each unit plus end-to-end conflict and error-propagation scenarios.
  - Files: `tests/conftest.py`, `tests/test_models.py`, `tests/test_web_search.py`, `tests/test_academic.py`, `tests/test_coordinator.py`, `tests/test_synthesis.py`, `tests/test_instrumentation.py`, `tests/test_cli.py`, `tests/test_api.py`
  - Depends on: U1–U9
  - Key fixtures (in `conftest.py`):
    - `mock_anthropic_client` — patches `anthropic.AsyncAnthropic` to return deterministic fixture responses; prevents real API calls in unit tests.
    - `sample_findings` — a `list[Finding]` fixture covering established, contested, and unverified cases.
    - `timeout_error_result` — a `SubagentResult` simulating a timeout for error-path tests.
  - Test scenarios:
    - Happy path (end-to-end): With both subagents mocked to return `sample_findings`, the coordinator produces an `AnalysisReport` where `len(findings) > 0` and `markdown_report` contains all three report sections.
    - Edge case (conflict preservation): Given `sample_findings` with two `Finding` objects on the same claim with different numerical values, the synthesis output contains both values and marks both as `"contested"`.
    - Error path (partial results): Given `mock_anthropic_client` raising `APITimeoutError` for the web search subagent only, the final report has one entry in `coverage_gaps` and findings are drawn solely from the academic subagent mock.

---

## Risks & Dependencies

- **R1. Claude `web_search` built-in tool availability.** The `web_search` tool must be available on the target Claude model used at runtime. Mitigation: model is pinned to `claude-sonnet-4-6` in `config.py` (U1/D12); `config.check_env()` validates the key is present before any call; U5 tests assert a clear `RuntimeError` surfaces if the key is missing (not a raw SDK exception).
- **R2. arXiv and USPTO API rate limits.** Both are free but rate-limited (arXiv: ~3 req/s; PatentsView: undocumented). Mitigation: add `asyncio.sleep(0.4)` between paginated requests; implement exponential backoff on HTTP 429/503.
- **R3. Synthesis subagent faithfulness under adversarial inputs.** The synthesis step relies on the model to preserve conflicting values without merging them. A poorly constructed prompt may cause silent averaging. Mitigation: include explicit instructions in the synthesis prompt ("you must never combine statistics from different sources") and verify via AE5 integration test with a deterministic mock.
- **R4. mypy / ruff hooks fire on every Write.** The PostToolUse hooks in `.claude/settings.json` run lint and typecheck after every file edit. If the scaffold is incomplete (e.g., mypy sees missing stubs), every edit will surface noisy hook output. Mitigation: configure mypy in `pyproject.toml` with `ignore_missing_imports = true` for third-party stubs until type stub packages are added.
- **R5. `asyncio` event loop interaction with FastAPI.** FastAPI uses its own event loop; running `asyncio.run()` inside an `async def` endpoint will raise `RuntimeError`. Mitigation: the FastAPI handler must `await coordinator.run(topic)` directly — no nested `asyncio.run()` calls.

---

## Open Questions

- [ ] Q1 (resolved): Subagent timeout = 60s; configurable via `SUBAGENT_TIMEOUT_SECONDS` env var. See D4.
- [ ] Q2 (resolved): Patent search = metadata only (title, filing date, assignee, abstract). See D5.
- [ ] Q3 (resolved): Undated sources → `publication_date: "unknown"`. See D6.
- [ ] Q4 (resolved): Sequential latency = sum of individual subagent durations; no second research pass. See D3.
- [x] SSE streaming vs. blocking: resolved as blocking per D11. Revisit when concurrent usage or latency SLAs require it.
- [x] EPO OPS authentication: resolved as out of scope per D7. USPTO PatentsView (no auth) covers patent evidence for MVP.
