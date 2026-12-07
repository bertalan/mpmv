"""A test that truncates the database runs after every test that needs the seeded rows.

A `-k onboarding` run over all paths ran the e2e test (a live server) first; it flushed the
tables, and two vendor tests that need the rows the migrations seed (CMS home page, fitment
scheme, activation requirements) then failed ("The fitment scheme row is missing" in the log).
"""

from types import SimpleNamespace
from typing import Any

import pytest


def _item(name: str, *fixtures: str, transaction: bool = False) -> Any:
    marker = SimpleNamespace(kwargs={"transaction": transaction})
    return SimpleNamespace(
        name=name,
        fixturenames=list(fixtures),
        cls=None,
        get_closest_marker=lambda marker_name: marker if marker_name == "django_db" else None,
    )


def test_live_server_and_transactional_tests_run_after_the_ordinary_ones() -> None:
    import conftest

    items = [
        _item("e2e", "live_server"),
        _item("plain_db", "db"),
        _item("migration", transaction=True),
        _item("unit"),
        _item("transactional_fixture", "transactional_db"),
        _item("another_db", "db"),
    ]
    conftest._flush_last(items)
    names = [item.name for item in items]
    assert names[:3] == ["plain_db", "unit", "another_db"]
    assert names[3:] == ["e2e", "migration", "transactional_fixture"]  # stable among themselves


@pytest.mark.parametrize("fixture", ["live_server", "transactional_db"])
def test_the_order_of_ordinary_tests_is_kept(fixture: str) -> None:
    import conftest

    items = [_item("b", "db"), _item("flusher", fixture), _item("a", "db")]
    conftest._flush_last(items)
    assert [item.name for item in items] == ["b", "a", "flusher"]
