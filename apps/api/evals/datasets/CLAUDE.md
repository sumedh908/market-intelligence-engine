# datasets

## Purpose

JSON case files for the live prompt evals in the parent `evals/` directory.

## Key files

| File | Role |
|------|------|
| `synthesis.json` | 4 cases of fixed findings, gaps and forbidden values; case model in `../synthesis_grading.py` |
| `web_search.json` | 3 fixed topics; case model in `../web_search_grading.py`; `min_findings: 0` allows an empty answer |

## Local conventions

- Each file is a non-empty JSON array of cases with unique `id` values, loaded by `load_cases` in
  `../datasets.py`. Unknown fields are rejected.
- Each eval declares its case fields in an `EvalCase` subclass.
- Never add an `__init__.py` here; the package would shadow `../datasets.py`.
- Every live case is a billed API call, so keep the case lists short.
- Text fields must be non-blank, and the claims within a synthesis case must be distinct.

## Test location

The loader is tested in `apps/api/tests/test_eval_datasets.py`; case counts and conflict labels in
`test_eval_synthesis_grading.py` and `test_eval_web_search_grading.py`. The cases run with `make eval`.
