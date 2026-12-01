"""ORD.42: on the checkout details form a province the postcode contradicts is a field error the
customer must correct, unless they confirm the address as written (the seller then quotes the
shipping); where the platform has no postcode-to-province table the province is informative
only. Customer text uses the informal register (docs/dev/translations.md, "Tone")."""

import re
import secrets

import pytest
from django.utils import translation

from apps.orders import engine
from apps.orders.ui import present
from apps.orders.ui.forms import CheckoutDetailsForm


def details(**fields: str) -> dict[str, str]:
    return {
        "email": f"{secrets.token_hex(4)}@example.com",
        "full_name": "Test Buyer",
        "line1": "Via Test 1",
        "city": "Test",
        "country": "IT",
        **fields,
    }


@pytest.mark.parametrize(
    ("postcode", "state"),
    [("20100", "SS"), ("07100", "MI"), ("07100", "it-mi")],
)
def test_a_contradicting_province_is_a_field_error(postcode: str, state: str) -> None:
    form = CheckoutDetailsForm(details(postcode=postcode, state=state))
    assert not form.is_valid()
    assert list(form.errors) == ["state"]


@pytest.mark.parametrize(
    ("country", "postcode", "state"),
    [
        ("IT", "07100", "SS"),
        ("IT", "20121", "MI"),
        ("IT", "20121", ""),
        ("IT", "20121", "Milano"),  # a name, not a code: informative only
        ("DE", "10115", "SS"),  # no table for the country: the postcode rules
    ],
)
def test_an_agreeing_or_unchecked_province_passes(country: str, postcode: str, state: str) -> None:
    form = CheckoutDetailsForm(details(country=country, postcode=postcode, state=state))
    assert form.is_valid(), form.errors
    assert form.cleaned_data["address_confirmed"] is False


def test_the_customer_can_confirm_an_address_the_table_does_not_know() -> None:
    form = CheckoutDetailsForm(details(postcode="20100", state="SS", address_confirmed="on"))
    assert form.is_valid(), form.errors
    assert form.cleaned_data["address_confirmed"] is True


def test_a_confirmation_without_a_mismatch_is_not_kept() -> None:
    form = CheckoutDetailsForm(details(postcode="20121", state="MI", address_confirmed="on"))
    assert form.is_valid(), form.errors
    assert form.cleaned_data["address_confirmed"] is False


# The formal register in each language: pronouns and formal imperatives.
FORMAL = {
    "it": re.compile(r"\b(Lei|Suo|Sua|Controlli|Corregga|Spunti|La preghiamo)\b"),
    "de": re.compile(r"\b(Sie|Ihnen|Ihre?[mnrs]?)\b"),
    "fr": re.compile(r"\b(vous|votre|vos)\b|\b\w+ez\b", re.IGNORECASE),
    "es": re.compile(r"\b(usted|su|Corrija|Revise|Marque)\b"),
}


def customer_texts() -> list[str]:
    form = CheckoutDetailsForm(details(postcode="20100", state="SS"))
    form.is_valid()
    field = form.fields["address_confirmed"]
    mismatch = engine.Block(code=engine.ADDRESS_MISMATCH, message="")
    return [
        str(form.errors["state"][0]),
        str(field.label),
        str(field.help_text),
        present.block_message(mismatch),
    ]


@pytest.mark.parametrize("language", ["it", "de", "fr", "es"])
def test_the_customer_texts_are_translated_and_informal(language: str) -> None:
    with translation.override("en"):
        english = customer_texts()
    with translation.override(language):
        texts = customer_texts()
    for text, source in zip(texts, english, strict=True):
        assert text != source, f"untranslated in {language}: {source!r}"
        assert not FORMAL[language].search(text), f"formal register in {language}: {text!r}"
