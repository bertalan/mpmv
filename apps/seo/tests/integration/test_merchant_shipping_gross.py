"""SHP.11: the Merchant shipping price is what the consumer pays at checkout (VAT included).

Each test compares the feed with the checkout's own tax path (`build_tax_context`,
`resolve_goods_tax`, `resolve_shipping_tax`) for the same vendor tax position, destination and
goods. The rule is "never below checkout"; a single-rate package is exactly equal.
Needs human tax review.
"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest

from apps.catalog.tests.factories import ProductFactory
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.seo.merchant_shipping import (
    SKIP_NO_GOODS,
    SKIP_TAX_UNAVAILABLE,
    GrossMerchantExport,
    GrossMerchantShipping,
    merchant_shipping_gross,
)
from apps.shipping.models import ShippingMethod
from apps.shipping.tests.factories import (
    ShippingMethodFactory,
    ShippingZoneFactory,
    WeightBandFactory,
)
from apps.tax import engine
from apps.tax.models import TaxRate
from apps.tax.services import build_tax_context
from apps.tax.tests.factories import TaxRateFactory, VendorTaxProfileFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

SINCE = utc(2020, 1, 1)
D = Decimal


@dataclass(frozen=True)
class Charge:
    net: Decimal


def _rate(country: str, category: str, value: str) -> None:
    TaxRateFactory.create(
        country=country, category=category, rate=D(value), valid_from=SINCE, valid_to=None
    )


@pytest.fixture(autouse=True)
def _platform_and_rates() -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=SINCE, country="IT")
    _rate("IT", "standard", "22")
    _rate("IT", "reduced", "10")
    _rate("DE", "standard", "19")


def _vendor(*categories: str, exempt: bool = False) -> Vendor:
    vendor = VendorFactory.create(country="IT")
    if exempt:
        VendorTaxProfileFactory.create(vendor=vendor, art74=True, valid_from=SINCE)
    else:
        VendorTaxProfileFactory.create(vendor=vendor, oss=True, valid_from=SINCE)
    for category in categories:
        product = ProductFactory.create(vendor=vendor, fiscal_category=category)
        type(product).objects.filter(pk=product.pk).update(status="published")
    return vendor


def _method(
    vendor: Vendor, cost: str, *, countries: Sequence[str] = ("IT",), **kwargs: Any
) -> ShippingMethod:
    zone = ShippingZoneFactory.create(countries=list(countries))
    method = ShippingMethodFactory.create(vendor=vendor, zone=zone, **kwargs)
    WeightBandFactory.create(method=method, cost_net=D(cost))
    return method


def _checkout_total(
    vendor: Vendor, country: str, goods: Sequence[tuple[str, str]], net: Decimal
) -> Decimal:
    """What checkout charges for `net` shipping of `goods` ((category, net amount) pairs)."""
    ctx = build_tax_context(vendor, destination_country=country)
    decided = [
        (D(amount), engine.resolve_goods_tax(ctx, engine.tax_category(category)))
        for category, amount in goods
    ]
    portions = engine.resolve_shipping_tax(ctx, decided, Charge(net))
    return net + sum((p.tax for p in portions), start=D("0"))


def _entry(result: GrossMerchantExport, country: str) -> GrossMerchantShipping:
    return next(e for e in result.entries if e.entry.country == country)


def test_a_standard_rate_vendor_is_published_at_the_checkout_total() -> None:
    vendor = _vendor("standard")
    _method(vendor, "9.90", countries=("IT", "DE"))
    result = merchant_shipping_gross([vendor])
    italy, germany = _entry(result, "IT"), _entry(result, "DE")
    assert italy.price == D("12.08")  # 9.90 + 22% (2.178 rounds to 2.18)
    assert italy.price == _checkout_total(vendor, "IT", [("standard", "40.00")], D("9.90"))
    assert germany.price == D("11.78")  # the destination's rate, 19%
    assert germany.price == _checkout_total(vendor, "DE", [("standard", "40.00")], D("9.90"))
    assert (italy.entry.price_net, italy.vat_rate) == (D("9.90"), D("22.0000"))


def test_a_reduced_rate_vendor_is_published_at_the_reduced_checkout_total() -> None:
    vendor = _vendor("reduced")
    _method(vendor, "9.90")
    entry = _entry(merchant_shipping_gross([vendor]), "IT")
    assert entry.price == D("10.89")
    assert entry.price == _checkout_total(vendor, "IT", [("reduced", "40.00")], D("9.90"))


def test_an_exempt_vendor_adds_no_vat_like_checkout() -> None:
    vendor = _vendor("standard", exempt=True)
    _method(vendor, "9.90")
    entry = _entry(merchant_shipping_gross([vendor]), "IT")
    assert (entry.price, entry.vat_rate) == (D("9.90"), D("0"))
    assert entry.price == _checkout_total(vendor, "IT", [("standard", "40.00")], D("9.90"))


def test_a_mixed_rate_vendor_is_never_below_checkout_for_any_basket() -> None:
    vendor = _vendor("standard", "reduced")
    _method(vendor, "9.90")
    entry = _entry(merchant_shipping_gross([vendor]), "IT")
    baskets = [
        [("standard", "40.00")],
        [("reduced", "40.00")],
        [("standard", "40.00"), ("reduced", "40.00")],
        [("standard", "1.00"), ("reduced", "99.00")],
        [("standard", "99.00"), ("reduced", "1.00")],
    ]
    totals = [_checkout_total(vendor, "IT", basket, D("9.90")) for basket in baskets]
    assert entry.price == D("12.08")  # the highest rate of the vendor's goods
    assert all(entry.price >= total for total in totals)
    assert max(totals) == entry.price  # and the all-standard basket is exactly equal


def test_the_free_shipping_threshold_is_converted_at_the_same_rate() -> None:
    vendor = _vendor("standard")
    _method(vendor, "9.90", free_shipping_threshold=D("120.00"))
    entry = _entry(merchant_shipping_gross([vendor]), "IT")
    assert entry.entry.free_above_net == D("120.00")
    assert entry.free_above == D("146.40")


def test_a_half_cent_of_vat_rounds_up() -> None:
    vendor = _vendor("standard")
    _method(vendor, "0.50")
    TaxRate.objects.filter(country="IT", category="standard").update(rate=D("21"))
    assert _entry(merchant_shipping_gross([vendor]), "IT").price == D("0.61")  # 0.105 -> 0.11


def test_a_changed_tax_rate_changes_the_export() -> None:
    vendor = _vendor("standard")
    _method(vendor, "10.00")
    assert _entry(merchant_shipping_gross([vendor]), "IT").price == D("12.20")
    TaxRate.objects.filter(country="IT", category="standard").update(rate=D("25"))
    assert _entry(merchant_shipping_gross([vendor]), "IT").price == D("12.50")


def test_a_missing_rate_skips_the_entry_never_net_or_zero() -> None:
    vendor = _vendor("reduced")
    _method(vendor, "9.90", countries=("IT", "DE"))  # no DE reduced rate exists
    result = merchant_shipping_gross([vendor])
    assert [e.entry.country for e in result.entries] == ["IT"]
    assert [s.reason for s in result.skipped] == [SKIP_TAX_UNAVAILABLE]


def test_a_vendor_without_published_goods_has_no_vat_to_follow() -> None:
    vendor = _vendor()
    _method(vendor, "9.90")
    result = merchant_shipping_gross([vendor])
    assert result.entries == ()
    assert [s.reason for s in result.skipped] == [SKIP_NO_GOODS]


def test_the_date_selects_the_rate_table_and_no_operator_means_no_price() -> None:
    vendor = _vendor("standard")
    _method(vendor, "10.00")
    past = dt.datetime(2019, 1, 1, tzinfo=dt.UTC)
    result = merchant_shipping_gross([vendor], at=past)
    assert result.entries == ()
    assert [s.reason for s in result.skipped] == [SKIP_TAX_UNAVAILABLE]
