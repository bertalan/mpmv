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
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.cart.tests.factories import CartFactory, CartLineFactory
from apps.catalog.models import Product, Variant
from apps.catalog.tests.factories import ProductFactory, VariantFactory
from apps.core.postcodes import parse_postcode_pattern
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.orders import checkout
from apps.seo import feed_engine
from apps.seo.feed import feed_shipping
from apps.seo.merchant_shipping import (
    SKIP_NO_GOODS,
    SKIP_NO_WEIGHT,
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


def test_the_free_shipping_threshold_is_the_gross_amount_checkout_compares() -> None:
    """SHP.17: the threshold is compared with the consumer gross, so it is published as stored."""
    vendor = _vendor("standard")
    _method(vendor, "9.90", free_shipping_threshold=D("120.00"))
    entry = _entry(merchant_shipping_gross([vendor]), "IT")
    assert entry.entry.free_above == D("120.00")
    assert entry.free_above == D("120.00")  # compared with gross, never converted
    assert (entry.entry.goods_threshold, entry.price_free) == (D("120.00"), D("0.00"))


def test_the_free_price_of_a_surcharged_area_is_the_gross_surcharge_alone() -> None:
    vendor = _vendor("standard")
    method = _method(vendor, "9.90", free_shipping_threshold=D("120.00"))
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code="it-sardinia"),
        mode=shipping_engine.SURCHARGE,
        surcharge_type="fixed",
        surcharge=D("7.00"),
    )
    island = next(e for e in merchant_shipping_gross([vendor]).entries if e.entry.area_code)
    assert island.entry.free_above is None  # Merchant's own threshold would show 0.00 there
    assert (island.price, island.price_free) == (D("20.62"), D("8.54"))  # 16.90 and 7.00 + 22%


def test_the_query_count_does_not_grow_with_the_products_of_a_vendor() -> None:
    """The VAT categories a vendor's shipping follows are read once, each category once: the
    `Product` default ordering must not turn `distinct()` into one row per product."""
    vendor = _vendor("standard")
    _method(vendor, "9.90")

    def count(n: int) -> int:
        Product.objects.filter(vendor=vendor).delete()
        for _i in range(n):
            ProductFactory.create(
                vendor=vendor,
                fiscal_category="standard",
                status=Product.Status.PUBLISHED,
                weight_kg=D("0.500"),
            )
        with CaptureQueriesContext(connection) as ctx:
            merchant_shipping_gross([vendor])
        return len(ctx)

    assert count(5) == count(1)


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
    result = merchant_shipping_gross([vendor], weights={vendor.pk: [D("0.500")]})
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


def _real_checkout(
    vendor: Vendor,
    country: str,
    postcode: str,
    *,
    product: Product | None = None,
    variant: Variant | None = None,
) -> Decimal | None:
    """The shipping a consumer pays at checkout (net plus its VAT), None when it is not priced
    (a quote is needed or the package is blocked). With `product` (and `variant`) the cart holds
    that one item alone, as the feed prices it."""
    cart = CartFactory.create()
    for line in [product] if product else Product.objects.filter(vendor=vendor):
        # The item's real net price: checkout compares it with the free-shipping threshold.
        price = line.price_net
        if variant is not None and variant.price_net_override is not None:
            price = variant.price_net_override
        CartLineFactory.create(
            cart=cart, product=line, variant=variant, quantity=1, added_price_net=price
        )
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


def test_the_feed_threshold_and_price_match_checkout_around_the_threshold() -> None:
    """One 50.00 net product at 22% is 61.00 gross: free at a threshold of 61.00, paid at 61.01."""
    gross = D("61.00")
    for threshold, free in ((D("61.00"), True), (D("61.01"), False), (D("60.99"), True)):
        vendor = _vendor("standard")
        method = _default_method(vendor, "9.90", ("IT",))
        method.free_shipping_threshold = threshold
        method.save()
        entry = _entry(merchant_shipping_gross([vendor]), "IT")
        charged = _real_checkout(vendor, "IT", "00100")
        assert entry.free_above == threshold
        assert shipping_engine.free_shipping_applies(entry.free_above, gross) is free
        if free:
            assert charged == D("0.00")  # checkout waives it, so the feed threshold is reached
        else:
            assert charged == entry.price == D("12.08")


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
    assert {"07*", "08*", "09*"} <= set(country.entry.not_deliverable_postal_codes)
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


