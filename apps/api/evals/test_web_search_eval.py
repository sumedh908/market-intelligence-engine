"""Live eval of the web search prompt: fixed topics searched with the real model (billed).

The grading lives in ``web_search_grading.py``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

import pytest

from evals.datasets import load_cases
from evals.reporting import report_result
from evals.web_search_grading import WEB_SEARCH_DATASET, WebSearchCase, evaluate

__all__: list[str] = []

_CASES: Final = load_cases(WEB_SEARCH_DATASET, WebSearchCase)


@pytest.mark.parametrize("case", _CASES, ids=[case.id for case in _CASES])
async def test_web_search_prompt_live(
    case: WebSearchCase, record_property: Callable[[str, object], None]
) -> None:
    report_result(await evaluate(case), record_property)
