"""I18N.26: the it,de failure ratchet tool."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "itde_ratchet", Path(__file__).resolve().parents[2] / "tools" / "itde_ratchet.py"
)
assert _SPEC is not None
assert _SPEC.loader is not None
ratchet = importlib.util.module_from_spec(_SPEC)
sys.modules["itde_ratchet"] = ratchet
_SPEC.loader.exec_module(ratchet)


def _junit(path: Path, failures: int, errors: int, passed: int = 2) -> Path:
    cases = [f'<testcase classname="a" name="ok{i}"/>' for i in range(passed)]
    cases += [
        f'<testcase classname="a" name="f{i}"><failure message="x"/></testcase>'
        for i in range(failures)
    ]
    cases += [
        f'<testcase classname="a" name="e{i}"><error message="x"/></testcase>'
        for i in range(errors)
    ]
    body = "".join(cases)
    path.write_text(f'<testsuites><testsuite name="pytest">{body}</testsuite></testsuites>')
    return path


def _baseline(path: Path, n: int) -> Path:
    path.write_text(f"# comment\n\n{n}\n")
    return path


def _run(junit: Path, baseline: Path) -> int:
    return int(ratchet.main(["x", str(junit), str(baseline)]))


def test_equal_passes(tmp_path: Path) -> None:
    assert _run(_junit(tmp_path / "j.xml", 3, 2), _baseline(tmp_path / "b.txt", 5)) == 0


def test_up_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(_junit(tmp_path / "j.xml", 4, 2), _baseline(tmp_path / "b.txt", 5)) == 1
    assert "total=6 baseline=5" in capsys.readouterr().out


def test_down_passes_with_hint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(_junit(tmp_path / "j.xml", 1, 1), _baseline(tmp_path / "b.txt", 5)) == 0
    assert "to 2" in capsys.readouterr().out


def test_missing_junit_fails_closed(tmp_path: Path) -> None:
    assert _run(tmp_path / "nope.xml", _baseline(tmp_path / "b.txt", 5)) == 1


def test_missing_baseline_fails_closed(tmp_path: Path) -> None:
    assert _run(_junit(tmp_path / "j.xml", 0, 0), tmp_path / "nope.txt") == 1


def test_garbage_junit_fails_closed(tmp_path: Path) -> None:
    bad = tmp_path / "j.xml"
    bad.write_text("not xml")
    assert _run(bad, _baseline(tmp_path / "b.txt", 5)) == 1


def test_committed_baseline_is_readable() -> None:
    root = Path(__file__).resolve().parents[2]
    assert ratchet.read_baseline(root / "tests" / "i18n_itde_baseline.txt") > 0


def test_zero_testcases_fails_closed(tmp_path: Path) -> None:
    empty = tmp_path / "j.xml"
    empty.write_text("<testsuites/>")
    assert _run(empty, _baseline(tmp_path / "b.txt", 5)) == 1


def test_nested_and_several_suites_are_summed(tmp_path: Path) -> None:
    junit = tmp_path / "j.xml"
    junit.write_text(
        "<testsuites>"
        '<testsuite name="a"><testsuite name="inner">'
        '<testcase name="x"><failure message="x"/></testcase></testsuite></testsuite>'
        '<testsuite name="b"><testcase name="y"><failure message="x"/></testcase>'
        '<testcase name="z"><error message="x"/></testcase></testsuite>'
        "</testsuites>"
    )
    assert _run(junit, _baseline(tmp_path / "b.txt", 2)) == 1
    assert _run(junit, _baseline(tmp_path / "b2.txt", 3)) == 0


def test_errors_alone_count(tmp_path: Path) -> None:
    assert _run(_junit(tmp_path / "j.xml", 0, 6), _baseline(tmp_path / "b.txt", 5)) == 1


def test_skipped_is_not_counted(tmp_path: Path) -> None:
    junit = tmp_path / "j.xml"
    junit.write_text(
        '<testsuite><testcase name="a"><skipped message="x"/></testcase>'
        '<testcase name="b"/></testsuite>'
    )
    assert _run(junit, _baseline(tmp_path / "b.txt", 0)) == 0


def test_baseline_without_number_fails_closed(tmp_path: Path) -> None:
    base = tmp_path / "b.txt"
    base.write_text("# only a comment\n")
    assert _run(_junit(tmp_path / "j.xml", 0, 0), base) == 1


def test_baseline_with_trailing_comment_fails_closed(tmp_path: Path) -> None:
    base = tmp_path / "b.txt"
    base.write_text("554 # x\n")
    assert _run(_junit(tmp_path / "j.xml", 0, 0), base) == 1


def test_negative_baseline_fails_closed(tmp_path: Path) -> None:
    assert _run(_junit(tmp_path / "j.xml", 0, 0), _baseline(tmp_path / "b.txt", -1)) == 1