# --- Default treatments, Northern Ireland and overlaps: the feed against the real checkout.

# One representative postcode for every area the migrations seed (the next test keeps it complete).
REPRESENTATIVE = {
    "it-sardinia": ("IT", "07100"),
    "it-sicily": ("IT", "90100"),
    "it-minor-islands": ("IT", "80073"),
    "it-venice-lagoon": ("IT", "30121"),
    "it-livigno": ("IT", "23041"),
    "it-campione": ("IT", "22061"),
    "gb-highlands-islands": ("GB", "HS1 2AB"),
    "gb-northern-ireland": ("GB", NORTHERN_IRELAND),
    "es-balearic-islands": ("ES", "07001"),
    "es-canary-islands": ("ES", "35001"),
    "es-ceuta": ("ES", "51001"),
    "es-melilla": ("ES", "52001"),
    "fr-corsica": ("FR", "20000"),
    "fr-guadeloupe": ("FR", "97100"),
    "fr-martinique": ("FR", "97200"),
    "fr-guiana": ("FR", "97300"),
    "fr-reunion": ("FR", "97400"),
    "fr-mayotte": ("FR", "97600"),
    "gr-crete": ("GR", "71201"),
    "gr-aegean-islands": ("GR", "84100"),
    "gr-ionian-islands": ("GR", "49100"),
    "gr-sporades": ("GR", "37002"),
    "gr-saronic-islands": ("GR", "18010"),
    "gr-mount-athos": ("GR", "63086"),
    "pt-madeira": ("PT", "9000-001"),
    "pt-azores": ("PT", "9500-001"),
    "de-heligoland": ("DE", "27498"),
    "de-busingen": ("DE", "78266"),
    "fi-aland": ("FI", "22100"),
}
ZONES = ("IT", "GB", "ES", "FR", "GR", "PT", "DE", "FI")


def _all_standard_rates() -> None:
    for country in ("GB", "ES", "FR", "GR", "PT", "FI"):
        _rate(country, "standard", "20")


def _covers(entry: GrossMerchantShipping, postcode: str) -> bool:
    """The published codes of the gross entry (`BT*` for the Northern Ireland split lives here)."""
    return any(_pattern(code).matches(postcode) for code in entry.postal_codes)


def _pattern(code: str) -> Any:
    return parse_postcode_pattern(code.replace("-", "..") if "-" in code else code)


def _not_deliverable(entries: Sequence[GrossMerchantShipping], postcode: str) -> bool:
    return any(
        _pattern(code).matches(postcode)
        for e in entries
        for code in e.entry.not_deliverable_postal_codes
    )


def _shown(entry: GrossMerchantShipping, price_net: Decimal | None) -> Decimal:
    """The price the feed shows on `entry` for an item of net price `price_net`, through the feed's
    own conversion and rule (`feed_shipping`, `feed_engine.applicable_shipping`), so a feed that
    drops the free-shipping threshold fails here. The rule compares the GROSS price (SHP.17): the
    net price is taken to the gross at the entry's rate, as the buyer sees it."""
    converted = feed_shipping(entry)
    gross = None if price_net is None else engine.gross_amount(price_net, entry.vat_rate)
    (shown,) = feed_engine.applicable_shipping([converted], converted.weight_kg, gross)
    return shown.price


