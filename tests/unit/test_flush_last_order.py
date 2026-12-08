"""A test that truncates the database runs after every test that needs the seeded rows.

A `-k onboarding` run over all paths ran the e2e test (a live server) first; it flushed the
tables, and two vendor tests that need the rows the migrations seed (CMS home page, fitment
scheme, activation requirements) then failed ("The fitment scheme row is missing" in the log).
"""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest_plugins = ["pytester"]

ROOT = Path(__file__).resolve().parents[2]


def _item(name: str, *fixtures: str, transaction: bool = False) -> Any:
    marker = SimpleNamespace(kwargs={"transaction": transaction})
    return SimpleNamespace(
        name=name,
        fixturenames=list(fixtures),
        cls=None,
        get_closest_marker=lambda marker_name: marker if marker_name == "django_db" else None,
    )


def test_live_server_and_transactional_tests_run_after_the_ordinary_ones() -> None:
    from tests import _flush_last_plugin

    items = [
        _item("e2e", "live_server"),
        _item("plain_db", "db"),
        _item("migration", transaction=True),
        _item("unit"),
        _item("transactional_fixture", "transactional_db"),
        _item("another_db", "db"),
    ]
    _flush_last_plugin.flush_last(items)
    names = [item.name for item in items]
    assert names[:3] == ["plain_db", "unit", "another_db"]
    assert names[3:] == ["e2e", "migration", "transactional_fixture"]  # stable among themselves


@pytest.mark.parametrize("fixture", ["live_server", "transactional_db"])
def test_the_order_of_ordinary_tests_is_kept(fixture: str) -> None:
    from tests import _flush_last_plugin

    items = [_item("b", "db"), _item("flusher", fixture), _item("a", "db")]
    _flush_last_plugin.flush_last(items)
    assert [item.name for item in items] == ["b", "a", "flusher"]


# Autouse fixtures of the root conftest that need Django: the sample project overrides them.
_NEUTRALISED = (
    "_reproducible_factories",
    "_migration_tests_start_from_flushed_tables",
    "_no_language_leaks_between_tests",
    "_no_operator_setting_leaks_between_tests",
    "_no_footer_cache_leaks_between_tests",
    "_reset_breach_checker",
)


def _project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    """A tiny project with the real root conftest and the real flush-last plugin."""
    # The CI shards set MPMV_TEST_SHARD; the subprocess would inherit it and deselect the sample.
    monkeypatch.delenv("MPMV_TEST_SHARD", raising=False)
    pytester.makeconftest((ROOT / "conftest.py").read_text())
    (pytester.path / "tests").mkdir()
    (pytester.path / "tests" / "__init__.py").write_text("")
    (pytester.path / "tests" / "_flush_last_plugin.py").write_text(
        (ROOT / "tests" / "_flush_last_plugin.py").read_text()
    )
    unit = pytester.path / "tests" / "unit"
    unit.mkdir()
    (unit / "test_sample.py").write_text(
        "import pytest\n"
        "@pytest.fixture\n"
        "def transactional_db(): pass\n"
        + "".join(f"@pytest.fixture(autouse=True)\ndef {name}(): pass\n" for name in _NEUTRALISED)
        + "def test_flusher(transactional_db): pass\n"
        "def test_ordinary_a(): pass\n"
        "def test_ordinary_b(): pass\n"
    )


_ARGS = ("-p", "no:django", "-p", "no:cacheprovider", "-p", "no:xdist", "-v")


def test_the_real_hooks_put_the_flushing_test_last(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester, monkeypatch)
    result = pytester.runpytest_subprocess(*_ARGS)
    result.assert_outcomes(passed=3)
    names = [line.split("::")[1].split()[0] for line in result.outlines if "PASSED" in line]
    assert names == ["test_ordinary_a", "test_ordinary_b", "test_flusher"]


def test_the_suite_marker_is_still_set_before_the_marker_deselection(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester, monkeypatch)
    selected = pytester.runpytest_subprocess(*_ARGS, "-m", "unit")
    selected.assert_outcomes(passed=3)
    other = pytester.runpytest_subprocess(*_ARGS, "-m", "e2e")
    assert "3 deselected" in other.stdout.str()
