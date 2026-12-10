"""CORE.35 guard: no form action or `next` value echoes the raw full path (path and query).

`request.get_full_path` copies the query string, so a token in it (`?token=<value>`) or text an
attacker chose lands in the page, in the next request's Referer and body, and in the logs. A form
posts to its own path (`request.path`, or `{% url %}`); a `next` is `request.path`, or a value
accepted by `url_has_allowed_host_and_scheme` with secret paths dropped (`safe_next`).

Templates under `apps/`, `templates/` and `themes/`: a `<form action>`, a `name="next"` field, a
`data-next` attribute, a `next=` link or a `next=` template argument built from `get_full_path`
fails, unless the template is in `ALLOWED_TEMPLATES` with its reason. Python: every
`get_full_path()` call outside tests is listed in `ALLOWED_PYTHON` with its count and reason (a
`Location` header validated on the way back, the language switcher filtered by CORE.34, the passkey
replay that needs the query). A stale entry fails too.

The leak sources are `get_full_path`, `get_full_path_info`, `QUERY_STRING` (`request.META`) and
`GET.urlencode` (`{{ request.path }}?{{ request.GET.urlencode }}`). A `{% with %}` that binds a
variable from any of them is flagged on its own ("with binding"), since the later `{{ p }}` in the
attribute cannot be traced; allow-list the template with a reason if the use is safe.
"""

import re
from pathlib import Path
from typing import Final

import pytest

ROOT = Path(__file__).resolve().parents[2]
CALL = "get_full_path"
# Every way a template reaches the raw query: the full path (or its `_info` form), the META
# query string, or `GET.urlencode` (e.g. `{{ request.path }}?{{ request.GET.urlencode }}`).
_LEAK: Final = re.compile(rf"{CALL}(?:_info)?\b|\bQUERY_STRING\b|\bGET\.urlencode\b")

# Templates (relative to the repository root) that may write the full path, with the reason.
ALLOWED_TEMPLATES: Final[dict[str, str]] = {}

_LOGIN = "redirect_to_login: a Location header, its `next` validated on the way back"
_SWITCHER = "language switcher: secret paths dropped by `has_secret_path` (CORE.34)"
_REPLAY = "passkey prompt replays the request and needs its query (CORE.35 follow-up)"

# Python modules (relative to the repository root): the number of calls, and why.
ALLOWED_PYTHON: Final[dict[str, tuple[int, str]]] = {
    "apps/accounts/decorators.py": (
        4,
        f"{_LOGIN} (twice); MFA redirect of a critical action, same; {_REPLAY}",
    ),
    "apps/accounts/http.py": (1, "return_url: an MFA redirect's `next`, a Location header"),
    "apps/cms/templatetags/cms_tags.py": (1, _SWITCHER),
    "apps/compliance/privacy_views.py": (1, _LOGIN),
    "apps/core/i18n.py": (1, _SWITCHER),
    "apps/manager/amendment_views.py": (2, _REPLAY),
    "apps/manager/middleware.py": (2, _LOGIN),
    "apps/orders/customer_views.py": (1, _LOGIN),
    "apps/orders/simulator_views.py": (1, _LOGIN),
    "apps/seo/views.py": (1, _LOGIN),
    "apps/vendors/admin.py": (1, "redirect back to the same admin page: a Location header"),
}

_EXPR: Final = r"\{[{%#].*?[}%#]\}"  # one template expression: {{ }}, {% %} or {# #}
_TAG: Final = re.compile(rf"<([a-zA-Z][\w-]*)((?:{_EXPR}|[^>{{]|\{{(?![{{%#]))*)>", re.DOTALL)
_ATTR: Final = re.compile(
    rf"""([\w:.@-]+)\s*=\s*(?:"((?:{_EXPR}|[^"{{]|\{{(?![{{%#]))*)"|'((?:{_EXPR}|[^'{{]|\{{(?![{{%#]))*)')""",
    re.DOTALL,
)
# A `next=` template argument whose value reaches the raw query (any `_LEAK` source).
_NEXT_ARGUMENT: Final = re.compile(r"\{%[^%]*\bnext=([^\s%]+)[^%]*%\}")
# `{% with p=request.get_full_path %}` hides the leak behind a variable: flag the binding itself.
_WITH_BINDING: Final = re.compile(r"\{%\s*with\b[^%]*%\}")


def _leaks(value: str) -> bool:
    return _LEAK.search(value) is not None


def _leaking_next_argument(tag: str) -> bool:
    match = _NEXT_ARGUMENT.fullmatch(tag)
    return match is not None and _leaks(match.group(1))


def echoes(html: str) -> list[str]:
    """Where `html` writes the full path into a form action or a `next` value."""
    found: list[str] = []
    for tag, body in _TAG.findall(html):
        attrs = {name.lower(): double or single for name, double, single in _ATTR.findall(body)}
        if tag.lower() == "form" and _leaks(attrs.get("action", "")):
            found.append("form action")
        if attrs.get("name") == "next" and _leaks(attrs.get("value", "")):
            found.append("next field")
        if _leaks(attrs.get("data-next", "")):
            found.append("data-next")
        if any(_leaks(value.partition("next=")[2]) for value in attrs.values()):
            found.append("next= link")
    found.extend(
        "next= argument" for match in _NEXT_ARGUMENT.finditer(html) if _leaks(match.group(1))
    )
    found.extend(
        "with binding"
        for match in _WITH_BINDING.finditer(html)
        if _leaks(match.group()) and not _leaking_next_argument(match.group())
    )
    return found


