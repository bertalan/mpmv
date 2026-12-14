"""TAX.9: the cart tax simulator service (`apps.tax.simulator`).

Checkout parity is proven through the API (`apps/api/tests/integration/test_v1_tax_simulate.py`,
which may import the checkout); here: input checks, the date, the simulated VAT number status and
that nothing is written.
"""

import datetime as dt
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.tax import engine
from apps.tax.models import VatValidation
from apps.tax.simulator import BUSINESS, Buyer, SimLine, simulate_cart_tax
from apps.tax.tests.factories import TaxRateFactory, VendorTaxProfileFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

D = Decimal


@pytest.fixture(autouse=True)
def tax_setup() -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=utc(2020, 1, 1), country="IT")
    TaxRateFactory.create(
        country="IT",
        category=engine.STANDARD,
        rate=D("20"),
        valid_from=utc(2020, 1, 1),
        valid_to=utc(2025, 1, 1),
    )
    TaxRateFactory.create(
        country="IT",
        category=engine.STANDARD,
        rate=D("22"),
        valid_from=utc(2025, 1, 1),
        open_ended=True,
    )


def vendor() -> Vendor:
    found = VendorFactory.create(status=Vendor.Status.ACTIVE, country="IT")
    VendorTaxProfileFactory.create(vendor=found, valid_from=utc(2020, 1, 1))
    return found


def line(owner: Vendor, price: str = "10.00", quantity: int = 1) -> SimLine:
    return SimLine(owner, engine.STANDARD, D(price), quantity)


def test_a_line_is_taxed_and_rounded_half_up() -> None:
    result = simulate_cart_tax([line(vendor(), "0.25", 1)], Buyer("IT"))
    (package,) = result.packages
    (taxed,) = package.lines
    assert (taxed.net, taxed.tax, taxed.decision.rate) == (D("0.25"), D("0.06"), D("22"))
    assert result.customer_tax_status == "b2c"


def test_the_date_picks_the_rate_valid_then() -> None:
    owner = vendor()
    old = simulate_cart_tax([line(owner)], Buyer("IT"), on=dt.date(2024, 6, 1))
    assert old.packages[0].lines[0].decision.rate == D("20")
    assert old.at.date() == dt.date(2024, 6, 1)


def test_shipping_follows_the_goods() -> None:
    owner = vendor()
    result = simulate_cart_tax([line(owner)], Buyer("IT"), shipping={owner.pk: D("5.00")})
    (portion,) = result.packages[0].shipping_portions
    assert (portion.net, portion.tax) == (D("5.00"), D("1.10"))
    assert result.packages[0].tax_total == D("3.30")


def test_a_simulated_vat_answer_is_never_saved() -> None:
    owner = vendor()
    buyer = Buyer("DE", customer=BUSINESS, vat_status=engine.VAT_VALID, vat_number="123456789")
    TaxRateFactory.create(country="DE", category=engine.STANDARD, rate=D("19"), open_ended=True)
    result = simulate_cart_tax([line(owner)], buyer)
    assert result.customer_tax_status == "b2b"
    assert result.packages[0].lines[0].decision.reason == engine.REASON_REVERSE_CHARGE
    assert not VatValidation.objects.exists()


@pytest.mark.parametrize(
    ("buyer", "field"),
    [
        (Buyer("XX"), "country"),
        (Buyer("IT", customer="robot"), "customer"),
        (Buyer("IT", vat_status="maybe"), "vat_status"),
        (Buyer("DE", customer=BUSINESS, vat_status=engine.VAT_VALID), "vat_number"),
    ],
)
def test_invalid_input_names_the_field(buyer: Buyer, field: str) -> None:
    with pytest.raises(ValidationError) as caught:
        simulate_cart_tax([line(vendor())], buyer)
    assert field in caught.value.message_dict


def test_no_lines_and_negative_shipping_are_refused() -> None:
    with pytest.raises(ValidationError):
        simulate_cart_tax([], Buyer("IT"))
    owner = vendor()
    with pytest.raises(ValidationError):
        simulate_cart_tax([line(owner)], Buyer("IT"), shipping={owner.pk: D("-1")})
