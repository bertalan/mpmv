"""I18N.5 2/3: no visible bare text in templates (the lint behind "No hardcoded strings")."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from tests.unit.template_bare_text_allowlist import ALLOWED
from tests.unit.test_language_catalogs import EXCLUDED

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "template_bare_text", ROOT / "tools" / "template_bare_text.py"
)
assert _spec
assert _spec.loader
lint = importlib.util.module_from_spec(_spec)
sys.modules["template_bare_text"] = lint
_spec.loader.exec_module(lint)


def _hits(tmp_path: Path, source: str) -> list[str]:
    path = tmp_path / "t.html"
    path.write_text(source, encoding="utf-8")
    hits: list[str] = lint.bare_text(path)
    return hits


@pytest.mark.parametrize(
    "source",
    [
        "<p>Hello world</p>",
        "<p>{% translate 'Hi' %} and more</p>",
        '<img src="a.png" alt="A red bike">',
        '<input placeholder="Search here">',
        '<a href="/x" aria-label="Open menu">{{ x }}</a>',
        '<a title="Go on {{ x }}">{{ x }}</a>',
        "{% if a %}Out of stock{% endif %}",
    ],
)
def test_bare_words_are_flagged(tmp_path: Path, source: str) -> None:
    assert _hits(tmp_path, source)


@pytest.mark.parametrize(
    "source",
    [
        "<p>{% translate 'Hello world' %}</p>",
        "<p>{% blocktranslate %}Hello {{ name }} world{% endblocktranslate %}</p>",
        '<img src="a.png" alt="{% translate "Red" %}" class="big bike" data-x="Some thing">',
        '<a href="/some/path" aria-label="{% translate "Open menu" %}">{{ x }}</a>',
        "<p>  &nbsp; 12 &euro; 3.50 - (/) © → </p>",
        "<p>{{ title }} {{ price|floatformat:2 }} EUR</p>",
        "{# a note #}{% comment %}Words in a comment{% endcomment %}",
        "<script>var message = 'bare words';</script><style>.a { color: red }</style>",
        "{% verbatim %}Words{% endverbatim %}",
    ],
)
def test_the_ignored_text_is_not_flagged(tmp_path: Path, source: str) -> None:
    assert _hits(tmp_path, source) == []


def _templates() -> list[Path]:
    found = []
    for pattern in ("apps/*/templates", "themes/*/templates"):
        for base in sorted(ROOT.glob(pattern)):
            found += [p for p in sorted(base.rglob("*.*")) if p.suffix in {".html", ".txt"}]
    return found


def _flagged() -> dict[str, list[str]]:
    out = {}
    for path in _templates():
        rel = str(path.relative_to(ROOT))
        if rel.startswith(tuple(EXCLUDED)):
            continue
        if hits := lint.bare_text(path):
            out[rel] = hits
    return out


def test_no_template_carries_bare_visible_text() -> None:
    offenders = {t: h[:3] for t, h in _flagged().items() if not t.startswith(tuple(ALLOWED))}
    assert offenders == {}, (
        f"wrap the text in translate tags or allow-list it with a reason: {offenders}"
    )


def test_the_allow_list_has_reasons_and_is_not_stale() -> None:
    assert all(ALLOWED.values())
    flagged = _flagged()
    for prefix in ALLOWED:
        assert any(t.startswith(prefix) for t in flagged), f"{prefix} is clean now, drop the entry"
