"""SEO.6 2b guard: a bulk write on a purged model must purge the public pages itself.

A queryset `.update()` or `bulk_create()` sends no `post_save`, so the per-model hooks of
`purge_on_change` never fire. Every function that does one on a model whose rows a public page
shows must call `purge_public_pages` (or be listed here with the reason it needs none). A new bulk
write without a purge fails this test: add the purge, or the reason.
"""

import ast
import re
from pathlib import Path

from django.apps import apps as django_apps
from django.db.models import Model
from django.db.models.signals import post_save

from apps.seo.signals import CONTENT_MODELS

REPO = Path(__file__).resolve().parents[4]


def purged_models() -> set[type[Model]]:
    """What is connected, not a hand list: the models with a `public-cache.save.*` receiver
    (`purge_on_change`) and every model `apps.seo.signals.connect` hooks (`CONTENT_MODELS`)."""
    labels = {
        key[0].removeprefix("public-cache.save.")
        for key, *_ in post_save.receivers
        if isinstance(key[0], str) and key[0].startswith("public-cache.save.")
    }
    return {
        model
        for model in django_apps.get_models()
        if model._meta.label_lower in labels or issubclass(model, CONTENT_MODELS)
    }


def _accessors(models: set[type[Model]]) -> set[str]:
    """Reverse names (`product.images`) that reach a purged model through a related manager."""
    return {
        str(rel.get_accessor_name())
        for model in django_apps.get_models()
        for rel in model._meta.related_objects
        if rel.related_model in models and rel.get_accessor_name()
    }


BULK_METHODS = {"update", "bulk_create", "bulk_update"}
# Receivers that name no model but still reach the rows of one.
INDIRECT = r"family\(\)|_base_manager|_default_manager|\bmodel\.objects\b"
# Not seen, on purpose: a queryset received as a parameter (`def f(rows): rows.update(...)`) has no
# model name to match. Pass the model or write the update where the queryset is built.

# "path::qualified.name" (outer.inner, Class.method): why this bulk write needs no purge of its own.
ALLOWED: dict[str, str] = {
    "apps/core/models.py::TranslationModel.mark_stale_translations": (
        "runs inside the source row's save(), whose post_save purge commits with it"
    ),
    "apps/catalog/models.py::ProductTranslation.mark_stale_translations": (
        "same: called by the source row's save(), whose post_save purge commits with it"
    ),
    "apps/core/services.py::rotate_field_keys": (
        "rewrites ciphertext only; the plaintext a page shows is unchanged"
    ),
    "apps/core/services.py::rotate_field_keys.apply": (
        "the inner step of rotate_field_keys, same reason"
    ),
    "apps/events/models.py::EventPage._bump_sequence": (
        "the ICS sequence and change time are not on a page; runs in the publish, which purges"
    ),
    "apps/events/services.py::sync_event_status": (
        "its callers purge: signals.sync_status_of_workflow, the publish signals and the service "
        "paths (a dry run must purge nothing, so not here)"
    ),
    "apps/fitment/references.py::register_node_reference.move": (
        "generic fitment reference of the owning app, none purged"
    ),
    "apps/fitment/references.py::register_node_reference": "same: the nested move()",
    "apps/vendors/closure_cache.py::drop_closure_cache": (
        "bumps the closure cache generation only; its callers purge the public pages in the "
        "same write"
    ),
}


def _receiver_pattern() -> re.Pattern[str]:
    models = purged_models()
    names = "|".join(sorted({re.escape(m.__name__) for m in models}))
    related = "|".join(sorted(re.escape(a) for a in _accessors(models) if a.isidentifier()))
    return re.compile(
        rf"\b(?:({names})\.(?:objects|_base_manager|_default_manager)\b|({INDIRECT})|\.({related})\b)"
    )


def _is_purge_call(node: ast.AST) -> bool:
    func = getattr(node, "func", None)
    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
    return isinstance(node, ast.Call) and name == "purge_public_pages"


def _functions(
    node: ast.AST, prefix: str = ""
) -> list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    """Every function with its nesting: `outer.inner`, `Class.method`."""
    found: list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]] = []
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            name = f"{prefix}{child.name}"
            found.append((name, child))
            found += _functions(child, f"{name}.")
        elif isinstance(child, ast.ClassDef):
            found += _functions(child, f"{prefix}{child.name}.")
        else:
            found += _functions(child, prefix)
    return found


def _bulk_writes(source: str) -> list[tuple[str, int, str]]:
    found: list[tuple[str, int, str]] = []
    pattern = _receiver_pattern()
    for qualname, function in _functions(ast.parse(source)):
        purges = any(_is_purge_call(node) for node in ast.walk(function))
        # A queryset kept in a variable: `rows = Product.objects.filter(...)` then `rows.update()`.
        tainted = {
            target.id
            for node in ast.walk(function)
            if isinstance(node, ast.Assign) and pattern.search(ast.unparse(node.value))
            for target in node.targets
            if isinstance(target, ast.Name)
        }
        for node in ast.walk(function):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr not in BULK_METHODS:
                continue
            receiver = ast.unparse(node.func.value)
            match = pattern.search(receiver)
            variable = {n.id for n in ast.walk(node.func.value) if isinstance(n, ast.Name)}
            if (match or variable & tainted) and not purges:
                found.append((qualname, node.lineno, match.group(0) if match else receiver))
    return found


def test_the_guard_sees_a_bulk_write_without_a_purge() -> None:
    bad = "def f():\n    Product.objects.filter(pk=1).update(brand=None)\n"
    ok = bad + "    purge_public_pages('brand')\n"
    assert [w[:2] for w in _bulk_writes(bad)] == [("f", 2)]
    assert _bulk_writes(ok) == []


def test_the_word_in_a_comment_or_a_string_is_not_a_purge() -> None:
    bad = (
        "def f():\n    # purge_public_pages('x')\n    'purge_public_pages'\n"
        "    Product.objects.update(brand=None)\n"
    )
    assert len(_bulk_writes(bad)) == 1


def test_the_guard_sees_a_write_not_made_through_model_objects() -> None:
    family = "def f(self):\n    self.family().update(status=1)\n"
    base = "def f(model):\n    model._base_manager.filter(pk=1).update(a=1)\n"
    related = "def f(product):\n    product.images.update(position=0)\n"
    variable = "def f():\n    rows = Brand.objects.filter(pk=1)\n    rows.update(name='x')\n"
    model_var = (
        "def f():\n    for model in (A, B):\n        model.objects.filter(pk=1).update(a=1)\n"
    )
    for source in (family, base, related, variable, model_var):
        assert len(_bulk_writes(source)) == 1, source


def test_the_purged_models_are_the_connected_ones() -> None:
    names = {m.__name__ for m in purged_models()}
    assert {
        "Product",
        "Variant",
        "Brand",
        "Vendor",
        "MediaImage",
        "EventPage",
        "NavigationMenu",
    } <= names
    assert "Order" not in names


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


def test_a_nested_function_is_named_by_its_nesting() -> None:
    source = "def outer():\n    def apply():\n        Product.objects.update(a=1)\n    apply()\n"
    assert {w[0] for w in _bulk_writes(source)} == {"outer", "outer.apply"}


def test_a_queryset_received_as_a_parameter_is_not_seen() -> None:
    """The documented limit: nothing names a model there, so the guard stays silent."""
    assert _bulk_writes("def f(rows):\n    rows.update(a=1)\n") == []
