"""ORD.42: on the checkout details form a province the postcode contradicts is a field error the
customer must correct; where the platform has no postcode-to-province table the province is
informative only."""

import secrets

import pytest
from django.utils import translation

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


@pytest.mark.parametrize("language", ["it", "de", "fr", "es"])
def test_the_field_error_is_translated(language: str) -> None:
    with translation.override("en"):
        form = CheckoutDetailsForm(details(postcode="20100", state="SS"))
        form.is_valid()
        english = form.errors["state"][0]
    with translation.override(language):
        form = CheckoutDetailsForm(details(postcode="20100", state="SS"))
        form.is_valid()
        assert form.errors["state"][0] != english
