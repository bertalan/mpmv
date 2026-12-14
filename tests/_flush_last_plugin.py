"""Run the tests that truncate the database after every other test (FIT.1).

A transactional test (transaction=True, a migration test, a live server) leaves the tables
empty: the rows the migrations seed (CMS home page, fitment scheme, activation requirements,
...) are gone for whoever runs next. pytest-django's own reorder cannot be relied on (a
`-k onboarding` run over all paths put the e2e test first and two vendor tests failed).

This is a separate plugin, not part of the root conftest's `pytest_collection_modifyitems`, on
purpose: `trylast` is needed to run after pytest's fixture `reorder_items`, but the conftest hook
adds the suite markers (`unit`, `integration`, ...) and must run before the `-m` deselection.
"""

from __future__ import annotations

import pytest


def flushes_database(item: pytest.Item) -> bool:
    """True for a test that truncates the database (transactional, live server)."""
    marker = item.get_closest_marker("django_db")
    if marker is not None and marker.kwargs.get("transaction"):
        return True
    cls = getattr(item, "cls", None)
    if cls is not None:
        from django.test import TestCase, TransactionTestCase

        if issubclass(cls, TransactionTestCase) and not issubclass(cls, TestCase):
            return True
    fixtures = getattr(item, "fixturenames", ())
    return "transactional_db" in fixtures or "live_server" in fixtures


def flush_last(items: list[pytest.Item]) -> None:
    """Stable sort: database-flushing tests after all the others."""
    items.sort(key=flushes_database)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    flush_last(items)
