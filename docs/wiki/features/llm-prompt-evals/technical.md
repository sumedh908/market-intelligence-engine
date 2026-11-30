# LLM Prompt Evals: Technical

## Implementation

The evals are a pytest suite in `apps/api/evals/`, separate from `apps/api/tests/`. `testpaths` in
`apps/api/pyproject.toml` lists only `tests`, and that file registers the `eval` marker. The root
`make eval` target runs `pytest evals/ -m eval` and passes `K` on as `-k`. For commands, see the
[evals guide](../../../../apps/api/evals/README.md#run).

Graders are deterministic Python checks (no LLM judge) applied to the model's output **before** the
agents repair it.

### Session setup (`conftest.py`)

- `pytest_configure` calls `check_env()` and raises `pytest.UsageError` when `ANTHROPIC_API_KEY` is
  unset or empty.
- `pytest_collection_modifyitems` (`tryfirst`, so it runs before `-m` deselection) adds the `eval`
  marker to every item under `evals/`.
- `pytest_terminal_summary` writes an `INFRASTRUCTURE FAILURE` section naming the cases that got no
  model answer.

### Agent access (`runner.py`)

The only eval module that uses private members of the agents. The evals do not call either agent's
`run()`.

| Runner name | Backed by |
| ----------- | --------- |
| `request_synthesis` | `synthesis._create` (includes the agent's retry policy and timeout) |
| `request_web_search` | `web_search._call_model` (includes paused-turn continuations; the caller applies the overall timeout) |
| `web_search_timeout_seconds` | `web_search._timeout_seconds` |
| `extract_findings_list` | `web_search._extract_findings_list` (the lenient parser) |
| `failure_type_for` | `web_search._failure_for` |
| `SYNTHESIS_TOOL`, `SYNTHESIS_TOOL_NAME`, `SYNTHESIS_GAPS_HEADING` | `synthesis._SYNTHESIS_TOOL`, `_TOOL_NAME`, `_GAPS_HEADING` |
| `WEB_SEARCH_SYSTEM_PROMPT`, `INCOMPLETE_STOP_REASONS`, `ModelOutput` | `web_search._SYSTEM_PROMPT`, `_STOP_MAX_TOKENS` and `_STOP_PAUSE_TURN`, `_ModelOutput` |

Both request functions build `AsyncAnthropic(max_retries=0)` themselves, as the agents do.

### Cases (`datasets.py`, `datasets/*.json`)

`load_cases` reads a UTF-8, non-empty JSON array and validates each item against an `EvalCase`
subclass (frozen, unknown fields rejected, unique non-blank `id`). Any problem raises `DatasetError`
naming the file and the case, or the line and column for a JSON syntax error. The live test modules
load their cases at import time and parametrize one test per case.

| Case model | Fields besides `id` |
| ---------- | ------------------- |
| `SynthesisCase` | `topic`; `findings` (at least 2, distinct claims), each a `finding`, a `literal_value` and an optional `expected_label`; `coverage_gaps` and `forbidden_values` (at least 1 each) |
| `WebSearchCase` | `topic` (up to `TOPIC_MAX_LENGTH`); `min_findings` (0 or more) |

| Dataset | Case `id` | What it holds |
| ------- | --------- | ------------- |
| synthesis | `conflicting-adoption-statistics` | Two conflicting adoption figures |
| synthesis | `minority-source-dissent` | One source far from three close ones |
| synthesis | `corroborating-sources-with-dissent` | Two sources with the same figure against a third |
| synthesis | `conflicting-market-forecasts` | Two conflicting forecasts and one unrelated finding with no expected label |
| web search | `solid-state-batteries` | At least 1 finding |
| web search | `small-modular-reactors` | At least 1 finding |
| web search | `niche-zero-findings-allowed` | A niche topic; zero findings allowed |

All synthesis inputs start as `unverified`, so an expected `contested` label requires the model to
relabel the finding.

### Synthesis grading (`synthesis_grading.py`)

`grade_response` takes the first `tool_use` block named `synthesis_result`; a missing block or a
non-object input fails the case. It then collects every reason from two groups:

- `markdown_report`: not blank; contains each `literal_value` (case-insensitive); contains none of
  `forbidden_values` (case-insensitive); lists each coverage gap case-sensitively under a
  `Coverage Gaps` heading.
- `annotated_findings`: a non-empty list whose items validate as `Finding`; each input claim is
  present with exactly the same text; every match carries the `expected_label` when one is set; no
  forbidden value in any item's `claim` or `evidence_excerpt`.

The raw output kept for the report is the stop reason and all content blocks as JSON.

### Web search grading (`web_search_grading.py`)

`evaluate` wraps `request_web_search` in `asyncio.wait_for` with the agent's timeout.
`grade_output` combines:

- A stop reason check: `max_tokens` and `pause_turn` mean the answer is incomplete.
- The output contract (`require_findings_json`): bare JSON object with a `findings` list of at least
  `min_findings` entries; each entry has all five prompted keys, validates as `Finding`, has a
  non-empty `source_url`, and a `publication_date` that is a real `YYYY-MM-DD` date or `unknown`.

If the text is not bare JSON but the agent's parser can read it (fenced or wrapped in prose), the
only contract reason is that it violates "Return ONLY the JSON object". A pass with an empty list
emits `ZeroFindingsWarning`.

### Outcomes and errors (`graders.py`, `reporting.py`)

A `GradeResult` is `passed`, `prompt_failure` or `infrastructure_failure`; a pass has no reasons and
a failure has at least one. `classify_error` turns timeouts, connection errors, 429, 408, 5xx and
authentication or permission errors into `infrastructure_failure`; any other error is re-raised. The
web search eval also prefixes the reason with the agent's failure type (such as `rate_limited`).

`report_result` records the outcome as the `eval_outcome` test property, which feeds the run summary,
and calls `pytest.fail` with the full description when the case did not pass. See
[reading failures](../../../../apps/api/evals/README.md#reading-failures).

## Data Flow

dataset JSON -> `load_cases` -> one live test per case -> `evaluate` -> `runner` (agent's request,
billed) -> raw response -> grader (or `classify_error`) -> `GradeResult` -> `report_result` -> pytest
result and run summary.

## Key Files

Paths are relative to `apps/api/` unless noted.

| File | Description |
| ---- | ----------- |
| `evals/conftest.py` | API key requirement, `eval` marker, infrastructure summary |
| `evals/runner.py` | Access to the agents' private members |
| `evals/graders.py` | Shared checks, `GradeResult`, error classification |
| `evals/synthesis_grading.py` | Synthesis case model and grading |
| `evals/web_search_grading.py` | Web search case model and grading |
| `evals/reporting.py` | Per-case failure report and run-level message |
| `evals/datasets.py` | Dataset loader and `EvalCase` base |
| `evals/datasets/synthesis.json`, `web_search.json` | The cases |
| `evals/test_synthesis_eval.py`, `test_web_search_eval.py` | Live, billed cases |
| `evals/README.md` | [Run guide](../../../../apps/api/evals/README.md): when to run, cost, coverage |
| `pyproject.toml` | Registers the `eval` marker |
| `Makefile` (repository root) | `eval` target |

## Edge Cases

Running and loading:

- What keeps evals out of normal runs is `testpaths`, not the marker. A pytest command that names
  `evals/` and has a key set runs the live, billed cases even without `-m eval`.
- An invalid or empty dataset fails during collection, before that module sends a request. An empty
  array is rejected because it would otherwise skip the parametrized test.
- Never add `__init__.py` to `evals/datasets/`; the package would shadow `datasets.py`.
- A rejected request (such as 400 or 404) or an unexpected exception raises. It records no outcome,
  so it is not listed in the infrastructure summary.

What the synthesis grader does not catch:

- A value only has to appear somewhere in the report; that it is quoted with its own source is not
  checked. Where two inputs share a value (`40%`), one occurrence satisfies both.
- Forbidden averages are matched as listed substrings, so another spelling of an average passes.
- Items are validated with the `Finding` model, which differs from the tool schema: an omitted
  `credibility_label` defaults to `unverified` (caught only when a different label is expected),
  and `source_url` or `document_name` is required. Extra valid findings are allowed.
- `stop_reason` is not checked directly; a truncated answer fails only if something checked is
  missing or malformed.
- The heading must be titled exactly `Coverage Gaps` (any case or level). Subsections count as part
  of it, and only the first such heading is read.

Where the web search eval is stricter than the product:

- Fenced or prose-wrapped JSON fails although the agent parses it.
- The graded text joins every text block of every turn, so any narration beside the JSON fails the
  bare JSON check.
- Empty text fails even when `min_findings` is 0, whereas `web_search.run` treats it as a successful
  result with no findings.

## Tests

The eval code has offline tests that need no API key or network. They run with `make test` and in CI;
CI also lints and type-checks `evals/`. The coverage gate measures only the application code under
`src/`.

```bash
uv --directory apps/api run pytest tests/test_eval_graders.py -v   # one file
make test                                                          # all backend and web tests
```

| Test file (`tests/`) | Covers |
| -------------------- | ------ |
| `test_eval_conftest.py` | Missing key error and marker placement |
| `test_eval_datasets.py` | Loader validation and errors |
| `test_eval_graders.py` | Shared checks, error classification, `GradeResult` |
| `test_eval_reporting.py` | Failure report and infrastructure summary |
| `test_eval_runner.py` | The runner sends the agents' own requests |
| `test_eval_synthesis_grading.py` | Synthesis grading and dataset expectations |
| `test_eval_web_search_grading.py` | Web search grading and dataset expectations |

Some of these tests pin prompts and datasets, so an edit can break `make test`: the web search
system prompt must still contain the quoted rule and key names the graders check, the synthesis tool
must require `markdown_report` and `annotated_findings`, the datasets must hold 4 synthesis and 3
web search cases, and every claim in `conflicting-adoption-statistics` and
`minority-source-dissent` must expect `contested`. Shared fixtures are in `tests/conftest.py`.

Related: [Overview](overview.md), [synthesis](../synthesis/technical.md#prompt-eval),
[web-search](../web-search/technical.md#prompt-eval), [Setup](../../project/setup.md#prompt-evals).
