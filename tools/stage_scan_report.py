"""SEC.5: read the ZAP and nuclei reports of a STAGE scan without leaking the target.

Called by deploy/ci/stage-scan.sh. The reports name the scanned server, so this module prints
only what is safe in a public log: ZAP plugin id, risk and alert name; nuclei template id and
severity; counts; and, for a failed nuclei run, a coarse error class taken from its log. URLs,
evidence, parameters and raw scanner output are never printed.

    python3 -I tools/stage_scan_report.py zap-check REPORT     exit 3 when missing or malformed
    python3 -I tools/stage_scan_report.py zap-list REPORT [RULES]    alert lines
    python3 -I tools/stage_scan_report.py zap-counts REPORT [RULES]  "high medium low"
    python3 -I tools/stage_scan_report.py nuclei-list REPORT   finding lines
    python3 -I tools/stage_scan_report.py nuclei-counts REPORT "critical high medium"
    python3 -I tools/stage_scan_report.py nuclei-error LOG     error class, one word
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ZAP_RISKS = {"3": "high", "2": "medium", "1": "low"}
NUCLEI_SEVERITIES = ("critical", "high", "medium")

# Error classes, checked in order, matched case-insensitively against the nuclei log. Only the
# class name is ever printed.
NUCLEI_ERROR_CLASSES = (
    (
        "no-templates",
        r"no templates (?:provided|found|loaded)|templates? (?:not found|missing)",
    ),
    (
        "template-download",
        r"templates? (?:download|install|update)|could not (?:download|install)|"
        r"failed to (?:download|install)|rate limit",
    ),
    (
        "network",
        r"no route|connection (?:refused|reset|timed out)|i/o timeout|dial tcp|"
        r"no such host|could not connect|tls handshake",
    ),
    ("target", r"no (?:valid )?targets? (?:found|provided)|could not (?:parse|resolve)"),
)


URL_LIKE = re.compile(
    r"[A-Za-z][A-Za-z0-9+.-]*://\S*|www\.\S+|(?:[\w-]+\.)+[A-Za-z]{2,}(?::\d+)?(?:/\S*)?|"
    r"\S*:\d{2,5}\b"
)


def _clean(text: object, *, mask_hosts: bool = False) -> str:
    """One printable line with no workflow-command prefix.

    With mask_hosts, URL-like and host-like tokens are replaced: a few ZAP plugins put request
    text (a path, a header value) into the alert name.
    """
    line = str(text)
    if mask_hosts:
        line = URL_LIKE.sub("<masked>", line)
    line = re.sub(r"[^\x20-\x7e]", "?", line)
    return re.sub(r":{2,}", ":", line).strip()[:120]


def zap_alerts(path: Path) -> list[tuple[str, str, str]]:
    """(plugin id, risk, name) per alert; empty when the report is missing."""
    if not path.is_file():
        return []
    alerts = []
    for site in json.loads(path.read_text()).get("site", []):
        for alert in site.get("alerts", []):
            risk = ZAP_RISKS.get(str(alert.get("riskcode", "")))
            if risk:
                plugin = _clean(alert.get("pluginid", "?"))
                alerts.append((plugin, risk, _clean(alert.get("name", "?"), mask_hosts=True)))
    return alerts


def ignored_plugins(rules: Path | None) -> set[str]:
    """Plugin ids with an IGNORE action in a ZAP rules file (tab-separated, # comments).

    ZAP's baseline `-c` file only silences the console output of the tool: the JSON report still
    holds every alert, so the accepts must be applied again when the report is counted.
    """
    if rules is None or not rules.is_file():
        return set()
    ids = set()
    for line in rules.read_text().splitlines():
        fields = line.split("\t")
        if not line.startswith("#") and len(fields) >= 2 and fields[1].strip() == "IGNORE":
            ids.add(fields[0].strip())
    return ids


def nuclei_findings(path: Path) -> list[tuple[str, str]]:
    """(template id, severity) per finding; empty when the report is missing."""
    if not path.is_file():
        return []
    found = []
    for line in path.read_text().splitlines():
        if line.strip():
            try:
                item = json.loads(line)
            except ValueError:
                continue  # a line cut short by a killed scanner
            severity = item.get("info", {}).get("severity", "")
            if severity in NUCLEI_SEVERITIES:
                found.append((_clean(item.get("template-id", "?")), severity))
    return found


def nuclei_error_class(path: Path) -> str:
    """A coarse class for a failed nuclei run, from its log; never the log text."""
    text = path.read_text(errors="replace") if path.is_file() else ""
    for name, pattern in NUCLEI_ERROR_CLASSES:
        if re.search(pattern, text, re.I):
            return name
    return "unknown"


def zap_alerts_or_none(path: Path, rules: Path | None = None) -> list[tuple[str, str, str]]:
    """zap_alerts minus the accepted plugins; a malformed report gives no alerts (zap-check)."""
    ignored = ignored_plugins(rules)
    try:
        return [a for a in zap_alerts(path) if a[0] not in ignored]
    except (ValueError, AttributeError):
        return []


def main(argv: list[str]) -> int:
    command, path = argv[1], Path(argv[2])
    rules = Path(argv[3]) if len(argv) > 3 else None
    if command == "zap-check":
        # A missing or malformed report is a scanner error. Nothing of the file is printed.
        if not path.is_file():
            print("report missing")
            return 3
        try:
            zap_alerts(path)
        except (ValueError, AttributeError):
            print("report unreadable")
            return 3
    elif command == "zap-list":
        for plugin, risk, name in zap_alerts_or_none(path, rules):
            print(f"ZAP alert: plugin {plugin}, risk {risk}, {name}")
        # Accepts stay visible in the log, but are not alerts and are not counted.
        ignored = ignored_plugins(rules)
        for plugin, risk, name in zap_alerts_or_none(path):
            if plugin in ignored:
                print(f"accepted: plugin {plugin} {name} ({risk})")
    elif command == "zap-counts":
        risks = [risk for _, risk, _ in zap_alerts_or_none(path, rules)]
        print(*(risks.count(r) for r in ("high", "medium", "low")))
    elif command == "nuclei-list":
        for template, severity in nuclei_findings(path):
            print(f"nuclei finding: template {template}, severity {severity}")
    elif command == "nuclei-counts":
        severities = [severity for _, severity in nuclei_findings(path)]
        print(*(severities.count(s) for s in NUCLEI_SEVERITIES))
    elif command == "nuclei-error":
        print(nuclei_error_class(path))
    else:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
