"""Gate a release image on its Grype scan report (OPS.16).

A fixable critical or high finding fails the release unless `security/scan-exceptions.yml` lists
it. Every exception needs an id, a reason and an expiry date at most 90 days ahead; an expired
entry fails again, so the exception is reviewed instead of living forever. Findings with no fix
yet never block. The vulnerability database build date is printed so it lands in the job log.

Usage: python tools/image_scan_check.py SCAN_JSON [EXCEPTIONS_YML]   # exit 1 if the gate fails
"""

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

import yaml

DEFAULT = Path(__file__).resolve().parents[1] / "security" / "scan-exceptions.yml"
REQUIRED = ("id", "reason", "expires")
BLOCKING_SEVERITIES = frozenset({"critical", "high"})
MAX_DAYS = 90


class ExceptionsError(ValueError):
    pass


def load(path: Path) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ExceptionsError(f"{path}: top level must be a mapping with an `exceptions` key")
    entries = data.get("exceptions") or []
    if not isinstance(entries, list):
        raise ExceptionsError(f"{path}: `exceptions` must be a list")
    return entries


def validate(entries: list[dict[str, Any]], *, today: dt.date) -> None:
    for position, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ExceptionsError(f"entry {position}: must be a mapping with id, reason, expires")
        label = entry.get("id", "<no id>")
        if "id" in entry and not isinstance(entry["id"], str):
            raise ExceptionsError(f"entry {position}: id must be a string")
        for field in REQUIRED:
            value = entry.get(field)
            if value is None or (isinstance(value, str) and not value.strip()):
                raise ExceptionsError(f"{label}: missing {field}")
        expires = entry["expires"]
        if not isinstance(expires, dt.date) or isinstance(expires, dt.datetime):
            raise ExceptionsError(f"{label}: expires must be a date (YYYY-MM-DD)")
        if expires <= today:
            raise ExceptionsError(f"{label}: expired on {expires}; review it again")
        if (expires - today).days > MAX_DAYS:
            raise ExceptionsError(f"{label}: expires more than {MAX_DAYS} days ahead")


def blocking(report: dict[str, Any], entries: list[dict[str, Any]]) -> list[dict[str, str]]:
    listed = {entry["id"] for entry in entries}
    found: list[dict[str, str]] = []
    for match in report.get("matches", []):
        vulnerability = match.get("vulnerability", {})
        if str(vulnerability.get("severity", "")).lower() not in BLOCKING_SEVERITIES:
            continue
        if vulnerability.get("fix", {}).get("state") != "fixed":
            continue
        if vulnerability.get("id") in listed:
            continue
        artifact = match.get("artifact", {})
        found.append(
            {
                "id": str(vulnerability.get("id")),
                "severity": str(vulnerability.get("severity")),
                "package": f"{artifact.get('name')} {artifact.get('version')}",
            }
        )
    return found


def database_date(report: dict[str, Any]) -> str:
    db = report.get("descriptor", {}).get("db", {})
    built = db.get("status", {}).get("built") or db.get("built")
    return str(built) if built else "unknown"


def main(argv: list[str], *, today: dt.date | None = None) -> int:
    if len(argv) not in (2, 3):
        print(__doc__)
        return 1
    today = today or dt.datetime.now(dt.UTC).date()
    try:
        entries = load(Path(argv[2]) if len(argv) == 3 else DEFAULT)
        validate(entries, today=today)
    except (ExceptionsError, yaml.YAMLError) as error:
        print(f"scan exceptions invalid: {error}", file=sys.stderr)
        return 1
    report = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    print(f"vulnerability database built: {database_date(report)}")
    print(f"exceptions in force: {len(entries)}")
    found = blocking(report, entries)
    for item in found:
        print(f"BLOCKING {item['severity']} {item['id']} in {item['package']}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
