from __future__ import annotations

from pathlib import Path
from typing import Final
from unittest.mock import MagicMock

import pytest

from evals import conftest as eval_conftest

__all__: list[str] = []

_API_ROOT: Final = Path(__file__).parents[1]
_API_KEY_ENV: Final = "ANTHROPIC_API_KEY"
_DUMMY_API_KEY: Final = "dummy-key-never-sent"
_EVAL_MARKER: Final = "eval"


def _item(relative_path: str) -> MagicMock:
    item = MagicMock(spec=pytest.Item)
    item.path = _API_ROOT / relative_path
    return item


@pytest.mark.parametrize("api_key", [None, ""], ids=["unset", "empty"])
def test_pytest_configure_without_api_key_raises_usage_error_naming_it(
    api_key: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    if api_key is None:
        monkeypatch.delenv(_API_KEY_ENV, raising=False)
    else:
        monkeypatch.setenv(_API_KEY_ENV, api_key)

    # BaseException also traps pytest.skip, which would otherwise skip this test instead of
    # failing it.
    with pytest.raises(BaseException) as raised:
        eval_conftest.pytest_configure()

    assert raised.type is pytest.UsageError
    assert _API_KEY_ENV in str(raised.value)


def test_pytest_configure_with_api_key_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(_API_KEY_ENV, _DUMMY_API_KEY)

    eval_conftest.pytest_configure()


@pytest.mark.parametrize(
    "relative_path",
    ["evals/test_synthesis_eval.py", "evals/nested/test_deep_eval.py"],
)
def test_collection_modifyitems_item_under_evals_adds_eval_marker(relative_path: str) -> None:
    item = _item(relative_path)

    eval_conftest.pytest_collection_modifyitems([item])

    item.add_marker.assert_called_once_with(_EVAL_MARKER)


@pytest.mark.parametrize(
    "relative_path",
    [
        "tests/test_eval_conftest.py",
        "tests/evals/test_same_directory_name.py",
        "evals_extra/test_shared_name_prefix.py",
        "test_at_api_root.py",
    ],
)
def test_collection_modifyitems_item_outside_evals_adds_no_marker(relative_path: str) -> None:
    item = _item(relative_path)

    eval_conftest.pytest_collection_modifyitems([item])

    item.add_marker.assert_not_called()


def test_collection_modifyitems_mixed_session_marks_only_eval_items() -> None:
    unit_item = _item("tests/test_models.py")
    eval_item = _item("evals/test_web_search_eval.py")

    eval_conftest.pytest_collection_modifyitems([unit_item, eval_item])

    unit_item.add_marker.assert_not_called()
    eval_item.add_marker.assert_called_once_with(_EVAL_MARKER)


def test_collection_modifyitems_empty_session_leaves_items_empty() -> None:
    items: list[pytest.Item] = []

    eval_conftest.pytest_collection_modifyitems(items)

    assert items == []
