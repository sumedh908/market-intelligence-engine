"""Loader for the JSON case files in ``evals/datasets/``.

A dataset file is a UTF-8 JSON array of case objects. Each case has a unique ``id`` plus the
fields of the :class:`EvalCase` subclass it is loaded as; unknown fields are rejected.

The ``datasets/`` data directory shares this module's name. Never add an ``__init__.py`` to it,
or that package would shadow this module.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

__all__ = [
    "DATASETS_DIR",
    "DatasetError",
    "EvalCase",
    "NonBlankStr",
    "load_case",
    "load_cases",
]

DATASETS_DIR: Final = Path(__file__).parent / "datasets"

_ID_KEY: Final = "id"

# A string holding at least one non-whitespace character; the type of every text case field.
NonBlankStr = Annotated[str, Field(pattern=r"\S")]


class DatasetError(Exception):
    """A dataset file is unreadable, malformed or lacks a requested case; the message names it."""


class EvalCase(BaseModel):
    """One eval case. Subclass it to declare the other fields of a dataset."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: NonBlankStr


def _read_case_list(path: Path) -> list[object]:
    """Read ``path`` and return its non-empty top-level JSON array."""
    try:
        document: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as err:
        raise DatasetError(f"{path}: cannot read dataset file: {err}") from err
    except json.JSONDecodeError as err:
        position = f"line {err.lineno}, column {err.colno}"
        raise DatasetError(f"{path}: invalid JSON at {position}: {err.msg}") from err
    # An empty array would make a parametrized eval skip instead of fail.
    if not isinstance(document, list) or not document:
        raise DatasetError(f"{path}: expected a non-empty JSON array of cases")
    return document


def _case_label(index: int, raw_case: object) -> str:
    """Name a case by its zero-based position and, when it has a string one, its id."""
    case_id = raw_case.get(_ID_KEY) if isinstance(raw_case, dict) else None
    suffix = f" (id {case_id!r})" if isinstance(case_id, str) else ""
    return f"case at index {index}{suffix}"


def _parse_case[CaseT: EvalCase](
    path: Path, index: int, raw_case: object, case_type: type[CaseT]
) -> CaseT:
    """Validate one raw case, naming the file and the case on failure."""
    try:
        return case_type.model_validate(raw_case)
    except ValidationError as err:
        label = _case_label(index, raw_case)
        raise DatasetError(f"{path}: {label} is invalid: {err}") from err


def _require_unique_ids(path: Path, cases: Sequence[EvalCase]) -> None:
    """Reject a repeated id, which would make a failing case ambiguous."""
    seen: set[str] = set()
    for index, case in enumerate(cases):
        if case.id in seen:
            raise DatasetError(f"{path}: case at index {index} repeats id {case.id!r}")
        seen.add(case.id)


def load_cases[CaseT: EvalCase](path: Path, case_type: type[CaseT]) -> tuple[CaseT, ...]:
    """Load and validate every case in a dataset file.

    Example:
        ``load_cases(DATASETS_DIR / "synthesis.json", SynthesisCase)``

    Args:
        path: The JSON dataset file.
        case_type: ``EvalCase`` subclass that each array item is validated against.

    Returns:
        The cases in file order; never empty.

    Raises:
        DatasetError: If the file cannot be read, is not valid JSON or a non-empty array, or
            holds an invalid case or a duplicate id. The message names the file, plus the
            offending case or, for a JSON syntax error, its line and column.
    """
    cases = tuple(
        _parse_case(path, index, raw_case, case_type)
        for index, raw_case in enumerate(_read_case_list(path))
    )
    _require_unique_ids(path, cases)
    return cases


def load_case[CaseT: EvalCase](path: Path, case_type: type[CaseT], case_id: str) -> CaseT:
    """Load a dataset file and return the case with one id.

    Args:
        path: The JSON dataset file.
        case_type: ``EvalCase`` subclass that each array item is validated against.
        case_id: The ``id`` of the wanted case.

    Returns:
        The matching case.

    Raises:
        DatasetError: As for :func:`load_cases`, or if no case has ``case_id``. The message names
            the file and the missing id.
    """
    found = next((case for case in load_cases(path, case_type) if case.id == case_id), None)
    if found is None:
        raise DatasetError(f"{path}: no case with id {case_id!r}")
    return found
