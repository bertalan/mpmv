"""ARC.40 guard: no generation number is kept in the default cache.

The default cache is LocMem, one per process, so a counter kept there (`get_or_set` then `incr`,
or a `set` of a generation key) moves only in the process that bumps it. Generations live in
PostgreSQL (`apps.core.cache_generations`, or a column bumped in the change's own transaction,
like `Vendor.closure_generation`). The scan reads the source of every `apps/` module outside the
tests and looks at calls on the name `cache` (`from django.core.cache import cache`); a named
alias (`caches["pagecache"]`) is another backend and is not covered.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COUNTER_CALLS = frozenset({"incr", "decr", "get_or_set", "incr_version", "decr_version"})
WRITE_CALLS = frozenset({"set", "add", "set_many"})


def _sources() -> Iterator[Path]:
    for path in sorted((ROOT / "apps").rglob("*.py")):
        if "tests" not in path.relative_to(ROOT).parts:
            yield path


def _names_a_generation(key: ast.expr) -> bool:
    return "generation" in ast.unparse(key).lower()


def _offences(path: Path, root: Path = ROOT) -> Iterator[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "cache"
        ):
            continue
        call = node.func.attr
        where = f"{path.relative_to(root)}:{node.lineno}"
        if call in COUNTER_CALLS:
            yield f"{where}: cache.{call}"
        elif call in WRITE_CALLS and node.args and _names_a_generation(node.args[0]):
            yield f"{where}: cache.{call} of a generation key"


def test_no_generation_or_counter_lives_in_the_default_cache() -> None:
    found = [offence for path in _sources() for offence in _offences(path)]
    assert not found, "Keep generations in PostgreSQL (apps.core.cache_generations):\n" + "\n".join(
        found
    )


def test_the_scan_catches_a_counter_and_a_generation_key(tmp_path: Path) -> None:
    source = tmp_path / "apps" / "x" / "mod.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "from django.core.cache import cache\n"
        "cache.get_or_set('k', 1)\n"
        "cache.set(GENERATION_KEY, 2)\n"
        "cache.set('payload', 3)\n"
    )
    found = list(_offences(source, tmp_path))
    assert found == [
        "apps/x/mod.py:2: cache.get_or_set",
        "apps/x/mod.py:3: cache.set of a generation key",
    ]
