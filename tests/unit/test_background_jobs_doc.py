"""Guard: every background job in the code has its row in docs/dev/background-jobs.md.

Coherence check 61 found ten jobs missing from the table (the page says "a new job adds its row
here", but nothing checked it). The test reads the `@task("<name>")` decorators of every module
under `apps/` and asks for a row whose first cell is the job name; for a job that also carries
`@periodic("<cron>")` the second cell must be that cron, otherwise it must say "on demand".
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = (ROOT / "docs/dev/background-jobs.md").read_text()
ROW = re.compile(r"^\| `([a-z_.]+)` \| ([^|]+?) \|", re.MULTILINE)


def _decorator_arg(node: ast.expr, name: str) -> str | None:
    if not isinstance(node, ast.Call) or not node.args:
        return None
    func = node.func
    called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
    first = node.args[0]
    if called == name and isinstance(first, ast.Constant) and isinstance(first.value, str):
        return first.value
    return None


def _jobs_in_code() -> dict[str, str]:
    """Job name to its schedule as the page writes it: `` `cron` `` or "on demand"."""
    jobs: dict[str, str] = {}
    for path in sorted((ROOT / "apps").rglob("*.py")):
        if "tests" in path.parts or "migrations" in path.parts:
            continue
        source = path.read_text()
        if "@task(" not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            names = [_decorator_arg(d, "task") for d in node.decorator_list]
            crons = [_decorator_arg(d, "periodic") for d in node.decorator_list]
            name = next((n for n in names if n), None)
            if name is None:
                continue
            cron = next((c for c in crons if c), None)
            jobs[name] = f"`{cron}`" if cron else "on demand"
    return jobs


def _rows_in_doc() -> dict[str, str]:
    return {name: schedule.strip() for name, schedule in ROW.findall(DOC)}


def test_the_scan_finds_the_jobs() -> None:
    jobs = _jobs_in_code()
    assert jobs["core.heartbeat"] == "`*/5 * * * *`"
    assert jobs["core.send_email"] == "on demand"


def test_every_job_has_a_row_with_its_schedule() -> None:
    rows = _rows_in_doc()
    missing = sorted(name for name in _jobs_in_code() if name not in rows)
    assert not missing, f"jobs missing from docs/dev/background-jobs.md: {missing}"
    wrong = sorted(
        f"{name}: code {schedule}, page {rows[name]}"
        for name, schedule in _jobs_in_code().items()
        if rows[name] != schedule
    )
    assert not wrong, f"schedules that differ from docs/dev/background-jobs.md: {wrong}"


def test_every_row_names_a_job_in_the_code() -> None:
    stale = sorted(set(_rows_in_doc()) - set(_jobs_in_code()))
    assert not stale, f"rows of docs/dev/background-jobs.md with no job in the code: {stale}"