def _published_price(
    entries: Sequence[GrossMerchantShipping], postcode: str, price_net: Decimal | None = None
) -> Decimal | None:
    """What Merchant would show for `postcode`: the most specific entry, the area before the
    country, for an item of net price `price_net` (None: the full price)."""
    areas = [e for e in entries if e.entry.area_code and _covers(e, postcode)]
    groups = [e for e in entries if e.postal_codes and not e.entry.area_code]
    pool = areas or [e for e in groups if _covers(e, postcode)]
    pool = pool or [e for e in entries if not e.postal_codes]
    return max((_shown(e, price_net) for e in pool), default=None)


def test_the_representative_postcodes_cover_every_seeded_area() -> None:
    assert set(REPRESENTATIVE) == set(SpecialArea.objects.values_list("code", flat=True))


@pytest.mark.parametrize("code", sorted(REPRESENTATIVE))
def test_a_seeded_area_without_treatments_is_never_published_below_checkout(code: str) -> None:
    _all_standard_rates()
    country, postcode = REPRESENTATIVE[code]
    vendor = _vendor("standard")  # OSS, no treatment of any area
    _default_method(vendor, "10.00", ZONES)
    real = _real_checkout(vendor, country, postcode)
    result = merchant_shipping_gross([vendor])
    entries = _published(result, country)
    # No seeded area overlaps another and none is province-only: nothing is skipped.
    assert entries, f"{country} was dropped from the feed: {result.skipped}"
    if real is None:
        assert _not_deliverable(entries, postcode), "a quote at checkout, a price in the feed"
        assert all(not e.entry.area_code or not _covers(e, postcode) for e in entries)
    else:
        published = _published_price(entries, postcode)
        assert published is not None
        assert published >= real


def test_northern_ireland_by_default_is_not_deliverable_and_has_no_entry() -> None:
    _rate("GB", "standard", "20")
    vendor = _vendor("standard")
    _default_method(vendor, "10.00", ("IT", "GB"))
    british = _published(merchant_shipping_gross([vendor]), "GB")
    assert [e.postal_codes for e in british] == [()]
    assert "BT*" in british[0].entry.not_deliverable_postal_codes
    assert _real_checkout(vendor, "GB", NORTHERN_IRELAND) is None


def test_a_quote_only_northern_ireland_has_no_price_next_to_the_not_deliverable_code() -> None:
    _rate("GB", "standard", "20")
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT", "GB"))
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code="gb-northern-ireland"),
        mode=shipping_engine.QUOTE_ONLY,
    )
    british = _published(merchant_shipping_gross([vendor]), "GB")
    assert [e.postal_codes for e in british] == [()]
    assert "BT*" in british[0].entry.not_deliverable_postal_codes
    assert _real_checkout(vendor, "GB", NORTHERN_IRELAND) is None


def test_a_surcharged_northern_ireland_is_one_entry_at_the_checkout_price() -> None:
    _rate("GB", "standard", "20")
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT", "GB"))
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code="gb-northern-ireland"),
        mode=shipping_engine.SURCHARGE,
        surcharge_type="fixed",
        surcharge=D("5.00"),
    )
    british = _published(merchant_shipping_gross([vendor]), "GB")
    belfast = [e for e in british if e.postal_codes == ("BT*",)]
    assert [e.price for e in belfast] == [D("18.00")]
    assert belfast[0].price == _real_checkout(vendor, "GB", NORTHERN_IRELAND)
    assert next(e for e in british if e.postal_codes == ()).price == D("10.00")


def test_an_explicit_indicative_treatment_is_not_a_price() -> None:
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT",))
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code="it-sardinia"),
        mode=shipping_engine.INDICATIVE,
        surcharge_type="fixed",
        surcharge=D("5.00"),
    )
    entries = _published(merchant_shipping_gross([vendor]), "IT")
    assert all(not e.entry.area_code for e in entries)
    assert _not_deliverable(entries, "07100")
    assert _real_checkout(vendor, "IT", "07100") is None


