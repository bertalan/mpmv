"""ARC.38: seed code names no language code outside its demo text tables (no database).

The demo content follows the operator's languages (`MPMV_LANGUAGES`): which languages a row is
written in comes from `configured_languages()` / `primary_language()`, never from a literal.
A language code may be a key of a dict literal (a demo text table: `{"en": "Shop", ...}`). Any
other use needs a `# language-literal: <reason>` pragma on the line or the line above.
"""

import ast
import re
from pathlib import Path

import pytest

SEED = Path(__file__).resolve().parents[2]
CODES = frozenset({"en", "it", "de", "fr", "es"})
PRAGMA = re.compile(r"#\s*language-literal:\s*\S")


def language_literals(source: str) -> list[int]:
    """Lines of language-code string constants that are neither dict keys nor pragma-marked."""
    lines = source.splitlines()
    tree = ast.parse(source)
    keys: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            keys |= {id(key) for key in node.keys if key is not None}
        elif isinstance(node, ast.DictComp):
            keys.add(id(node.key))
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value in CODES
        and id(node) not in keys
        and not any(PRAGMA.search(line) for line in lines[max(node.lineno - 2, 0) : node.lineno])
    ]


@pytest.mark.parametrize(
    "source",
    [
        'SOURCE_LANGUAGE = "en"',
        'for language in ("en", "it"):\n    pass',
        'slug = slugs["en"]',
        'text = texts.get("it")',
        'SOURCE = "en"  # language-literal:',  # a pragma needs a reason
    ],
)
def test_scanner_flags_a_language_literal_in_code(source: str) -> None:
    assert language_literals(source) != []


@pytest.mark.parametrize(
    "source",
    [
        'SHOP = {"en": "Shop", "it": "Negozio"}',
        'names = {lang: x for lang in ("a",)} | {"en": key}',
        'SOURCE = "en"  # language-literal: the language every text exists in',
        "# language-literal: demo text\nx = f\"{t['en']}\"",
    ],
)
def test_scanner_allows_text_tables_and_marked_lines(source: str) -> None:
    assert language_literals(source) == []


def test_seed_code_holds_no_unmarked_language_literal() -> None:
    found = {
        f"{path.name}:{line}"
        for path in sorted(SEED.glob("*.py"))
        for line in language_literals(path.read_text())
    }
    assert not found, f"language literal outside a demo text table: {sorted(found)}"
