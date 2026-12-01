"""I18N.26 ratchet: fail when the it,de integration failure count goes up.

Usage: python3 -I tools/itde_ratchet.py [JUNIT_XML] [BASELINE_FILE]

Counts failures plus errors in the junit xml written by the nightly job and compares them
with the checked-in baseline. Exit 0 when equal or lower (a lower count prints a hint to
lower the baseline), exit 1 when higher or when an input is missing or unreadable (fail closed).
Standard library only.
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

DEFAULT_JUNIT = Path("itde-junit.xml")
DEFAULT_BASELINE = Path("tests/i18n_itde_baseline.txt")


def read_baseline(path: Path) -> int:
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            value = int(line)
            if value < 0:
                raise ValueError(f"negative baseline in {path}")
            return value
    raise ValueError(f"no baseline number in {path}")


def count_problems(path: Path) -> tuple[int, int, int]:
    """Return (testcases, failures, errors) summed over every testcase in the junit xml."""
    root = ET.parse(path).getroot()  # noqa: S314 - our own CI artifact
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError(f"unexpected root <{root.tag}> in {path}")
    testcases = failures = errors = 0
    for case in root.iter("testcase"):
        testcases += 1
        if case.find("failure") is not None:
            failures += 1
        if case.find("error") is not None:
            errors += 1
    if testcases == 0:
        raise ValueError(f"no testcases in {path}")
    return testcases, failures, errors


def main(argv: list[str]) -> int:
    junit = Path(argv[1]) if len(argv) > 1 else DEFAULT_JUNIT
    baseline_path = Path(argv[2]) if len(argv) > 2 else DEFAULT_BASELINE
    try:
        baseline = read_baseline(baseline_path)
        testcases, failures, errors = count_problems(junit)
    except (OSError, ValueError, ET.ParseError) as exc:
        print(f"itde ratchet: cannot compare {junit}: {exc}; failing closed")
        return 1
    total = failures + errors
    print(
        f"itde ratchet: testcases={testcases} failed={failures} errors={errors} total={total} baseline={baseline}"
    )
    if total > baseline:
        print(f"itde ratchet: FAIL, {total - baseline} more than the baseline")
        return 1
    if total < baseline:
        print(f"itde ratchet: lower than the baseline; set {baseline_path} to {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