def test_a_priced_area_under_a_quote_area_that_wins_is_not_published() -> None:
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT",))
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code="it-sardinia"),
        mode=shipping_engine.QUOTE_ONLY,
    )
    remote = SpecialAreaFactory.create(
        code="sardinia-remote", countries=["IT"], postcode_patterns=["07*"]
    )
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=remote,
        mode=shipping_engine.SURCHARGE,
        surcharge_type="fixed",
        surcharge=D("5.00"),
    )
    result = merchant_shipping_gross([vendor])
    assert _real_checkout(vendor, "IT", "07100") is None  # the island wins: a quote
    assert all(not e.entry.area_code for e in result.entries)
    entries = _published(result, "IT")
    assert not entries or _not_deliverable(entries, "07100")


MAINLAND = {
    "IT": "00100",
    "GB": "SW1A 1AA",
    "ES": "28001",
    "FR": "75001",
    "GR": "10431",
    "PT": "1000-001",
    "DE": "10115",
    "FI": "00100",
}


@pytest.mark.parametrize("country", sorted(MAINLAND))
def test_a_mainland_postcode_of_every_country_is_published_at_the_checkout_price(
    country: str,
) -> None:
    _all_standard_rates()
    vendor = _vendor("standard")
    _default_method(vendor, "10.00", ZONES)
    entries = _published(merchant_shipping_gross([vendor]), country)
    assert entries, f"{country} was dropped from the feed"
    real = _real_checkout(vendor, country, MAINLAND[country])
    assert real is not None
    published = _published_price(entries, MAINLAND[country])
    assert published is not None
    if country == "PT":
        # The country entry also covers Madeira (22% against 20%): above checkout, never below.
        assert published >= real
    else:
        assert published == real


def test_a_tax_territory_with_a_higher_rate_never_leaves_the_country_entry_below_checkout() -> None:
    """Madeira keeps its own 22% while the country is at 20%, and the shipping area is gone:
    the country entry must cover the territory, as the feed has no other entry for it."""
    _rate("PT", "standard", "20")
    vendor = _vendor("standard")
    _default_method(vendor, "10.00", ("IT", "PT"))
    SpecialArea.objects.filter(code="pt-madeira").delete()
    real = _real_checkout(vendor, "PT", "9000-001")
    assert real == D("12.20")
    country = [
        e for e in _published(merchant_shipping_gross([vendor]), "PT") if not e.entry.area_code
    ]
    assert country
    assert max(e.price for e in country) >= real


def _surcharge(method: ShippingMethod, code: str, amount: str) -> None:
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code=code),
        mode=shipping_engine.SURCHARGE,
        surcharge_type="fixed",
        surcharge=D(amount),
    )


def _zone_postcodes(method: ShippingMethod, *patterns: str) -> None:
    method.zone.postcode_patterns = list(patterns)
    method.zone.save()


def test_a_zone_prefix_shorter_than_a_surcharged_range_area_is_priced_like_checkout() -> None:
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT",))
    _surcharge(method, "it-sicily", "5.00")  # 90000..98999
    _zone_postcodes(method, "91*")
    (entry,) = _published(merchant_shipping_gross([vendor]), "IT")
    assert entry.price == _real_checkout(vendor, "IT", "91100") == D("18.30")


def test_a_zone_prefix_inside_madeira_is_priced_like_checkout() -> None:
    _rate("PT", "standard", "23")
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("PT",))
    _surcharge(method, "pt-madeira", "5.00")  # 9000..9499
    _zone_postcodes(method, "90*")
    real = _real_checkout(vendor, "PT", "9000-001")
    assert real == D("18.30")
    entries = _published(merchant_shipping_gross([vendor]), "PT")
    assert _published_price(entries, "9000-001") == D("18.45")


def test_a_zone_prefix_inside_a_range_that_is_as_wide_still_works() -> None:
    _rate("GR", "standard", "20")
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("GR",))
    _surcharge(method, "gr-crete", "5.00")  # 70..74
    _zone_postcodes(method, "71*")
    (entry,) = _published(merchant_shipping_gross([vendor]), "GR")
    assert entry.price == _real_checkout(vendor, "GR", "71201") == D("18.00")