def _sources(pattern: str, *roots: str) -> list[Path]:
    return sorted(
        path
        for root in roots
        for path in (ROOT / root).rglob(pattern)
        if "tests" not in path.relative_to(ROOT).parts
    )


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


TEMPLATES = _sources("*.html", "apps", "templates", "themes")
PYTHON = _sources("*.py", "apps", "mpmv")


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ('<form method="post" action="{{ request.get_full_path }}">', ["form action"]),
        ("<form action='{{ request.get_full_path|urlencode }}' method=post>", ["form action"]),
        ('<form action="{{ request.path }}">', []),
        ('<form action="{% url \'levels:close\' %}" method="post">', []),
        ('<input type="hidden" name="next" value="{{ request.get_full_path }}">', ["next field"]),
        ('<input name="next" value="{{ request.path }}">', []),
        ('<input name="other" value="{{ request.get_full_path }}">', []),
        ('<form data-next="{{ request.get_full_path }}">', ["data-next"]),
        (
            "<a href=\"{% url 'login' %}?next={{ request.get_full_path|urlencode }}\">",
            ["next= link"],
        ),
        ('<a href="/x/?next={{ request.path|urlencode }}">', []),
        ('<a href="{{ request.get_full_path }}">reload</a>', []),
        ('{% include "x.html" with next=request.get_full_path %}', ["next= argument"]),
        ('{% include "x.html" with next=request.get_full_path_info %}', ["next= argument"]),
        ('{% include "x.html" with next=request.GET.urlencode %}', ["next= argument"]),
        ('{% include "x.html" with next=request.META.QUERY_STRING %}', ["next= argument"]),
        ('{% include "x.html" with next=request.path %}', []),
        ("{{ request.get_full_path }}", []),
        ('<form action="{{ request.get_full_path_info }}">', ["form action"]),
        ('<form action="{{ request.META.QUERY_STRING }}">', ["form action"]),
        ('<form action="?{{ QUERY_STRING }}">', ["form action"]),
        ('<form action="{{ request.path }}?{{ request.GET.urlencode }}">', ["form action"]),
        ('<a href="/login/?next={{ request.path }}?{{ request.GET.urlencode }}">', ["next= link"]),
        ('<input name="next" value="{{ request.GET.urlencode }}">', ["next field"]),
        (
            '{% with p=request.get_full_path %}<form action="{{ p }}">{% endwith %}',
            ["with binding"],
        ),
        ("{% with q=request.META.QUERY_STRING %}{{ q }}{% endwith %}", ["with binding"]),
        ("{% with p=request.get_full_path_info %}{% endwith %}", ["with binding"]),
        ("{% with q=request.GET.urlencode %}{% endwith %}", ["with binding"]),
        ('{% with p=request.path %}<form action="{{ p }}">{% endwith %}', []),
        ('<form action="{{ request.GET.lang }}">', []),
        ("{{ request.GET.urlencode }}", []),
    ],
)
def test_the_matcher(html: str, expected: list[str]) -> None:
    assert echoes(html) == expected


def test_the_scan_finds_the_templates_and_modules() -> None:
    assert len(TEMPLATES) > 50
    assert not [path for path in TEMPLATES if "tests" in path.parts[len(ROOT.parts) :]]
    assert ROOT / "apps" / "accounts" / "http.py" in PYTHON


def test_no_template_echoes_the_full_path() -> None:
    offenders = {
        _relative(path): kinds
        for path in TEMPLATES
        if (kinds := echoes(path.read_text(encoding="utf-8")))
        and _relative(path) not in ALLOWED_TEMPLATES
    }
    assert not offenders, (
        "Use request.path (or {% url %}) for form actions and next values, or add the template "
        f"to ALLOWED_TEMPLATES with a reason: {offenders}"
    )


def test_the_template_allow_list_has_no_stale_entries() -> None:
    stale = [
        name
        for name in ALLOWED_TEMPLATES
        if not (ROOT / name).is_file() or not echoes((ROOT / name).read_text(encoding="utf-8"))
    ]
    assert not stale, f"Remove from ALLOWED_TEMPLATES: {stale}"


def test_every_python_full_path_is_justified() -> None:
    counts = {
        _relative(path): count
        for path in PYTHON
        if (count := path.read_text(encoding="utf-8").count(f"{CALL}("))
    }
    expected = {name: count for name, (count, _reason) in ALLOWED_PYTHON.items()}
    assert counts == expected, (
        "A new get_full_path() call must not reach HTML (use request.path); a justified one goes "
        "in ALLOWED_PYTHON with its count and reason; a removed one leaves it"
    )
