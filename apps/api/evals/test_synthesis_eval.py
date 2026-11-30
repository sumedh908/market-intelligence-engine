"""Live eval of the synthesis prompt: fixed findings sent to the real model (billed).

The grading lives in ``synthesis_grading.py``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

import pytest

from evals.datasets import load_cases
from evals.reporting import report_result
from evals.synthesis_grading import SYNTHESIS_DATASET, SynthesisCase, evaluate

__all__: list[str] = []

_CASES: Final = load_cases(SYNTHESIS_DATASET, SynthesisCase)


@pytest.mark.parametrize("case", _CASES, ids=[case.id for case in _CASES])
async def test_synthesis_live_case_passes(
    case: SynthesisCase, record_property: Callable[[str, object], None]
) -> None:
    report_result(await evaluate(case), record_property)
