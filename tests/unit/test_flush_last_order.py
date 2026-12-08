"""A test that truncates the database runs after every test that needs the seeded rows.

A `-k onboarding` run over all paths ran the e2e test (a live server) first; it flushed the
tables, and two vendor tests that need the rows the migrations seed (CMS home page, fitment
scheme, activation requirements) then failed ("The fitment scheme row is missing" in the log).
"""

import ast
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


def _autouse_fixtures(conftest: Path) -> tuple[str, ...]:
    """Every `@pytest.fixture(autouse=True)` of the root conftest, read from its source.

    Most need Django, which the sample project does not load, so the sample overrides them all
    with empty fixtures. Reading the names keeps a renamed or new autouse fixture from breaking
    this test (ARC.40 renamed one).
    """
    names = []
    for node in ast.walk(ast.parse(conftest.read_text())):
        if not isinstance(node, ast.FunctionDef):
            continue
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Call) and any(
                keyword.arg == "autouse"
                and isinstance(keyword.value, ast.Constant)
                and keyword.value.value is True
                for keyword in decorator.keywords
            ):
                names.append(node.name)
    return tuple(names)


_NEUTRALISED = _autouse_fixtures(ROOT / "conftest.py")


def test_the_root_conftest_autouse_fixtures_are_found() -> None:
    assert "_reproducible_factories" in _NEUTRALISED
    assert "_no_cache_leaks_between_tests" in _NEUTRALISED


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
