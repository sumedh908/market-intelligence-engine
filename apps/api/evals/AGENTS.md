# evals

Live prompt evals that call the real Anthropic API. They are billed and non-deterministic, so
they stay out of `make test`, its coverage gate and CI. Ask before running them. `README.md`
covers when to run, cost and reading failures.

## Local conventions

- Unlike `tests/`, evals do not mock the Anthropic SDK.
- Every test here is a live, billed case; put offline grader tests in `../tests/test_eval_*.py`.
- Never skip an eval because the key is missing; the run must fail.
- No per-test `eval` marker is needed; `conftest.py` applies it.
- Keep `evals` out of `testpaths` in `pyproject.toml`.
- Never add an `__init__.py` to `datasets/`; it would shadow `datasets.py`.
- Access private agent members only through `runner.py`.
- Rejected requests (400, 404) are raised, never reported as infrastructure failures.

## Running

From the repository root:

```bash
uv --directory apps/api run pytest evals/ -m eval                    # all evals (make eval)
uv --directory apps/api run pytest evals/ -m eval -k "<expression>"  # make eval K="<expression>"
```

A run that collects nothing exits non-zero (pytest exit code 5). Lint and mypy cover this
directory.
