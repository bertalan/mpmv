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

from apps.cart.tests.factories import CartFactory, CartLineFactory
from apps.catalog.models import Product
from apps.catalog.tests.factories import ProductFactory
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.orders import checkout
from apps.seo.merchant_shipping import (
    SKIP_NO_GOODS,
    SKIP_TAX_UNAVAILABLE,
    GrossMerchantExport,
    GrossMerchantShipping,
    merchant_shipping_gross,
)
from apps.shipping import engine as shipping_engine
from apps.shipping.models import ShippingMethod, SpecialArea
from apps.shipping.tests.factories import (
    ShippingMethodFactory,
    ShippingZoneFactory,
    SpecialAreaFactory,
    SpecialAreaTreatmentFactory,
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


def _vendor(*categories: str, exempt: bool = False, domestic: bool = False) -> Vendor:
    vendor = VendorFactory.create(status=Vendor.Status.ACTIVE, country="IT", sells_online=True)
    if exempt:
        VendorTaxProfileFactory.create(vendor=vendor, art74=True, valid_from=SINCE)
    elif domestic:
        VendorTaxProfileFactory.create(vendor=vendor, valid_from=SINCE)
    else:
        VendorTaxProfileFactory.create(vendor=vendor, oss=True, valid_from=SINCE)
    for category in categories:
        ProductFactory.create(
            vendor=vendor,
            fiscal_category=category,
            status=Product.Status.PUBLISHED,
            price_net=D("50.00"),
            stock_qty=10,
            weight_kg=D("0.500"),
        )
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
    # Only DE is reported: its IT entry is published, so SEO.3 sees which country was dropped.
    assert [(s.reason, s.country) for s in result.skipped] == [(SKIP_TAX_UNAVAILABLE, "DE")]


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


# --- The real checkout (`orders.checkout.build_checkout`) is the reference, not a rebuilt one.

ADDRESS = {"line1": "1 Test Street", "city": "Testville"}
NORTHERN_IRELAND = "BT1 1AA"
COMMISSION = {
    "rule_id": "default",
    "version": 1,
    "percent": "10.00",
    "base": "net_goods",
    "fee_percent": "0.00",
    "fee_fixed": "0.00",
    "fee_base": "gross_paid",
}


def _real_checkout(vendor: Vendor, country: str, postcode: str) -> Decimal | None:
    """The shipping a consumer pays at checkout (net plus its VAT), None when it is not priced
    (a quote is needed or the package is blocked)."""
    cart = CartFactory.create()
    for product in Product.objects.filter(vendor=vendor):
        CartLineFactory.create(cart=cart, product=product, quantity=1, added_price_net=D("50.00"))
    address = {**ADDRESS, "country": country, "postcode": postcode}
    preview = checkout.build_checkout(
        cart, address, email="buyer@example.com", commission_snapshots={vendor.pk: COMMISSION}
    )
    package = preview.packages[0]
    if package.state != "ready":
        return None
    option = next(o for o in package.shipping_options if o.key == package.selected_shipping)
    assert option.tax is not None
    return option.net + option.tax


def _published(result: GrossMerchantExport, country: str) -> list[GrossMerchantShipping]:
    return [e for e in result.entries if e.entry.country == country]


def _first_band(method: ShippingMethod, cost: str) -> None:
    method.bands.all().delete()
    WeightBandFactory.create(method=method, from_kg=D("0"), to_kg=D("30"), cost_net=D(cost))


def _default_method(vendor: Vendor, cost: str, countries: Sequence[str]) -> ShippingMethod:
    method = _method(vendor, cost, countries=countries, is_default=True)
    _first_band(method, cost)
    return method


def _price_northern_ireland_normally(method: ShippingMethod) -> None:
    """The seeded Northern Ireland area is quote-only by default; a zero surcharge prices it at
    the method's rate, as a vendor that ships there does."""
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code="gb-northern-ireland"),
        mode=shipping_engine.SURCHARGE,
        surcharge_type="fixed",
    )


def test_the_real_checkout_agrees_with_the_feed_for_a_standard_vendor() -> None:
    vendor = _vendor("standard")
    _default_method(vendor, "9.90", ("IT",))
    entry = _entry(merchant_shipping_gross([vendor]), "IT")
    assert entry.price == _real_checkout(vendor, "IT", "00100") == D("12.08")


def test_northern_ireland_has_its_own_entry_priced_like_checkout() -> None:
    _rate("GB", "standard", "20")
    vendor = _vendor("standard")  # an OSS vendor: Great Britain 0%, Northern Ireland the EU rules
    _price_northern_ireland_normally(_default_method(vendor, "10.00", ("IT", "GB")))
    british = _published(merchant_shipping_gross([vendor]), "GB")
    country = next(e for e in british if e.postal_codes == ())
    belfast = next(e for e in british if e.postal_codes == ("BT*",))
    assert (country.price, belfast.price) == (D("10.00"), D("12.00"))
    assert country.price == _real_checkout(vendor, "GB", "SW1A 1AA")
    assert belfast.price == _real_checkout(vendor, "GB", NORTHERN_IRELAND) == D("12.00")
    assert belfast.vat_rate == D("20.0000")
    assert country.vat_rate == D("0")


