"""CMP.4 (2/2): the public page lists the sub-processors (spec 11, record of processing)."""

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from django.utils import translation
from django.utils.html import escape

from apps.compliance import subprocessors
from apps.core import indexing

pytestmark = pytest.mark.django_db


def test_the_page_is_public_and_lists_every_entry() -> None:
    response = Client().get(reverse("subprocessors"))
    assert response.status_code == 200
    html = response.content.decode()
    for entry in subprocessors.public_register():
        assert entry.name in html


def test_the_page_is_cacheable_and_indexable(monkeypatch: pytest.MonkeyPatch) -> None:
    # Since SEO.8 the whole site is noindex until its SeoSettings allow indexing. compliance sits
    # below seo, so the site's switch is stood in for by the core policy hook: the page itself
    # must add no noindex of its own.
    monkeypatch.setattr(indexing, "_site_policy", lambda request: True)
    response = Client().get(reverse("subprocessors"))
    assert "max-age" in response.headers["Cache-Control"]
    assert b'content="noindex' not in response.content


def test_the_page_is_read_only() -> None:
    assert Client().post(reverse("subprocessors")).status_code == 405


LABEL = "AI provider chosen directly by the vendor (not a sub-processor of the platform)"


def _ai_vendor() -> subprocessors.SubProcessor:
    return next(e for e in subprocessors.public_register() if e.key == "ai_vendor")


def test_the_vendor_chosen_ai_provider_is_labelled_as_not_our_sub_processor() -> None:
    entry = _ai_vendor()
    assert entry.name == LABEL
    roles = str(entry.safeguard)
    assert "controller" in roles
    assert "its own contract" in roles
    assert "routes the calls" in roles
    assert "customer" in str(entry.data).lower()


@pytest.mark.parametrize("language", ["en", "it", "de", "fr", "es"])
def test_the_rendered_page_shows_the_label_in_every_language(language: str) -> None:
    if language not in dict(settings.LANGUAGES):
        pytest.skip("language not enabled in this run")
    with translation.override(language):
        html = Client().get(reverse("subprocessors"), headers={"accept-language": language}).content
        expected = translation.gettext(LABEL)
    assert html.decode().count(escape(expected)) == 1
    if language != "en":
        assert expected != LABEL
