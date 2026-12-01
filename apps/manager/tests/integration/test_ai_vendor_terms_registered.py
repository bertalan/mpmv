"""ING.14 4/4: the Manager hands the CMP.42 text keys and version to the ingest gate."""

from apps.compliance import ai_vendor_terms as terms
from apps.ingest import provider_terms


def test_the_gate_uses_the_approved_text_keys_version_and_languages() -> None:
    registered = provider_terms.current()
    assert registered.version == terms.VERSION
    assert registered.article_key == terms.ARTICLE_KEY
    assert registered.liability_key == terms.LIABILITY_KEY
    assert set(registered.languages) == set(terms.LANGUAGES)
    assert registered.approved_languages == (terms.APPROVED_LANGUAGE,)
    assert registered.digest() == terms.text_digest()
