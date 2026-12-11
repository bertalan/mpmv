"""I18N.11: a page whose URL carries a secret never writes that URL into its language switcher
or `hreflang` links (crawlers, Referer): its switch goes to the other language's home, no notice."""

import re
import secrets
from collections.abc import Iterable, Iterator
from typing import Any

import pytest
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from pytest_django.fixtures import Settings

pytestmark = pytest.mark.django_db


def _urls(key: str) -> list[str]:
    return [
        reverse("vendors:apply_cancel", args=[key]),
        reverse("vendors:apply_confirm", args=[key]),
        reverse("vendor_claim:claim", args=[key]),
        reverse("action_link:open", args=[key]),
    ]


@pytest.mark.parametrize("which", range(4))
def test_a_secret_url_is_never_echoed_into_the_switcher(client: Client, which: int) -> None:
    key = secrets.token_hex(16)
    response = client.get(_urls(key)[which])
    html = response.content.decode()
    for value in re.findall(r'name="next" value="([^"]*)"', html):
        assert key not in value
        assert value in ("/", "/it/", "/de/", "/fr/", "/es/"), value
    assert 'rel="alternate"' not in html
    assert 'name="notice" value="1"' not in html


SECRET_KWARG = re.compile(r"token|key|uid|code|secret|signature|hash", re.IGNORECASE)

# Patterns with a secret kwarg that are safe without `language_switch_home`, and why.
ALLOWED = {
    # Wagtail's own admin password reset: its pages use the admin layout, which has no
    # language switcher and no hreflang, so the URL is never written into the HTML.
    "admin/password_reset/confirm/<uidb64>/<token>/": "Wagtail admin layout, no switcher",
}


def _patterns(patterns: Iterable[Any], prefix: str = "") -> Iterator[tuple[str, URLPattern]]:
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            yield from _patterns(pattern.url_patterns, route)
        else:
            yield route, pattern


def test_every_view_with_a_secret_in_its_url_opts_out_of_the_language_switch() -> None:
    """A future secret-bearing view (token, key, uid, code...) cannot forget the opt-out: the
    walk covers every pattern, including the language-prefixed ones and third-party apps."""
    missing = []
    seen = 0
    for route, pattern in _patterns(get_resolver().url_patterns):
        names = [a or b for a, b in re.findall(r"\(\?P<(\w+)>|<(?:\w+:)?(\w+)>", route)]
        if not any(SECRET_KWARG.search(name) for name in names):
            continue
        seen += 1
        if route in ALLOWED:
            continue
        if not getattr(pattern.callback, "language_switch_home", False):
            missing.append(route)
    assert seen >= 5  # the walk really finds the known secret URLs
    assert missing == [], f"add @language_switch_home (or an ALLOWED reason): {missing}"


# CORE.34: a mistyped secret URL answers the generic 404, which runs no view and so cannot opt
# out with `language_switch_home`. The secret path patterns of the log redaction (CORE.15) send
# its switcher home instead of echoing the path, token included, in every `next`. The vendor
# routes are in those patterns too, so a mistyped vendor link is covered the same way.
# A language prefix, a query string and a trailing typo on each family of secret routes, picked
# so that no route resolves: the generic 404 answers every one. A path without its trailing slash
# never renders a page: CommonMiddleware redirects it to the slashed path (covered here), and the
# log redaction covers that shape on its own (tests/unit/test_log_redaction.py).
TYPO_PATHS = (
    "/it/account/link/{key}/",  # the account and vendor claim/terms routes have no prefix
    "/account/link/{key}/typo/",
    "/de/account/cart-draft/{key}/?utm_source=mail",
    "/it/vendor/claim/{key}/",
    "/es/vendor/claim/{key}/typo/",
    "/vendor/claim/{key}/typo/?utm_source=mail",
    "/de/vendor/terms/{key}/pdf/",
    "/vendor/terms/{key}/typo/",
    "/it/vendor/apply/confirm/{key}/typo/",  # the application routes are language-prefixed
    "/vendor/apply/cancel/{key}/typo/?utm_source=mail",
    "/ACCOUNT/LINK/{key}/",  # routes are case-sensitive: a 404
    "/account//link/{key}/",
    "/it/vendor/claim%2F{key}/",
    "/acc%256Funt/link/{key}/",  # decoded once by the server: `/acc%6Funt/...`
    "/no-such-page/?next=/account/link/{key}/",  # in the query string
    "/no-such-page/?next=%2Faccount%2Flink%2F{key}%2F",
    "/account;x/link/{key}/",  # shapes the patterns do not know: the error page still goes home
    "/account%5Clink%5C{key}/",
)
HOMES = ("/", "/it/", "/de/", "/fr/", "/es/")


def _next_values(html: str) -> list[str]:
    """Where the switcher goes: the hidden `next` of the POST forms (signed-in users) and the
    `href` of the plain GET links (anonymous visitors, SEO.6 3/3)."""
    forms = re.findall(r'name="next" value="([^"]*)"', html)
    plain = re.findall(r'<a (?:class="language-menu__item" )?href="([^"]*)" lang="[a-z-]+"', html)
    return forms + plain


@pytest.mark.parametrize("theme", ["base", "ride"])
@pytest.mark.parametrize("path", TYPO_PATHS)
def test_a_404_on_a_secret_path_never_echoes_the_token(
    client: Client, settings: Settings, theme: str, path: str
) -> None:
    settings.MPMV_THEME_DEFAULT = theme
    key = secrets.token_urlsafe(32)
    response = client.get(path.format(key=key))
    assert response.status_code == 404
    html = response.content.decode()
    assert key not in html
    values = _next_values(html)
    assert values  # the switcher is there, it just goes home
    assert all(value in HOMES for value in values), values


@pytest.mark.parametrize("theme", ["base", "ride"])
def test_a_404_always_switches_to_the_home_page(
    client: Client, settings: Settings, theme: str
) -> None:
    """An error page never echoes the request path or query into its switcher, whatever their
    shape: the switch goes to the target language's home page."""
    settings.MPMV_THEME_DEFAULT = theme
    response = client.get("/it/no-such-page/?q=1")
    assert response.status_code == 404
    values = _next_values(response.content.decode())
    assert values
    assert all(value in HOMES for value in values), values


@pytest.mark.parametrize("theme", ["base", "ride"])
def test_the_csrf_failure_page_switches_to_the_home_page(settings: Settings, theme: str) -> None:
    """The 403 of a CSRF failure renders the full header: its switcher goes home too, even for a
    query the secret path patterns do not know (`;x`)."""
    settings.MPMV_THEME_DEFAULT = theme
    key = secrets.token_urlsafe(32)
    client = Client(enforce_csrf_checks=True)
    response = client.post(f"{reverse('switch_language')}?from=/account;x/link/{key}/", {})
    assert response.status_code == 403
    html = response.content.decode()
    assert key not in html
    values = _next_values(html)
    assert values
    assert all(value in HOMES for value in values), values
