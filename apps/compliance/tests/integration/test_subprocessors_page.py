"""CMP.4 (2/2): the public page lists the sub-processors (spec 11, record of processing)."""

import pytest
from django.conf import settings
from django.test import Client, override_settings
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
    language = response.headers["Content-Language"]
    with translation.override(language):
        for entry in subprocessors.public_register():
            assert escape(translation.gettext(str(entry.name))) in html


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
    assert "event" in str(entry.purpose).lower()
    assert "event texts" in str(entry.data)
    assert "no contact fields" in str(entry.data)
    assert entry.sub_processor is False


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


PLATFORM_PROVIDERS = {
    "gemini": "Gemini (Google)",
    "claude": "Claude (Anthropic)",
    "openai": "OpenAI",
}
H2 = "AI providers chosen by vendors"
H1 = "Our sub-processors"
VENDOR_LABEL = "AI provider chosen directly by the vendor (not a sub-processor of the platform)"


def _page(enricher: str) -> tuple[str, str]:
    """The page in the first enabled language, and that language."""
    language = next(code for code, _name in settings.LANGUAGES)
    with override_settings(INGEST_ENRICHER=enricher):
        response = Client().get(reverse("subprocessors"), headers={"accept-language": language})
    return response.content.decode(), language


@pytest.mark.parametrize("enricher", sorted(PLATFORM_PROVIDERS))
def test_the_enabled_platform_ai_provider_is_listed_by_name_and_the_others_are_not(
    enricher: str,
) -> None:
    html, _language = _page(enricher)
    assert html.count(PLATFORM_PROVIDERS[enricher]) == 1
    assert not any(n in html for k, n in PLATFORM_PROVIDERS.items() if k != enricher)


def test_no_platform_ai_provider_is_listed_while_the_fake_one_runs() -> None:
    html, _language = _page("fake")
    assert not any(name in html for name in PLATFORM_PROVIDERS.values())


def test_the_vendor_chosen_provider_stays_one_generic_entry() -> None:
    for enricher in ("fake", "gemini", "claude", "openai"):
        with override_settings(INGEST_ENRICHER=enricher):
            keys = [e.key for e in subprocessors.vendor_chosen()]
        assert keys == ["ai_vendor"]


def test_the_vendor_chosen_provider_is_in_its_own_table_with_its_own_lead() -> None:
    html, language = _page("gemini")
    with translation.override(language):
        h2 = escape(translation.gettext(H2))
        label = escape(translation.gettext(VENDOR_LABEL))
        h1 = escape(translation.gettext(H1))
    first, second = html.split(h2)
    assert h1 in first
    assert label not in first
    assert label in second
    assert "Stripe" not in second
    assert "Stripe" in first


COUNSEL_IT = {
    VENDOR_LABEL: (
        "Fornitore di IA scelto direttamente dal Venditore (non sub-responsabile della Piattaforma)"
    ),
    "Draft product texts and draft translations of that vendor's events, "
    "reviewed before publication": (
        "Bozze dei testi prodotto e bozze di traduzione degli eventi di quel venditore, "
        "controllate prima della pubblicazione"
    ),
    "Product data and event texts only; no customer data; no contact fields": (
        "Solo dati di prodotto e testi degli eventi; nessun dato dei clienti; "
        "nessun campo di contatto"
    ),
}


@pytest.mark.parametrize("msgid", sorted(COUNSEL_IT))
def test_the_italian_vendor_provider_texts_are_counsels_wording_exactly(msgid: str) -> None:
    if "it" not in dict(settings.LANGUAGES):
        pytest.skip("language not enabled in this run")
    with translation.override("it"):
        assert translation.gettext(msgid) == COUNSEL_IT[msgid]


def test_the_two_tables_each_have_their_own_lead() -> None:
    html, language = _page("gemini")
    first_lead = (
        "These providers process personal data on our behalf, as our processors under "
        "Article 28 GDPR."
    )
    second_lead = (
        "A vendor may connect an AI provider of its own choice, with its own access key, to "
        "draft its product texts and to translate its events. That provider works for the "
        "vendor under their own contract: it is not our sub-processor. We only pass the "
        "vendor's requests on and keep its access key encrypted. No customer data and no "
        "contact details are sent."
    )
    with translation.override(language):
        h2 = escape(translation.gettext(H2))
        lead1 = translation.gettext(first_lead)  # template literals are not escaped
        lead2 = translation.gettext(second_lead)
    first, second = html.split(h2)
    assert lead1 in first
    assert lead2 not in first
    assert lead2 in second
    assert lead1 not in second


def test_the_vendor_provider_purpose_and_data_are_pinned_in_english() -> None:
    entry = _ai_vendor()
    assert str(entry.purpose) == (
        "Draft product texts and draft translations of that vendor's events, "
        "reviewed before publication"
    )
    assert str(entry.data) == (
        "Product data and event texts only; no customer data; no contact fields"
    )


def test_every_register_entry_is_verified_by_the_owner_or_counsel() -> None:
    """Stays red on purpose (lane-a, 2026-12-01): the provider locations and safeguards were
    filled in by an agent. Flip `verified` on each entry once the owner or counsel confirms."""
    pending = [e.key for e in subprocessors.REGISTER if not e.verified]
    assert pending == [], f"pending owner/counsel verification: {pending}"