@pytest.mark.parametrize(
    ("zone", "postcode", "azores", "expected"),
    [
        ("9*", "9000-001", None, "12.20"),
        ("90*", "9000-001", None, "12.20"),
        ("95*", "9500-001", "25", "12.50"),
        ("9000..9499", "9000-001", None, "12.20"),
    ],
)
def test_a_postal_code_group_reaches_the_tax_territories_its_patterns_hold(
    zone: str, postcode: str, azores: str | None, expected: str
) -> None:
    _rate("PT", "standard", "20")
    if azores:
        TaxRate.objects.filter(territory__code="PT-AZ").update(rate=D(azores))
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("PT",))
    SpecialArea.objects.filter(code__in=("pt-madeira", "pt-azores")).delete()
    _zone_postcodes(method, zone)
    real = _real_checkout(vendor, "PT", postcode)
    assert real == D(expected)
    entries = _published(merchant_shipping_gross([vendor]), "PT")
    assert _published_price(entries, postcode) == D(expected)


def test_a_zone_pattern_inside_an_untreated_area_is_priced_like_checkout() -> None:
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT",))
    SpecialAreaFactory.create(code="staff-41", countries=["IT"], postcode_patterns=["41*"])
    _zone_postcodes(method, "41*", "42*")
    entries = _published(merchant_shipping_gross([vendor]), "IT")
    for postcode in ("41100", "42100"):
        assert _real_checkout(vendor, "IT", postcode) == D("12.20")
        assert _published_price(entries, postcode) == D("12.20")


def test_a_mixed_zone_with_an_untreated_extra_vat_area_is_priced_only_where_checkout_prices() -> (
    None
):
    vendor = _vendor("standard")
    method = _default_method(vendor, "10.00", ("IT",))
    _zone_postcodes(method, "22061", "20*")  # 22061 is Campione d'Italia, outside the EU VAT area
    entries = _published(merchant_shipping_gross([vendor]), "IT")
    assert _real_checkout(vendor, "IT", "20100") == D("12.20")
    assert _published_price(entries, "20100") == D("12.20")
    assert _real_checkout(vendor, "IT", "22061") is None
    assert _not_deliverable(entries, "22061")


# --- Owner decision 2026-12-07: the feed shows what checkout charges, per product weight. ------


def _banded_vendor(*weights: str) -> tuple[Vendor, ShippingMethod, list[Product]]:
    """A vendor with one product per weight and a method of two bands: 0-5 kg at 10.50 and
    5-30 kg at 40.00 net (22% VAT: 12.81 and 48.80 gross)."""
    vendor = _vendor()
    products = [
        ProductFactory.create(
            vendor=vendor,
            fiscal_category="standard",
            status=Product.Status.PUBLISHED,
            price_net=D("50.00"),
            stock_qty=10,
            weight_kg=D(weight),
        )
        for weight in weights
    ]
    method = _method(vendor, "10.50", is_default=True)
    method.bands.all().delete()
    WeightBandFactory.create(method=method, from_kg=D("0"), to_kg=D("5"), cost_net=D("10.50"))
    WeightBandFactory.create(method=method, from_kg=D("5"), to_kg=D("30"), cost_net=D("40.00"))
    return vendor, method, products


def _feed_price(
    result: GrossMerchantExport,
    weight: str,
    country: str = "IT",
    postcode: str = "00100",
    price_net: Decimal | None = None,
) -> Decimal | None:
    """The feed value of an item of `weight` kg and net price `price_net`: the entries priced at
    that weight only."""
    entries = [e for e in _published(result, country) if e.entry.weight_kg == D(weight)]
    return _published_price(entries, postcode, price_net)


