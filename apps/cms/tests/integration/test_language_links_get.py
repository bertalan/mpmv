"""SEO.6 (3/3): an anonymous visitor's language switcher is plain GET links, so the page has no
CSRF token from the switcher and the page cache can keep it. A signed-in user keeps the POST
form. Links come from the page's own translated URLs: never the request's query, `next` or the
Referer; an untranslated object leads to the target home."""

import re
from typing import Any

import pytest
from django.core.cache import caches
from django.test import Client
from django.urls import reverse
from wagtail.models import Site

from apps.accounts.tests.factories import UserFactory
from apps.cms.seed import seed_text
from apps.cms.tests.factories import StandardPageFactory
from apps.core.i18n import configured_languages, primary_language
from tests.i18n import language_prefix, other_language

pytestmark = pytest.mark.django_db

NAV = re.compile(r'<nav class="language-switcher[^"]*"[^>]*>.*?</nav>', re.S)
LINK = re.compile(r'<a href="(?P<href>[^"]*)" lang="(?P<code>[a-z-]+)" hreflang="[a-z-]+"')
RIDE_LINK = re.compile(
    r'<a class="language-menu__item" href="(?P<href>[^"]*)" lang="(?P<code>[a-z-]+)"'
)


def switcher(html: str) -> str:
    found = NAV.search(html)
    assert found, "no language switcher"
    return found.group(0)


def links(html: str, pattern: re.Pattern[str] = LINK) -> dict[str, str]:
    return {m["code"]: m["href"] for m in pattern.finditer(switcher(html))}


@pytest.fixture(autouse=True)
def _cache(settings: Any) -> None:
    settings.PAGE_CACHE_ENABLED = True
    caches["pagecache"].clear()


def test_an_anonymous_page_links_to_the_translated_urls_with_no_form(
    client: Client, seeded: Any
) -> None:
    source = other_language()
    about = seed_text(source).about.slug
    html = client.get(f"{language_prefix(source)}/{about}/").content.decode()
    nav = switcher(html)
    assert "<form" not in nav
    assert "csrfmiddlewaretoken" not in nav
    found = links(html)
    assert set(found) == set(configured_languages()) - {source}
    for code, href in found.items():
        assert href == f"{language_prefix(code)}/{seed_text(code).about.slug}/"
    assert f'<span lang="{source}" aria-current="true">' in nav


def test_the_page_has_no_csrf_token_or_cookie_and_is_served_from_the_cache(
    client: Client, seeded: Any
) -> None:
    first = client.get("/")
    assert "csrfmiddlewaretoken" not in first.content.decode()
    assert "csrftoken" not in first.cookies
    assert not first.cookies
    assert first["X-Page-Cache"] == "MISS"
    assert Client().get("/")["X-Page-Cache"] == "HIT"


def test_an_untranslated_page_leads_to_the_target_home(client: Client, seeded: Any) -> None:
    home = Site.objects.get(is_default_site=True).root_page
    StandardPageFactory.create(title="Only in English", slug="only-in-english", parent=home)
    found = links(client.get("/only-in-english/").content.decode())
    assert found[other_language()] == f"{language_prefix(other_language())}/"


def test_no_link_holds_the_query_string_or_next(client: Client, seeded: Any) -> None:
    html = client.get(
        "/?utm=track&next=https://evil.example/", HTTP_REFERER="https://evil.example/ref"
    ).content.decode()
    nav = switcher(html)
    for needle in ("utm", "evil", "next", "?"):
        assert needle not in nav, needle


def test_a_signed_in_user_keeps_the_post_form(client: Client, seeded: Any) -> None:
    client.force_login(UserFactory.create())
    nav = switcher(client.get("/").content.decode())
    assert f'action="{reverse("switch_language")}"' in nav
    assert "csrfmiddlewaretoken" in nav
    assert "<a " not in nav


def test_error_pages_link_to_the_homes(client: Client, seeded: Any) -> None:
    response = client.get("/no-such-page/?q=secret")
    assert response.status_code == 404
    found = links(response.content.decode())
    assert found[other_language()] == f"{language_prefix(other_language())}/"
    assert "secret" not in switcher(response.content.decode())


def test_the_ride_menu_is_links_too_with_the_same_names(
    client: Client, seeded: Any, settings: Any
) -> None:
    settings.MPMV_THEME_DEFAULT = "ride"
    html = client.get("/").content.decode()
    assert 'data-theme="ride"' in html
    nav = switcher(html)
    assert "<form" not in nav
    assert "csrfmiddlewaretoken" not in nav
    assert links(html, RIDE_LINK)[other_language()] == f"{language_prefix(other_language())}/"
    assert 'aria-current="true"' in nav
    assert primary_language() not in links(html, RIDE_LINK)
