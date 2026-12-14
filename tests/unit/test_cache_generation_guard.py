"""ARC.40 guard: no generation number is kept in the default cache.

The default cache is LocMem, one per process, so a counter kept there (`get_or_set` then `incr`,
or a `set` of a generation key) moves only in the process that bumps it. Generations live in
PostgreSQL (`apps.core.cache_generations`, or a column bumped in the change's own transaction,
like `Vendor.closure_generation`). The scan reads the source of every `apps/` module outside the
tests and looks at calls on the default cache as the module imports it from `django.core.cache`;
another alias (`caches["pagecache"]`, even in a local variable called `cache`) is another backend
and is not covered.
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


def _default_cache_names(tree: ast.Module) -> set[str]:
    """The expressions that mean the default cache in this module, from its imports: `cache` (or
    its alias) from `from django.core.cache import cache`, and `<module>.cache` for an
    `import django.core.cache [as m]`. A local variable called `cache` is something else."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "django.core.cache":
            names.update(a.asname or a.name for a in node.names if a.name == "cache")
        elif isinstance(node, ast.Import):
            names.update(
                f"{a.asname or a.name}.cache" for a in node.names if a.name == "django.core.cache"
            )
    return names


def _offences(path: Path, root: Path = ROOT) -> Iterator[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    default = _default_cache_names(tree)
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and ast.unparse(node.func.value) in default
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


def test_a_local_variable_named_cache_on_another_alias_is_not_flagged(tmp_path: Path) -> None:
    """SEO.6 keeps its page generation in the per-host file cache through a local `cache`."""
    source = tmp_path / "apps" / "x" / "mod.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "from django.core.cache import caches\n"
        "def bump():\n"
        "    cache = caches['pagecache']\n"
        "    cache.set(GENERATION_KEY, 2)\n"
        "    cache.incr(GENERATION_KEY)\n"
    )
    assert list(_offences(source, tmp_path)) == []


def test_the_default_cache_under_another_name_is_flagged(tmp_path: Path) -> None:
    source = tmp_path / "apps" / "x" / "mod.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "from django.core.cache import cache as default_cache\n"
        "import django.core.cache\n"
        "default_cache.incr('k')\n"
        "django.core.cache.cache.get_or_set('k', 1)\n"
    )
    assert list(_offences(source, tmp_path)) == [
        "apps/x/mod.py:3: cache.incr",
        "apps/x/mod.py:4: cache.get_or_set",
    ]