def test_a_light_product_in_a_wide_band_is_the_checkout_price_not_the_band_top() -> None:
    vendor, _m, (light,) = _banded_vendor("0.500")
    result = merchant_shipping_gross([vendor])
    assert _feed_price(result, "0.500") == D("12.81")  # not 48.80, the price of the band top
    assert _feed_price(result, "0.500") == _real_checkout(vendor, "IT", "00100", product=light)
    assert {e.entry.weight_kg for e in result.entries} == {D("0.500")}


def test_a_heavy_product_is_the_checkout_price_of_its_own_band() -> None:
    vendor, _m, (light, heavy) = _banded_vendor("0.500", "12.000")
    result = merchant_shipping_gross([vendor])
    assert _feed_price(result, "12.000") == D("48.80")
    assert _feed_price(result, "12.000") == _real_checkout(vendor, "IT", "00100", product=heavy)
    assert _feed_price(result, "0.500") == _real_checkout(vendor, "IT", "00100", product=light)


def test_a_variant_weight_override_is_priced_at_the_override() -> None:
    vendor, _m, (product,) = _banded_vendor("0.500")
    product.kind = Product.Kind.VARIABLE
    product.save()
    variant = VariantFactory.create(product=product, weight_kg_override=D("12.000"), stock_qty=10)
    plain = VariantFactory.create(
        product=product, stock_qty=10
    )  # no override: the product's weight
    result = merchant_shipping_gross([vendor])
    assert _feed_price(result, "12.000") == D("48.80")
    assert _feed_price(result, "12.000") == _real_checkout(
        vendor, "IT", "00100", product=product, variant=variant
    )
    assert _feed_price(result, "0.500") == _real_checkout(
        vendor, "IT", "00100", product=product, variant=plain
    )


def test_a_variant_price_over_the_threshold_ships_free_like_checkout() -> None:
    """The variant's own net price (override, else the product's) meets the threshold."""
    vendor, method, (product,) = _banded_vendor("0.500")
    method.free_shipping_threshold = D("100.00")
    method.save()
    product.kind = Product.Kind.VARIABLE
    product.save()
    rich = VariantFactory.create(product=product, price_net_override=D("150.00"), stock_qty=10)
    plain = VariantFactory.create(product=product, stock_qty=10)  # the product's 50.00
    result = merchant_shipping_gross([vendor])
    free = _real_checkout(vendor, "IT", "00100", product=product, variant=rich)
    paid = _real_checkout(vendor, "IT", "00100", product=product, variant=plain)
    assert _feed_price(result, "0.500", price_net=D("150.00")) == free == D("0.00")
    assert _feed_price(result, "0.500", price_net=D("50.00")) == paid == D("12.81")


def test_the_feed_free_shipping_threshold_equals_checkouts_around_a_gross_threshold() -> None:
    """SHP.17: both compare the GROSS goods value with the stored threshold. At 22% VAT, net
    49.99, 50.00 and 50.01 are gross 60.99, 61.00 and 61.01: against 61.00 the first pays the
    band (12.81) and the other two ship free, in the feed and at checkout alike."""
    vendor, method, (product,) = _banded_vendor("0.500")
    method.free_shipping_threshold = D("61.00")
    method.save()
    result = merchant_shipping_gross([vendor])
    for net, expected in (("49.99", "12.81"), ("50.00", "0.00"), ("50.01", "0.00")):
        product.price_net = D(net)
        product.save()
        charged = _real_checkout(vendor, "IT", "00100", product=product)
        assert _feed_price(result, "0.500", price_net=D(net)) == charged == D(expected)


