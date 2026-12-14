"""SHP.8: the shipping health report renders without English source text (it, de, fr, es)."""

import pytest

from apps.cart import engine
from apps.core.i18n import configured_languages
from apps.core.services import render_email
from apps.shipping import engine as shipping

_SENTENCES = (
    "Daily shipping health check",
    "Active vendors with no shipping method",
    "Published products without a weight",
    "Shipping health check",
    "And 3 more",
)


@pytest.mark.parametrize("language", ["it", "de", "fr", "es"])
def test_the_report_has_no_english_source_sentence(language: str) -> None:
    if language not in configured_languages():
        pytest.skip(f"{language} is not a configured language")
    many = tuple(
        shipping.Finding(shipping.VENDORS_WITHOUT_ZONES, f"vendor:{n}", f"V{n}")
        for n in range(engine.MAX_HEALTH_ITEMS + 3)
    )
    rendered = render_email(
        "shipping.health_report",
        language,
        engine.health_email_context(shipping.HealthReport(many)),
    )
    for sentence in _SENTENCES:
        for part in (rendered.subject, rendered.text_body, rendered.html_body):
            assert sentence not in part, (language, sentence)
    assert f'lang="{language}"' in rendered.html_body
    assert "Correggi" not in rendered.text_body  # staff text uses the formal register