def test_a_domestic_vendor_has_no_northern_ireland_entry_when_the_price_is_the_same() -> None:
    _rate("GB", "standard", "20")
    vendor = _vendor("standard", domestic=True)
    _default_method(vendor, "10.00", ("IT", "DE"))
    german = _published(merchant_shipping_gross([vendor]), "DE")
    assert [(e.postal_codes, e.price) for e in german] == [((), D("12.20"))]
    assert german[0].price == _real_checkout(vendor, "DE", "10115")  # the vendor country's rate


def test_a_zone_of_belfast_postcodes_is_priced_for_northern_ireland() -> None:
    _rate("GB", "standard", "20")
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("GB",))
    _price_northern_ireland_normally(method)
    zone = method.zone
    zone.postcode_patterns = ["BT*"]
    zone.save()
    (entry,) = _published(merchant_shipping_gross([vendor]), "GB")
    assert (entry.postal_codes, entry.price) == (("BT*",), D("12.00"))
    assert entry.price == _real_checkout(vendor, "GB", NORTHERN_IRELAND)


def test_a_wide_prefix_that_can_include_belfast_is_never_priced_below_it() -> None:
    _rate("GB", "standard", "20")
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("GB",))
    _price_northern_ireland_normally(method)
    method.zone.postcode_patterns = ["B*"]
    method.zone.save()
    (entry,) = _published(merchant_shipping_gross([vendor]), "GB")
    assert entry.price >= _real_checkout(vendor, "GB", NORTHERN_IRELAND)  # type: ignore[operator]


def test_an_export_destination_is_at_the_checkout_price() -> None:
    vendor = _vendor("standard")
    _default_method(vendor, "10.00", ("IT", "CH"))
    swiss = _entry(merchant_shipping_gross([vendor]), "CH")
    assert (swiss.price, swiss.vat_rate) == (D("10.00"), D("0"))
    assert swiss.price == _real_checkout(vendor, "CH", "8001")


def test_a_free_band_is_zero_with_no_vat() -> None:
    vendor = _vendor("standard")
    _default_method(vendor, "0.00", ("IT",))
    entry = _entry(merchant_shipping_gross([vendor]), "IT")
    assert entry.price == _real_checkout(vendor, "IT", "00100") == D("0.00")


def test_an_outside_vat_territory_area_is_priced_like_checkout() -> None:
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT",))
    area = SpecialArea.objects.get(code="it-livigno")
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=area,
        mode=shipping_engine.SURCHARGE,
        surcharge_type="fixed",
        surcharge=D("5.00"),
    )
    result = merchant_shipping_gross([vendor])
    livigno = next(e for e in result.entries if e.entry.area_code == "it-livigno")
    assert livigno.postal_codes == ("23041",)
    assert livigno.price == _real_checkout(vendor, "IT", "23041") == D("15.00")  # no VAT there
    rome = next(e for e in result.entries if not e.entry.area_code)
    assert rome.price == _real_checkout(vendor, "IT", "00100") == D("12.20")


def test_a_surcharged_island_is_published_at_the_surcharged_gross_price() -> None:
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT",))
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code="it-sardinia"),
        mode=shipping_engine.SURCHARGE,
        surcharge_type="fixed",
        surcharge=D("7.00"),
    )
    result = merchant_shipping_gross([vendor])
    island = next(e for e in result.entries if e.entry.area_code == "it-sardinia")
    assert island.postal_codes == ("07*", "08*", "09*")
    assert island.price == _real_checkout(vendor, "IT", "07100") == D("20.74")  # 17.00 + 22%
    assert island.free_above is None
    assert _entry(result, "IT").price == _real_checkout(vendor, "IT", "00100")


def test_a_quote_only_island_is_not_deliverable_and_checkout_asks_for_a_quote() -> None:
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT",))
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code="it-sardinia"),
        mode=shipping_engine.QUOTE_ONLY,
    )
    country = _entry(merchant_shipping_gross([vendor]), "IT")
    assert country.entry.not_deliverable_postal_codes == ("07*", "08*", "09*")
    assert _real_checkout(vendor, "IT", "07100") is None  # no price at checkout either


def test_a_province_only_area_skips_the_country_never_publishes_below_checkout() -> None:
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT",))
    area = SpecialAreaFactory.create(
        code="prov-only", countries=["IT"], postcode_patterns=[], states=["NU"]
    )
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=area,
        mode=shipping_engine.SURCHARGE,
        surcharge_type="fixed",
        surcharge=D("5.00"),
    )
    result = merchant_shipping_gross([vendor])
    assert result.entries == ()
    assert [(s.reason, s.country) for s in result.skipped] == [
        (shipping_engine.SKIP_AREA_PROVINCE, "IT")
    ]
