"""Production code must not import a dev-only package at module load: the image installs the
main dependencies only (`uv sync --no-dev`), so `collectstatic` crashed on `import yaml`.
(ING.13)."""

import ast
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEV_ONLY_CHECK = ("yaml", "pytest", "factory", "playwright", "freezegun")


def _names(specs: list[str]) -> set[str]:
    return {re.split(r"[\[<>=!~; ]", s, maxsplit=1)[0].lower().replace("-", "_") for s in specs}


def test_no_module_level_import_of_a_dev_only_package() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    main = _names(data["project"]["dependencies"])
    dev = _names(data["dependency-groups"]["dev"])
    dev_only = {d for d in dev - main if d.split("_")[0] in DEV_ONLY_CHECK or d == "pyyaml"}
    mapping = {"pyyaml": "yaml", "factory_boy": "factory", "pytest_playwright": "playwright"}
    modules = {mapping.get(d, d) for d in dev_only} - set(sys.stdlib_module_names)
    offenders: list[str] = []
    for path in (ROOT / "apps").rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()
        if "/tests/" in rel or rel.endswith("factories.py") or rel.endswith("conftest.py"):
            continue
        for node in ast.parse(path.read_text()).body:  # module level only: lazy imports are fine
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom) and node.level == 0
                else []
            )
            if any(n.split(".")[0] in modules for n in names):
                offenders.append(rel)
    assert not offenders, f"dev-only imports at module level in production code: {offenders}"
