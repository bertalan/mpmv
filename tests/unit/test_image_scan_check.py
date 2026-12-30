"""Release image scan gate (OPS.16 slice 1): the checker and its expiring exceptions file."""

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]

_spec = importlib.util.spec_from_file_location(
    "image_scan_check", ROOT / "tools" / "image_scan_check.py"
)
assert _spec is not None
assert _spec.loader is not None
check = importlib.util.module_from_spec(_spec)
sys.modules["image_scan_check"] = check
_spec.loader.exec_module(check)

TODAY = dt.date(2026, 12, 11)


def entry(**overrides: Any) -> dict[str, Any]:
    base = {
        "id": "CVE-2099-0001",
        "reason": "No exploit path in our image",
        "expires": dt.date(2027, 1, 15),
    }
    base.update(overrides)
    return base


def match(vuln_id: str, severity: str, fix_state: str = "fixed") -> dict[str, Any]:
    return {
        "vulnerability": {
            "id": vuln_id,
            "severity": severity,
            "fix": {"state": fix_state, "versions": ["1.2.3"] if fix_state == "fixed" else []},
        },
        "artifact": {"name": "libexample", "version": "1.0.0"},
    }


def report(*matches: dict[str, Any]) -> dict[str, Any]:
    return {
        "matches": list(matches),
        "descriptor": {"db": {"status": {"built": "2026-12-10T01:00:00Z"}}},
    }


@pytest.mark.parametrize("missing", ["id", "reason", "expires"])
def test_entry_needs_id_reason_and_expiry(missing: str) -> None:
    broken = entry()
    del broken[missing]
    with pytest.raises(check.ExceptionsError, match=missing):
        check.validate([broken], today=TODAY)


def test_blank_reason_is_rejected() -> None:
    with pytest.raises(check.ExceptionsError, match="reason"):
        check.validate([entry(reason="  ")], today=TODAY)


def test_expiry_must_be_a_date() -> None:
    with pytest.raises(check.ExceptionsError, match="expires"):
        check.validate([entry(expires="soon")], today=TODAY)


def test_expired_entry_fails() -> None:
    with pytest.raises(check.ExceptionsError, match="expired"):
        check.validate([entry(expires=dt.date(2026, 12, 11))], today=TODAY)


def test_expiry_too_far_ahead_fails() -> None:
    with pytest.raises(check.ExceptionsError, match="days ahead"):
        check.validate([entry(expires=dt.date(2027, 6, 1))], today=TODAY)


def test_valid_entry_passes() -> None:
    check.validate([entry()], today=TODAY)


def test_fixable_critical_not_listed_fails() -> None:
    blocked = check.blocking(report(match("CVE-2099-0002", "Critical")), [])
    assert [b["id"] for b in blocked] == ["CVE-2099-0002"]


def test_fixable_high_not_listed_fails() -> None:
    assert check.blocking(report(match("CVE-2099-0003", "High")), [])


def test_unfixable_finding_passes() -> None:
    assert not check.blocking(report(match("CVE-2099-0004", "Critical", "not-fixed")), [])


def test_lower_severity_passes() -> None:
    assert not check.blocking(report(match("CVE-2099-0005", "Medium")), [])


def test_listed_finding_passes() -> None:
    assert not check.blocking(report(match("CVE-2099-0001", "Critical")), [entry()])


def test_database_date_is_reported() -> None:
    assert check.database_date(report()) == "2026-12-10T01:00:00Z"
    assert check.database_date({"matches": []}) == "unknown"


def test_main_fails_on_expired_exception_file(tmp_path: Path) -> None:
    exceptions = tmp_path / "ex.yml"
    exceptions.write_text(
        "exceptions:\n  - id: CVE-2099-0001\n    reason: r\n    expires: 2020-01-01\n"
    )
    scan = tmp_path / "scan.json"
    scan.write_text(json.dumps(report()))
    assert check.main(["x", str(scan), str(exceptions)], today=TODAY) == 1


def test_main_passes_and_fails(tmp_path: Path) -> None:
    exceptions = tmp_path / "ex.yml"
    exceptions.write_text("exceptions: []\n")
    scan = tmp_path / "scan.json"
    scan.write_text(json.dumps(report()))
    assert check.main(["x", str(scan), str(exceptions)], today=TODAY) == 0
    scan.write_text(json.dumps(report(match("CVE-2099-0002", "Critical"))))
    assert check.main(["x", str(scan), str(exceptions)], today=TODAY) == 1


def test_committed_exceptions_file_is_valid() -> None:
    entries = check.load(ROOT / "security" / "scan-exceptions.yml")
    check.validate(entries, today=dt.date.today())


def test_codeowners_covers_the_exceptions_file() -> None:
    lines = (ROOT / ".github" / "CODEOWNERS").read_text().splitlines()
    assert any(line.startswith("/security/scan-exceptions.yml ") for line in lines)


def test_release_workflow_scans_with_pinned_action_and_runs_the_checker() -> None:
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert "anchore/scan-action@" in text
    assert "tools/image_scan_check.py" in text


@pytest.mark.parametrize(
    "content",
    [
        "exceptions:\n  - just a string\n",
        "exceptions:\n  - id: [CVE-2099-0001]\n    reason: r\n    expires: 2027-01-15\n",
        "- id: CVE-2099-0001\n",
        "exceptions: not a list\n",
    ],
)
def test_malformed_exceptions_fail_with_a_clear_error(
    tmp_path: Path, content: str, capsys: pytest.CaptureFixture[str]
) -> None:
    exceptions = tmp_path / "ex.yml"
    exceptions.write_text(content)
    scan = tmp_path / "scan.json"
    scan.write_text(json.dumps(report()))
    assert check.main(["x", str(scan), str(exceptions)], today=TODAY) == 1
    assert "scan exceptions invalid" in capsys.readouterr().err
