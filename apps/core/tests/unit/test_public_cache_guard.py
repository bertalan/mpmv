"""SEO.6 2b guard: a bulk write on a purged model must purge the public pages itself.

A queryset `.update()` or `bulk_create()` sends no `post_save`, so the per-model hooks of
`purge_on_change` never fire. Every function that does one on a model whose rows a public page
shows must call `purge_public_pages` (or be listed here with the reason it needs none). A new bulk
write without a purge fails this test: add the purge, or the reason.
"""

import ast
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]

PURGED_MODELS = (
    "Product",
    "Variant",
    "ProductTranslation",
    "VariantTranslation",
    "PriceHistory",
    "ProductImage",
    "ProductImageTranslation",
    "Brand",
    "Vendor",
    "VendorTranslation",
    "VendorClosure",
    "VendorFeatureFlag",
    "TaxRate",
    "VendorTaxProfile",
    "MediaImage",
)
BULK_METHODS = {"update", "bulk_create", "bulk_update"}
_RECEIVER = re.compile(r"\b(" + "|".join(PURGED_MODELS) + r")\.objects\b")

# "path::function": why this bulk write needs no purge of its own.
ALLOWED: dict[str, str] = {}


def _bulk_writes(source: str) -> list[tuple[str, int, str]]:
    found: list[tuple[str, int, str]] = []
    tree = ast.parse(source)
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        body = ast.get_source_segment(source, function) or ""
        purges = "purge_public_pages" in body
        for node in ast.walk(function):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr not in BULK_METHODS:
                continue
            match = _RECEIVER.search(ast.unparse(node.func.value))
            if match and not purges:
                found.append((function.name, node.lineno, match.group(1)))
    return found


def test_the_guard_sees_a_bulk_write_without_a_purge() -> None:
    bad = "def f():\n    Product.objects.filter(pk=1).update(brand=None)\n"
    ok = bad + "    purge_public_pages('brand')\n"
    assert _bulk_writes(bad) == [("f", 2, "Product")]
    assert _bulk_writes(ok) == []


def test_every_bulk_write_on_a_purged_model_purges_the_public_pages() -> None:
    missing: list[str] = []
    for path in sorted((REPO / "apps").rglob("*.py")):
        relative = path.relative_to(REPO).as_posix()
        if "/tests/" in relative or "/migrations/" in relative:
            continue
        for function, line, model in _bulk_writes(path.read_text()):
            if f"{relative}::{function}" not in ALLOWED:
                missing.append(f"{relative}:{line} {function}() writes {model} in bulk")
    assert not missing, "bulk write without purge_public_pages:\n" + "\n".join(missing)
