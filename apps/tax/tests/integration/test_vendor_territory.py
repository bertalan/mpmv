"""TAX.14: the tax context carries the vendor's territory, read from the vendor's registered
office against the territory table (D-26.3, CMP.28). Madeira (`PT-MA`, 22% standard) is seeded
by `tax/0009`, the Canary Islands (`ES-CN`, outside the VAT area) by `tax/0006`."""

from decimal import Decimal

import pytest

from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.tax import engine, prices, services
from apps.tax.models import TaxRate, Territory
from apps.tax.tests.factories import TaxRateFactory, VendorTaxProfileFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = [pytest.mark.django_db, pytest.mark.keep_seeded_territories]

AT = utc(2027, 6, 1)
D = Decimal


def rate(country: str, value: str) -> None:
    TaxRateFactory.create(
        country=country,
        category=engine.STANDARD,
        rate=D(value),
        valid_from=utc(2027, 1, 1),
        valid_to=None,
    )


def vendor_in(country: str, postcode: str) -> Vendor:
    vendor = VendorFactory.create(country=country, registered_postal_code=postcode)
    VendorTaxProfileFactory.create(vendor=vendor, oss=True, valid_from=utc(2027, 1, 1))
    return vendor


@pytest.fixture(autouse=True)
def setup() -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=utc(2026, 1, 1), country="IT")
    rate("PT", "23")
    rate("IT", "22")


def test_the_vendor_territory_comes_from_the_territory_table() -> None:
    ctx = services.build_tax_context(vendor_in("PT", "9050-100"), destination_country="PT", at=AT)
    assert ctx.vendor_territory == "PT-MA"


def test_without_its_territory_row_a_madeira_postcode_is_no_territory() -> None:
    """Not a postcode guess: only the table makes a postcode a territory."""
    TaxRate.objects.filter(territory__code="PT-MA").delete()
    Territory.objects.filter(code="PT-MA").delete()
    ctx = services.build_tax_context(vendor_in("PT", "9050-100"), destination_country="PT", at=AT)
    assert ctx.vendor_territory is None


# Done when: a vendor established in Madeira selling to mainland Portugal and to Italy gets the
# rates of its own rules, and the blocking error is gone.
def test_a_madeira_vendor_sells_to_mainland_portugal_at_the_madeira_rate() -> None:
    ctx = services.build_tax_context(
        vendor_in("PT", "9050-100"),
        destination_country="PT",
        destination_postcode="1000-001",
        at=AT,
    )
    d = engine.resolve_goods_tax(ctx, engine.STANDARD)
    assert (d.rate, d.reason, d.country_of_taxation) == (
        D("22"),
        "domestic_vendor_country",
        "PT",
    )


def test_a_madeira_oss_vendor_sells_to_an_italian_consumer_at_the_italian_rate() -> None:
    ctx = services.build_tax_context(vendor_in("PT", "9050-100"), destination_country="IT", at=AT)
    d = engine.resolve_goods_tax(ctx, engine.STANDARD)
    assert (d.rate, d.reason, d.country_of_taxation) == (
        D("22"),
        "standard_destination",
        "IT",
    )


def test_a_mainland_portuguese_vendor_has_no_territory() -> None:
    ctx = services.build_tax_context(
        vendor_in("PT", "1000-001"),
        destination_country="PT",
        destination_postcode="1000-001",
        at=AT,
    )
    assert ctx.vendor_territory is None
    assert engine.resolve_goods_tax(ctx, engine.STANDARD).rate == D("23")


def test_a_vendor_in_the_canary_islands_is_still_blocked() -> None:
    """Outside the VAT area: CMP.28 refuses or reviews such a vendor; the engine fails closed."""
    rate("ES", "21")
    ctx = services.build_tax_context(vendor_in("ES", "35001"), destination_country="ES", at=AT)
    assert ctx.vendor_territory == "ES-CN"
    with pytest.raises(engine.UnresolvedTerritory):
        engine.resolve_goods_tax(ctx, engine.STANDARD)


def test_the_consumer_price_of_a_madeira_vendor_uses_the_madeira_rate() -> None:
    price = prices.consumer_price(
        D("100.00"),
        engine.STANDARD,
        vendor=vendor_in("PT", "9050-100"),
        country="PT",
        postcode="1000-001",
        at=AT,
    )
    assert (price.rate, price.gross) == (D("22"), D("122.00"))


def test_the_consumer_price_of_a_canary_islands_vendor_is_unavailable() -> None:
    rate("ES", "21")
    with pytest.raises(prices.PriceUnavailable):
        prices.consumer_price(
            D("100.00"),
            engine.STANDARD,
            vendor=vendor_in("ES", "35001"),
            country="ES",
            at=AT,
            postcode=None,
        )
