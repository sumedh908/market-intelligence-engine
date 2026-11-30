# Prompt evals

Live checks that the two LLM prompts still get the output they ask for: the `_SYSTEM_PROMPT` in
`agents/synthesis.py` and in `agents/web_search.py` (both under
`apps/api/src/market_intelligence/`). The evals call the real Anthropic API, so **every run
costs money** and results can differ between runs.

Evals are separate from the test suite. `make test`, the coverage gate and CI never run them, and
`make test` needs no API key.

## When to run

Run them by hand before merging a change to:

- either system prompt, or the synthesis tool schema
- the pinned model (`MODEL` in `settings.py`)
- how either agent builds or sends its model request
- the eval datasets or graders

## Run

Run these commands from the repository root.

1. Install the dependencies: `make install`, or `uv --directory apps/api sync --locked`.
2. Set the API key:

   ```bash
   export ANTHROPIC_API_KEY=your-anthropic-api-key
   ```

   On PowerShell use `$env:ANTHROPIC_API_KEY = "your-anthropic-api-key"`. The evals do not load
   `.env` files.

3. Run the evals:

   ```bash
   make eval
   ```

   Without GNU make:

   ```bash
   uv --directory apps/api run pytest evals/ -m eval
   ```

Everything in this directory's test files is a live, billed case. The tests of the graders send
no request; they live in `apps/api/tests/` and run with `make test`. A missing or empty key aborts
an eval run with a message naming `ANTHROPIC_API_KEY`; the evals are never skipped.

### Select cases

`K=<expression>` is passed to pytest `-k` (without make, append `-k "<expression>"`).

| Command | Runs |
| --- | --- |
| `make eval` | Every case |
| `make eval K=synthesis` | The synthesis cases |
| `make eval K=web_search` | The web search cases |
| `make eval K=solid-state-batteries` | One case, by its dataset `id` |

A selection that matches nothing fails with pytest exit code 5.

## Cost

The datasets hold 4 synthesis cases and 3 web search cases, so a full run has 7 live cases.

| Live case | API calls per case | Output limit per call |
| --- | --- | --- |
| Synthesis | 1 | 8192 tokens |
| Web search | 1, plus up to 2 continuations of a paused turn (3 calls); each call can use up to 5 web searches | 4096 tokens |

Each call is tried at most twice: the agents' retry policy repeats it once after a rate limit,
5xx or connection error. The worst case for a full run is therefore 26 request attempts. Token
use and cost are not reported; check them in the Anthropic console. Use `K` to run only what
your change affects, and keep the datasets small.

## What is checked

Graders are deterministic Python assertions (no LLM judge). They read the model's raw output,
before the agents repair it.

**Synthesis** (fixed findings, graded on the `tool_use` input):

- the `synthesis_result` tool is called with an object
- `markdown_report` is not blank and contains each input value literally, such as `34%`
- none of the case's `forbidden_values` (averages of conflicting figures) appears in the report
  or in an annotated claim or excerpt
- each supplied coverage gap appears verbatim under a heading titled `Coverage Gaps`
- `annotated_findings` is a non-empty list of valid findings
- every input finding is kept: an annotated finding has exactly the same `claim` text, so a
  reworded or merged claim counts as dropped
- an annotated finding matching an input with an `expected_label` carries that label (`contested`
  for every conflicting claim in the datasets)

**Web search** (live searches on fixed topics, structure only):

- the response is complete (`stop_reason` is not `max_tokens` or `pause_turn`)
- the text is a bare JSON object with a `findings` list; fences or surrounding prose fail even
  though the agent's parser accepts them
- there are at least `min_findings` findings
- each finding has all five prompted keys, a `source_url`, a valid credibility label and a
  `publication_date` of `YYYY-MM-DD` or `unknown`

A case that allows zero findings and returns none passes with a `ZeroFindingsWarning` in the
pytest warnings summary.

Each case is limited to the agents' own timeout, `SUBAGENT_TIMEOUT_SECONDS` (default 60).

## What is not covered

- Whether web search findings are true, or whether their URLs resolve or support the claim.
- Credibility labels, except those of synthesis findings with an `expected_label` in the dataset.
- Report quality, wording and any section other than `Coverage Gaps`.
- Agent code around the prompts: `run()`, output repair, fallbacks, failure results and the
  coordinator. The mocked tests in `apps/api/tests/` cover code paths.
- `agents/academic.py`, which makes no LLM calls.
- Comparison between models, and token or cost reporting.

## Reading failures

A failed case prints its outcome, every reason and, when the model answered, the raw model output
in full: the stop reason plus the content blocks (synthesis) or the response text (web search).

| Prefix | Meaning | What to do |
| --- | --- | --- |
| `prompt_failure` | The model answered, but broke a rule above. | Read the reasons and the output. Rerun the case to separate noise from a regression. |
| `infrastructure_failure` | There was no answer to grade: a timeout, a connection error, a rate limit (429), a server error (5xx or 408) or an authentication or permission error (401, 403). | Fix the cause and rerun; it says nothing about the prompt. |

A run with any infrastructure failure exits non-zero and ends with an `INFRASTRUCTURE FAILURE`
section that names the affected cases.

A rejected request, such as `BadRequestError` (400) or `NotFoundError` (404), is **not** an
infrastructure failure. The exception is raised and needs a code fix: check the request, the tool
schema and the model name. Any other exception is a bug in the code or the eval and is raised
too. Each case runs once, there is no pass-rate threshold, and any failure makes the run exit
non-zero.

No live baseline had been recorded when this page was written. Likely first failures:

| Symptom | Likely cause |
| --- | --- |
| `violates "Return ONLY the JSON object"` | The web search model added prose or a code fence around its JSON. |
| `missing section: 'Coverage Gaps'` or `is missing verbatim text` | The synthesis report used another heading, or reworded a gap. |
| `dropped the claim` | The synthesis model reworded or merged an input claim. |
| `TimeoutError` | The call exceeded `SUBAGENT_TIMEOUT_SECONDS`. Raise it for the run, for example `SUBAGENT_TIMEOUT_SECONDS=180 make eval K=web_search` (PowerShell: set `$env:SUBAGENT_TIMEOUT_SECONDS` first). |

## Maintaining

| Path | Role |
| --- | --- |
| `conftest.py` | Requires the API key, adds the `eval` marker, writes the infrastructure summary |
| `runner.py` | The only module that uses private members of the agents |
| `graders.py` | Shared checks, results and error classification |
| `synthesis_grading.py`, `web_search_grading.py` | Case models and grading for each prompt |
| `reporting.py` | Failure report of a case and the run-level infrastructure message |
| `datasets.py` | Loads and validates the case files |
| `datasets/synthesis.json`, `datasets/web_search.json` | The cases |
| `test_synthesis_eval.py`, `test_web_search_eval.py` | The live cases only |

- A dataset is a non-empty JSON array of cases with unique `id` values; unknown fields and blank
  text are rejected. Synthesis cases take `topic`, `findings` (at least two with distinct claims,
  each with `finding`, `literal_value` and an optional `expected_label`), `coverage_gaps` and
  `forbidden_values`. Web search cases take `topic` and `min_findings`.
- The tests in `apps/api/tests/` expect 4 synthesis cases, 3 web search cases, and every claim of
  `conflicting-adoption-statistics` and `minority-source-dissent` to be labelled `contested`.
- Renaming a private agent member breaks only `runner.py`; `make typecheck` covers this
  directory.
- `make lint`, `make typecheck` and the CI backend job check this directory. Its tests are
  `apps/api/tests/test_eval_*.py`; they run with `make test` and CI, without an API key or
  network access.
