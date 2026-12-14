"""SEO.21: the Merchant items of one (country, language) pair, from real vendors, tax rates and
shipping tables. Needs human tax review: the prices are compared with the tax engine's own."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.catalog.models import Product
from apps.catalog.tests.factories import (
    ProductFactory,
    ProductImageFactory,
    ProductTranslationFactory,
    VariantFactory,
)
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.seo import feed_exclusion_engine as exclusion
from apps.seo.feed_pair_engine import PairSpec
from apps.seo.merchant_items import (
    CURRENCY_MISMATCH,
    FEED_EXCLUSION,
    IMAGE_FLOOR_NOTICE,
    NO_PRICE,
    NO_SHIPPING_FOR_WEIGHT,
    NO_SHIPPING_METHOD,
    NO_TEXT,
    NO_WEIGHT,
    NOT_LISTED,
    PairItems,
    merchant_items,
)
from apps.seo.tests.factories import FeedExclusionFactory, FeedPairFactory
from apps.seo.tests.integration.test_merchant_shipping_gross import _banded_vendor, _real_checkout
from apps.shipping.tests.factories import (
    ShippingMethodFactory,
    ShippingZoneFactory,
    WeightBandFactory,
)
from apps.tax.tests.factories import TaxRateFactory, VendorTaxProfileFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db
D = Decimal
SINCE = utc(2020, 1, 1)
TODAY = dt.date(2026, 12, 7)
IT, DE = ("IT", "it"), ("DE", "de")


@pytest.fixture(autouse=True)
def _platform_and_rates() -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=SINCE, country="IT")
    for country, rate in (("IT", "22"), ("DE", "19")):
        TaxRateFactory.create(
            country=country, category="standard", rate=D(rate), valid_from=SINCE, valid_to=None
        )
    for country, language in (IT, DE):
        FeedPairFactory.create(country=country, language=language, enabled=True)


def _vendor(kind: str = "oss", **kwargs: object) -> Vendor:
    vendor = VendorFactory.create(
        status=Vendor.Status.ACTIVE, sells_online=True, **{"country": "IT", **kwargs}
    )
    traits = {"oss": {"oss": True}, "domestic": {}, "flat": {"flat_rate": True}}
    if kind == "flat":
        VendorTaxProfileFactory.create(flat_rate=True, vendor=vendor, valid_from=SINCE)
    else:
        VendorTaxProfileFactory.create(vendor=vendor, valid_from=SINCE, **traits[kind])
    return vendor


def _ship(vendor: Vendor, countries: tuple[str, ...] = ("IT", "DE"), cost: str = "9.90") -> None:
    method = ShippingMethodFactory.create(
        vendor=vendor, zone=ShippingZoneFactory.create(countries=list(countries)), is_default=True
    )
    WeightBandFactory.create(method=method, cost_net=D(cost))


def _publish(
    product: Product, languages: tuple[str, ...] = ("it", "de"), *, cover: bool = True
) -> Product:
    if cover:
        ProductImageFactory.create(product=product, is_cover=True)
    for language in languages:
        ProductTranslationFactory.create(
            product=product,
            language=language,
            slug=f"p-{language}-{product.pk}",
            status="published",
        )
    return product


def _product(
    vendor: Vendor,
    languages: tuple[str, ...] = ("it", "de"),
    *,
    cover: bool = True,
    **kwargs: object,
) -> Product:
    values: dict[str, object] = {
        "status": Product.Status.PUBLISHED,
        "fiscal_category": "standard",
        "price_net": D("100.00"),
        "stock_qty": 5,
        "weight_kg": D("0.500"),
    }
    product = ProductFactory.create(vendor=vendor, **{**values, **kwargs})
    return _publish(product, languages, cover=cover)


def _sold(kind: str = "oss", **kwargs: Any) -> tuple[Vendor, Product]:
    vendor = _vendor(kind)
    _ship(vendor)
    return vendor, _product(vendor, **kwargs)


def _run(pair: tuple[str, str], **kwargs: Any) -> PairItems:
    return merchant_items(PairSpec(*pair), today=kwargs.pop("today", TODAY), **kwargs)


def _price(report: PairItems) -> str:
    (item,) = report.items
    return item.price


def test_an_oss_vendor_is_priced_at_each_destination_rate() -> None:
    _sold("oss")
    assert _price(_run(IT)) == "122.00 EUR"
    assert _price(_run(DE)) == "119.00 EUR"


def test_a_domestic_only_vendor_is_priced_at_its_own_rate_in_every_pair() -> None:
    """Also an OSS vendor under the OSS threshold (it is not registered: domestic profile)."""
    _sold("domestic")
    assert _price(_run(IT)) == _price(_run(DE)) == "122.00 EUR"


def test_a_flat_rate_vendor_charges_no_vat_anywhere() -> None:
    _sold("flat")
    assert _price(_run(IT)) == _price(_run(DE)) == "100.00 EUR"


def test_an_rf20_vendor_follows_the_regime_rule_of_its_profile() -> None:
    vendor = _vendor("domestic", fiscal_regime="RF20")
    _ship(vendor)
    _product(vendor)
    assert _price(_run(IT)) == _price(_run(DE)) == "122.00 EUR"


def test_an_item_carries_the_pair_the_vendor_id_and_the_current_price() -> None:
    vendor, _p = _sold("oss")
    for pair in (IT, DE):
        (item,) = _run(pair).items
        assert (item.feed_label, item.content_language) == pair
        assert item.external_seller_id == str(vendor.public_id)


def test_a_variant_item_follows_its_stock_and_links_to_its_public_id() -> None:
    vendor = _vendor()
    _ship(vendor)
    parent = _product(vendor, kind=Product.Kind.VARIABLE)
    out = VariantFactory.create(
        product=parent, stock_qty=0, stock_status="out_of_stock", is_default=True
    )
    (item,) = _run(IT).items
    assert item.availability == "out_of_stock"
    assert f"variant={out.public_id}" in item.link
    assert item.item_group_id == str(parent.public_id)


def test_the_link_is_plain_for_one_price_and_names_the_country_for_a_destination_price() -> None:
    _sold("domestic")
    (plain,) = _run(DE).items
    assert "?" not in plain.link
    _sold("oss")
    named = [i for i in _run(DE).items if i.price == "119.00 EUR"]
    assert len(named) == 1
    assert named[0].link.endswith("?country=DE")
    assert "?" not in next(i.link for i in _run(DE).items if i.price == "122.00 EUR")


def test_a_vendor_with_no_method_to_a_country_has_no_item_there_and_is_counted() -> None:
    vendor = _vendor()
    _ship(vendor, countries=("IT",))
    _product(vendor)
    report = _run(DE)
    assert report.items == []
    assert report.left_out == {NO_SHIPPING_METHOD: 1}
    assert len(_run(IT).items) == 1


def test_an_item_in_another_currency_than_checkout_is_left_out_and_counted() -> None:
    _sold()
    report = _run(IT, charge_currency="USD")
    assert (report.items, report.left_out) == ([], {CURRENCY_MISMATCH: 1})


def test_the_shipping_of_a_two_kilo_product_is_the_checkout_quote_for_it() -> None:
    vendor, _method, (product,) = _banded_vendor("2.000")
    _publish(product)
    product.refresh_from_db()
    (item,) = _run(IT).items
    (entry,) = item.shipping
    assert entry.country == "IT"
    assert entry.price == _real_checkout(vendor, "IT", "00100", product=product)
    assert entry.weight_kg == D("2.000")


def test_an_excluded_product_is_left_out_and_counted_with_its_reason() -> None:
    _, product = _sold()
    FeedExclusionFactory.create(product=product, mode=exclusion.NEVER)
    report = _run(IT)
    assert (report.items, report.left_out) == ([], {FEED_EXCLUSION: 1})
    assert report.detail == {exclusion.REASON_NEVER: 1}


def test_a_small_cover_is_a_notice_before_the_deadline_and_a_leave_out_after() -> None:
    _, product = _sold()
    image = product.images.get(is_cover=True).image
    type(image).objects.filter(pk=image.pk).update(width=400, height=400)
    before = _run(IT, today=dt.date(2027, 1, 30))
    assert len(before.items) == 1
    assert before.notices == {IMAGE_FLOOR_NOTICE: 1}
    after = _run(IT, today=dt.date(2027, 1, 31))
    assert after.items == []
    assert after.detail == {exclusion.REASON_IMAGE_FLOOR: 1}


def _vendor_without_profile(**kwargs: object) -> Vendor:
    return VendorFactory.create(
        status=Vendor.Status.ACTIVE, sells_online=True, **{"country": "IT", **kwargs}
    )


def _profiles(vendor: Vendor, switch: dt.datetime, first: str, then: str) -> None:
    """Two profile versions: `first` until `switch`, `then` from it (the OSS threshold)."""
    traits = {"domestic": {}, "oss": {"oss": True}}
    VendorTaxProfileFactory.create(
        vendor=vendor, valid_from=SINCE, valid_to=switch, **traits[first]
    )
    VendorTaxProfileFactory.create(vendor=vendor, valid_from=switch, **traits[then])


def test_under_the_oss_threshold_the_origin_rate_applies_in_every_pair() -> None:
    """Spec 05: a vendor not yet over the EUR 10,000 EU threshold is `domestic_only` today; the
    OSS version that starts when it crosses the threshold is not applied before its date."""
    vendor = _vendor_without_profile(country="DE")
    _profiles(vendor, timezone.now() + dt.timedelta(days=30), "domestic", "oss")
    _ship(vendor)
    _product(vendor)
    assert _price(_run(IT)) == _price(_run(DE)) == "119.00 EUR"  # DE, the origin, not IT


def test_over_the_oss_threshold_the_destination_rate_applies() -> None:
    vendor = _vendor_without_profile(country="DE")
    _profiles(vendor, timezone.now() - dt.timedelta(days=30), "domestic", "oss")
    _ship(vendor)
    _product(vendor)
    assert _price(_run(IT)) == "122.00 EUR"
    assert _price(_run(DE)) == "119.00 EUR"


def test_a_rate_reduced_in_one_country_only_is_used_in_that_pair_only() -> None:
    """Test data: the `reduced` category keeps the standard level in IT and is reduced in DE."""
    for country, rate in (("IT", "22"), ("DE", "7")):
        TaxRateFactory.create(
            country=country, category="reduced", rate=D(rate), valid_from=SINCE, valid_to=None
        )
    oss, product = _sold("oss", fiscal_category="reduced")
    domestic = _vendor("domestic")
    _ship(domestic)
    _product(domestic, fiscal_category="reduced")
    assert sorted(i.price for i in _run(IT).items) == ["122.00 EUR", "122.00 EUR"]
    assert sorted(i.price for i in _run(DE).items) == ["107.00 EUR", "122.00 EUR"]
    (item,) = [i for i in _run(DE).items if i.external_seller_id == str(oss.public_id)]
    (entry,) = item.shipping
    assert entry.price == D("10.59")  # 9.90 + 7 %: shipping follows the goods
    assert entry.price == _real_checkout(oss, "DE", "10115", product=product)


def test_each_variant_is_priced_at_its_own_override() -> None:
    vendor = _vendor("oss")
    _ship(vendor)
    parent = _product(vendor, kind=Product.Kind.VARIABLE)
    cheap = VariantFactory.create(
        product=parent, stock_qty=3, price_net_override=D("80.00"), is_default=True
    )
    plain = VariantFactory.create(product=parent, stock_qty=3)
    for pair, prices in ((IT, ("97.60", "122.00")), (DE, ("95.20", "119.00"))):
        by_variant = {
            v.public_id: next(i.price for i in _run(pair).items if f"={v.public_id}" in i.link)
            for v in (cheap, plain)
        }
        assert by_variant == {
            cheap.public_id: f"{prices[0]} EUR",
            plain.public_id: f"{prices[1]} EUR",
        }


def test_a_product_without_a_text_in_the_language_counts_each_of_its_items() -> None:
    vendor = _vendor()
    _ship(vendor)
    _product(vendor, ("it",))
    parent = _product(vendor, ("it",), kind=Product.Kind.VARIABLE)
    for _ in range(3):
        VariantFactory.create(product=parent, stock_qty=1)
    report = _run(DE)
    assert (report.items, report.left_out) == ([], {NO_TEXT: 4})  # 1 product + 3 variants
    assert len(_run(IT).items) == 4


def test_a_product_without_a_cover_is_not_listed_and_counted() -> None:
    vendor = _vendor()
    _ship(vendor)
    _product(vendor, cover=False)
    report = _run(IT)
    assert (report.items, report.left_out) == ([], {NOT_LISTED: 1})


def test_a_product_without_a_rate_in_the_pair_country_is_left_out_as_no_price() -> None:
    """No `reduced` rate for DE: neither the goods nor the shipping that follows them has a
    price there, so the item is `no_price` in (DE, de) and listed in (IT, it)."""
    TaxRateFactory.create(
        country="IT", category="reduced", rate=D("10"), valid_from=SINCE, valid_to=None
    )
    _sold(fiscal_category="reduced")
    report = _run(DE)
    assert (report.items, report.left_out) == ([], {NO_PRICE: 1})
    assert _price(_run(IT)) == "110.00 EUR"


def test_a_vendor_without_a_tax_profile_is_counted_as_no_price() -> None:
    """No tax decision: the goods and the shipping cannot be priced. The report says so, not
    `no_shipping_method` (the vendor ships there)."""
    vendor = _vendor_without_profile()
    _ship(vendor)
    _product(vendor)
    for pair in (IT, DE):
        report = _run(pair)
        assert (report.items, report.left_out) == ([], {NO_PRICE: 1})


def test_a_product_heavier_than_every_band_is_left_out_not_listed_without_shipping() -> None:
    """The method prices up to 5 kg and asks for a quote above (the default policy): checkout has
    no price for an 8 kg parcel, so the item is left out and counted, never listed bare."""
    vendor, light = _sold()
    _product(vendor, weight_kg=D("8.000"))
    for pair in (IT, DE):
        report = _run(pair)
        (item,) = report.items
        assert item.id == f"mpmv-{light.public_id}"
        assert item.shipping
        assert report.left_out == {NO_SHIPPING_FOR_WEIGHT: 1}


def test_a_product_without_a_weight_is_left_out_and_counted() -> None:
    vendor, _light = _sold()
    _product(vendor, weight_kg=None)
    report = _run(IT)
    assert len(report.items) == 1
    assert report.left_out == {NO_WEIGHT: 1}


def test_a_vendor_whose_only_product_has_no_weight_is_counted_as_no_weight() -> None:
    _sold(weight_kg=None)
    report = _run(IT)
    assert (report.items, report.left_out) == ([], {NO_WEIGHT: 1})


def _queries(total: int) -> int:
    with CaptureQueriesContext(connection) as ctx:
        report = _run(DE)
    assert len(report.items) == total
    return len(ctx)


def test_the_query_count_does_not_grow_with_the_vendors() -> None:
    for country, rate in (("IT", "10"), ("DE", "7")):
        TaxRateFactory.create(
            country=country, category="reduced", rate=D(rate), valid_from=SINCE, valid_to=None
        )
    _sold("oss")
    one = _queries(1)
    _sold("oss")
    vendor, _p = _sold("domestic")
    _product(vendor, fiscal_category="reduced", weight_kg=D("2.000"))  # a second category
    assert _queries(4) == one