def test_a_product_without_weight_is_reported_and_gets_no_shipping() -> None:
    vendor, _m, (_light, bare) = _banded_vendor("0.500", "0.100")
    bare.weight_kg = None
    bare.save()
    zero = ProductFactory.create(
        vendor=vendor,
        fiscal_category="standard",
        status=Product.Status.PUBLISHED,
        weight_kg=D("0"),
    )
    result = merchant_shipping_gross([vendor])
    assert {e.entry.weight_kg for e in result.entries} == {D("0.500")}
    assert sorted(s.detail for s in result.skipped if s.reason == SKIP_NO_WEIGHT) == sorted(
        [f"product {bare.pk}", f"product {zero.pk}"]
    )
    assert _real_checkout(vendor, "IT", "00100", product=bare) is None  # a quote at checkout too


def test_a_weight_beyond_the_last_band_is_a_quote_at_checkout_and_not_priced_in_the_feed() -> None:
    vendor, _m, (_light, huge) = _banded_vendor("0.500", "45.000")
    result = merchant_shipping_gross([vendor])
    assert _feed_price(result, "45.000") is None
    assert _real_checkout(vendor, "IT", "00100", product=huge) is None
    assert (shipping_engine.SKIP_WEIGHT_NOT_PRICED, "IT") in {
        (s.reason, s.country) for s in result.skipped
    }


def _treat(method: ShippingMethod, code: str, **fields: Any) -> None:
    SpecialAreaTreatmentFactory.create(
        method=method, area=SpecialArea.objects.get(code=code), **fields
    )


def test_feed_equals_checkout_for_every_product_country_and_area_sampled() -> None:
    """Property-style parity: for each product of a vendor, each country and each seeded area
    (surcharged per kg, a fixed surcharge, quote-only, or left at the default), the feed value of
    the product is what checkout charges for it alone, or both give no price. The method has a
    free-shipping threshold of 100.00 net: products at 50.00 stay under it, at 150.00 over it."""
    _all_standard_rates()
    vendor, method, products = _banded_vendor("0.350", "4.900", "5.000", "12.000", "29.999")
    for weight in ("0.350", "12.000", "29.999"):
        products.append(
            ProductFactory.create(
                vendor=vendor,
                fiscal_category="standard",
                status=Product.Status.PUBLISHED,
                price_net=D("150.00"),
                stock_qty=10,
                weight_kg=D(weight),
            )
        )
    method.free_shipping_threshold = D("100.00")
    method.save()
    zone = method.zone
    zone.countries = list(ZONES)
    zone.save()
    surcharges = {
        "it-sardinia": {"surcharge_type": "per_kg", "surcharge": D("0.75")},
        "es-balearic-islands": {"surcharge_type": "fixed", "surcharge": D("4.00")},
        "fr-corsica": {"surcharge_type": "percent", "surcharge": D("15")},
        "gb-highlands-islands": {"surcharge_type": "per_kg", "surcharge": D("1.10")},
    }
    for code, fields in surcharges.items():
        _treat(method, code, mode=shipping_engine.SURCHARGE, **fields)
    _treat(method, "it-sicily", mode=shipping_engine.QUOTE_ONLY)
    result = merchant_shipping_gross([vendor])
    assert result.entries
    compared = free = 0
    for product in products:
        weight = str(product.weight_kg)
        for code, (country, postcode) in sorted(REPRESENTATIVE.items()):
            real = _real_checkout(vendor, country, postcode, product=product)
            entries = [e for e in _published(result, country) if e.entry.weight_kg == D(weight)]
            if real is None:
                assert _not_deliverable(entries, postcode), (weight, code)
                continue
            shown = _published_price(entries, postcode, product.price_net)
            assert shown == real, (weight, product.price_net, code)
            compared += 1
            free += real == 0
        for country, postcode in (("IT", "00100"), ("DE", "10115"), ("FR", "75001")):
            real = _real_checkout(vendor, country, postcode, product=product)
            shown = _feed_price(result, weight, country, postcode, product.price_net)
            assert shown == real, (weight, product.price_net, country)
            compared += 1
            free += real == 0
    assert compared >= 45  # the rest are quotes at checkout, asserted not deliverable
    assert free >= 9, free  # the threshold is exercised: 0.00 at checkout and in the feed
