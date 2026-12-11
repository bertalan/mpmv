"""SHP.17: the vendor's free-shipping threshold is compared with the package's CONSUMER GROSS
goods total (VAT included, before any coupon), per package, each line at its own rate, `>=`. A
business buyer on net prices meets it on the same goods as a consumer.
"""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest

from apps.cart.models import Cart
from apps.cart.tests.factories import CartFactory, CartLineFactory
from apps.catalog.models import Product
from apps.catalog.tests.factories import ProductFactory
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.orders import checkout, engine
from apps.shipping.tests.factories import (
    ShippingMethodFactory,
    ShippingMethodTranslationFactory,
    ShippingZoneFactory,
    WeightBandFactory,
)
from apps.tax import engine as tax
from apps.tax.models import TaxRate
from apps.tax.tests.factories import TaxRateFactory, VatValidationFactory, VendorTaxProfileFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

D = Decimal
NOW = dt.datetime(2027, 3, 1, 10, 0, tzinfo=dt.UTC)
CTX = AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM)
ADDRESS = {"line1": "1 Via Test", "city": "Roma", "postcode": "00100", "country": "IT"}


@pytest.fixture(autouse=True)
def tax_setup() -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=utc(2026, 1, 1), country="IT")
    for country, category, rate in (
        ("IT", tax.STANDARD, "22"),
        ("IT", tax.REDUCED, "10"),
        ("DE", tax.STANDARD, "19"),
    ):
        TaxRateFactory.create(
            country=country, category=category, rate=D(rate), valid_from=utc(2027, 1, 1)
        )


def vendor(threshold: str, *, countries: tuple[str, ...] = ("IT",), oss: bool = False) -> Vendor:
    """An active Italian vendor, one IT/DE method 0-5 kg 9.90 net, free from `threshold`."""
    found = VendorFactory.create(status=Vendor.Status.ACTIVE, country="IT", sells_online=True)
    VendorTaxProfileFactory.create(vendor=found, valid_from=utc(2027, 1, 1), oss=oss)
    method = ShippingMethodFactory.create(
        vendor=found,
        zone=ShippingZoneFactory.create(countries=list(countries)),
        is_default=True,
        free_shipping_threshold=D(threshold),
    )
    ShippingMethodTranslationFactory.create(method=method, name="Standard", status="published")
    WeightBandFactory.create(method=method, from_kg=D("0"), to_kg=D("5"), cost_net=D("9.90"))
    return found


def add(cart: Cart, owner: Vendor, price: str, quantity: int = 1, **fields: Any) -> Product:
    values: dict[str, Any] = {
        "vendor": owner,
        "status": Product.Status.PUBLISHED,
        "price_net": D(price),
        "stock_qty": 100,
        "weight_kg": D("0.500"),
        **fields,
    }
    product = ProductFactory.create(**values)
    CartLineFactory.create(cart=cart, product=product, quantity=quantity, added_price_net=D(price))
    return product


def preview(cart: Cart, address: dict[str, Any] | None = None, **kwargs: Any) -> Any:
    return checkout.build_checkout(cart, address or ADDRESS, now=NOW, **kwargs)


def shipping_of(cart: Cart, address: dict[str, Any] | None = None, **kwargs: Any) -> list[Decimal]:
    result = checkout.build_checkout(cart, address or ADDRESS, now=NOW, **kwargs)
    return [p.totals.shipping_net for p in result.packages if p.totals is not None]


def test_a_net_below_the_threshold_with_a_gross_above_it_ships_free() -> None:
    """Net 42.00 is 51.24 gross at 22%: free from 50.00 (the net comparison charged 9.90)."""
    cart = CartFactory.create()
    add(cart, vendor("50.00"), "42.00")
    assert shipping_of(cart) == [D("0.00")]


def test_a_gross_below_the_threshold_pays() -> None:
    cart = CartFactory.create()
    add(cart, vendor("50.00"), "40.97")  # 40.97 + 9.01 = 49.98
    assert shipping_of(cart) == [D("9.90")]


def test_a_gross_exactly_at_the_threshold_is_free() -> None:
    cart = CartFactory.create()
    add(cart, vendor("50.00"), "40.98")  # 40.98 + 9.02 = 50.00
    assert shipping_of(cart) == [D("0.00")]


def test_mixed_rates_are_summed_per_line_at_each_rate() -> None:
    """20.00 at 22% (24.40) and 20.00 at 10% (22.00): 46.40 gross."""
    cart = CartFactory.create()
    seller = vendor("46.40")
    add(cart, seller, "20.00")
    add(cart, seller, "20.00", fiscal_category=Product.FiscalCategory.REDUCED)
    assert shipping_of(cart) == [D("0.00")]
    other = CartFactory.create()
    seller = vendor("46.41")
    add(other, seller, "20.00")
    add(other, seller, "20.00", fiscal_category=Product.FiscalCategory.REDUCED)
    assert shipping_of(other) == [D("9.90")]


def test_two_packages_are_compared_each_on_its_own() -> None:
    """Two vendors at 30.00 net (36.60 gross) against 50.00: both pay, not 73.20 together."""
    cart = CartFactory.create()
    add(cart, vendor("50.00"), "30.00")
    add(cart, vendor("50.00"), "30.00")
    assert shipping_of(cart) == [D("9.90"), D("9.90")]


def test_a_reverse_charge_business_is_compared_on_the_destination_consumer_rate() -> None:
    """An OSS vendor to Germany: the consumer gross is at the German 19%, not the vendor's 22%.
    42.00 net is 49.98 (paid below 50.00, though the vendor's rate would give 51.24) and 42.02
    net is exactly 50.00 (free). The business and the consumer get the same outcome."""
    de = {**ADDRESS, "country": "DE", "postcode": "10115"}
    vat = VatValidationFactory.create(country="DE", result=tax.VAT_VALID, checked_at=NOW)
    for net, expected in (("42.00", D("9.90")), ("42.02", D("0.00"))):
        cart = CartFactory.create()
        add(cart, vendor("50.00", countries=("IT", "DE"), oss=True), net)
        assert shipping_of(cart, de, customer_vat=vat) == [expected]
        assert shipping_of(cart, de) == [expected]


def test_a_missing_consumer_rate_charges_shipping_and_never_blocks_the_sale() -> None:
    """The reverse-charge decision needs no German rate, the consumer one does: with none in
    force the threshold is not met, the package stays ready and pays shipping."""
    cart = CartFactory.create()
    add(cart, vendor("1.00", countries=("IT", "DE"), oss=True), "100.00")
    TaxRate.objects.filter(country="DE").delete()
    de = {**ADDRESS, "country": "DE", "postcode": "10115"}
    vat = VatValidationFactory.create(country="DE", result=tax.VAT_VALID, checked_at=NOW)
    result = checkout.build_checkout(cart, de, now=NOW, customer_vat=vat)
    (package,) = result.packages
    assert package.state == engine.READY
    assert package.totals is not None
    assert package.totals.shipping_net == D("9.90")


def test_the_gross_is_summed_per_line_not_rounded_on_the_total() -> None:
    """Two lines of 0.05 net at 10%: 0.06 + 0.06 = 0.12 per line (0.11 on the total)."""
    cart = CartFactory.create()
    seller = vendor("0.12")
    add(cart, seller, "0.05", fiscal_category=Product.FiscalCategory.REDUCED)
    add(cart, seller, "0.05", fiscal_category=Product.FiscalCategory.REDUCED)
    assert shipping_of(cart) == [D("0.00")]
