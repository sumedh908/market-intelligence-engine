# evals

## Purpose

Live prompt evals that call the real Anthropic API. They are billed and non-deterministic, so they
stay out of `make test` and its coverage gate.

## Key files

| File | Role |
|------|------|
| `conftest.py` | Fails the run when `ANTHROPIC_API_KEY` is missing; adds the `eval` marker; prints the run-level infrastructure message |
| `runner.py` | The only module that uses private members of the agents |
| `graders.py` | Deterministic checks, `GradeResult` and error classification |
| `synthesis_grading.py` | Synthesis case model and grading |
| `web_search_grading.py` | Web search case model and grading |
| `reporting.py` | Failure report of a case and run-level infrastructure summary |
| `datasets.py` | Loads and validates the JSON case files |
| `test_synthesis_eval.py` | Live synthesis cases only |
| `test_web_search_eval.py` | Live web search cases only |
| `README.md` | How and when to run, cost, coverage limits, reading failures |

## Local conventions

- Unlike `tests/`, evals do not mock the Anthropic SDK.
- Never skip an eval because the key is missing; the run must fail.
- No per-test `eval` marker is needed; `conftest.py` applies it.
- Keep `evals` out of `testpaths` in `pyproject.toml`.
- Never add an `__init__.py` to `datasets/`; it would shadow `datasets.py`.
- Every test here is a live, billed case; put offline tests in `../tests/test_eval_*.py`.
- Access private agent members only through `runner.py`.
- Rejected requests (400, 404) are raised, never reported as infrastructure failures.

## Running

From the repository root:

```bash
make eval                      # all evals
make eval K="<expression>"     # pytest -k selection
```

A run that collects nothing exits non-zero (pytest exit code 5).

`make lint` and `make typecheck` cover this directory. Its tests are
`apps/api/tests/test_eval_*.py`, run by `make test` without an API key or network access.
