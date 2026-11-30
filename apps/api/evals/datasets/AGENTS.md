# datasets

JSON case files for the live prompt evals in the parent `evals/` directory. `synthesis.json`
is graded by `../synthesis_grading.py` and `web_search.json` by `../web_search_grading.py`.

## Local conventions

- Each file is a non-empty JSON array of cases with unique `id` values, loaded by `load_cases` in
  `../datasets.py`. Unknown fields are rejected.
- Each eval declares its case fields in an `EvalCase` subclass.
- Text fields must be non-blank, and the claims within a synthesis case must be distinct.
- In web search cases, `min_findings: 0` allows an empty answer.
- Never add an `__init__.py` here; the package would shadow `../datasets.py`.
- Every live case is a billed API call, so keep the case lists short.

## Test location

The loader is tested in `apps/api/tests/test_eval_datasets.py`; case counts and conflict labels in
`test_eval_synthesis_grading.py` and `test_eval_web_search_grading.py`. After editing a case
file, run these offline tests from the repository root:

```bash
uv --directory apps/api run pytest tests/test_eval_datasets.py tests/test_eval_synthesis_grading.py tests/test_eval_web_search_grading.py
```
