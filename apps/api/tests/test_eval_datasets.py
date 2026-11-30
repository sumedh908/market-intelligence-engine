from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from evals import datasets
from evals.datasets import (
    DATASETS_DIR,
    DatasetError,
    EvalCase,
    NonBlankStr,
    load_case,
    load_cases,
)

__all__: list[str] = []


class _TopicCase(EvalCase):
    topic: str


def _write(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "cases.json"
    path.write_text(content, encoding="utf-8")
    return path


def test_load_cases_valid_file_returns_typed_cases_in_order(tmp_path: Path) -> None:
    path = _write(tmp_path, json.dumps([{"id": "b", "topic": "μ"}, {"id": "a", "topic": "x"}]))

    cases = load_cases(path, _TopicCase)

    assert cases == (_TopicCase(id="b", topic="μ"), _TopicCase(id="a", topic="x"))


@pytest.mark.parametrize("content", ["[]", "{}", '"cases"', "null"])
def test_load_cases_not_a_non_empty_array_raises_naming_file(tmp_path: Path, content: str) -> None:
    path = _write(tmp_path, content)

    with pytest.raises(DatasetError, match="non-empty JSON array") as raised:
        load_cases(path, _TopicCase)

    assert str(path) in str(raised.value)


def test_load_cases_syntax_error_raises_naming_file_and_position(tmp_path: Path) -> None:
    path = _write(tmp_path, '[\n  {"id": "a",}\n]')

    with pytest.raises(DatasetError, match="invalid JSON at line 2") as raised:
        load_cases(path, _TopicCase)

    assert str(path) in str(raised.value)


def test_load_cases_missing_file_raises_naming_file(tmp_path: Path) -> None:
    path = tmp_path / "absent.json"

    with pytest.raises(DatasetError, match="cannot read dataset file") as raised:
        load_cases(path, _TopicCase)

    assert str(path) in str(raised.value)


def test_load_cases_non_utf8_file_raises_dataset_error(tmp_path: Path) -> None:
    path = tmp_path / "cases.json"
    path.write_bytes(b"\xff\xfe\x00")

    with pytest.raises(DatasetError, match="cannot read dataset file"):
        load_cases(path, _TopicCase)


@pytest.mark.parametrize(
    ("bad_case", "label"),
    [
        ({"id": "bad"}, "case at index 1 (id 'bad')"),
        ({"id": "bad", "topic": 3}, "case at index 1 (id 'bad')"),
        ({"id": "bad", "topic": "x", "topci": "typo"}, "case at index 1 (id 'bad')"),
        ({"topic": "x"}, "case at index 1 is invalid"),
        ({"id": "  ", "topic": "x"}, "case at index 1 (id '  ')"),
        ("not an object", "case at index 1 is invalid"),
    ],
)
def test_load_cases_invalid_case_raises_naming_file_and_case(
    tmp_path: Path, bad_case: object, label: str
) -> None:
    path = _write(tmp_path, json.dumps([{"id": "good", "topic": "x"}, bad_case]))

    with pytest.raises(DatasetError) as raised:
        load_cases(path, _TopicCase)

    message = str(raised.value)
    assert str(path) in message
    assert label in message


def test_load_cases_duplicate_id_raises_naming_case(tmp_path: Path) -> None:
    case = {"id": "twin", "topic": "x"}
    path = _write(tmp_path, json.dumps([case, case]))

    with pytest.raises(DatasetError, match="index 1 repeats id 'twin'"):
        load_cases(path, _TopicCase)


def test_load_case_known_id_returns_that_case(tmp_path: Path) -> None:
    path = _write(tmp_path, json.dumps([{"id": "a", "topic": "x"}, {"id": "b", "topic": "y"}]))

    case = load_case(path, _TopicCase, "b")

    assert case == _TopicCase(id="b", topic="y")


def test_load_case_missing_id_raises_naming_file_and_id(tmp_path: Path) -> None:
    path = _write(tmp_path, json.dumps([{"id": "a", "topic": "x"}]))

    with pytest.raises(DatasetError) as raised:
        load_case(path, _TopicCase, "renamed")

    assert str(raised.value) == f"{path}: no case with id 'renamed'"


@pytest.mark.parametrize("value", ["", "  \n\t "])
def test_non_blank_str_blank_value_is_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(NonBlankStr).validate_python(value)


def test_datasets_import_resolves_to_module_not_data_directory() -> None:
    assert datasets.__file__ is not None
    assert Path(datasets.__file__).name == "datasets.py"
    assert not (DATASETS_DIR / "__init__.py").exists()
