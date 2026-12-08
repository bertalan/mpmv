"""SEO.3: the Google feed of a language, from real products, tax rates and shipping tables.
Needs human tax review: the price is compared with the tax engine's own consumer price."""

from decimal import Decimal
from typing import Any

import pytest
from defusedxml import ElementTree
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.catalog.models import Product, ProductTranslation
from apps.catalog.tests.factories import ProductFactory, ProductTranslationFactory
from apps.core.i18n import primary_language
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.seo.feed import google_feed_xml
from apps.shipping.models import SpecialArea
from apps.shipping.tests.factories import (
    ShippingMethodFactory,
    ShippingZoneFactory,
    SpecialAreaTreatmentFactory,
    WeightBandFactory,
)
from apps.tax.tests.factories import TaxRateFactory, VendorTaxProfileFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db
D = Decimal
NS = {"g": "http://base.google.com/ns/1.0"}
SINCE = utc(2020, 1, 1)


@pytest.fixture(autouse=True)
def _platform() -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=SINCE, country="IT")
    TaxRateFactory.create(
        country="IT", category="standard", rate=D("22"), valid_from=SINCE, valid_to=None
    )


@pytest.fixture
def vendor() -> Vendor:
    found = VendorFactory.create(country="IT", status=Vendor.Status.ACTIVE)
    VendorTaxProfileFactory.create(vendor=found, oss=True, valid_from=SINCE)
    return found


def _product(vendor: Vendor, languages: tuple[str, ...] = ("en",), **kwargs: object) -> Product:
    kwargs.setdefault("status", Product.Status.PUBLISHED)
    item = ProductFactory.create(vendor=vendor, **kwargs)
    for language in languages:
        ProductTranslationFactory.create(
            product=item, language=language, slug=f"p-{language}-{item.pk}", status="published"
        )
    return item


def _ships(vendor: Vendor, cost: str = "9.90", **kwargs: Any) -> Any:
    """A default method to Italy, 0-5 kg at `cost` net: every 0.5 kg factory product ships."""
    method = ShippingMethodFactory.create(
        vendor=vendor, zone=ShippingZoneFactory.create(countries=["IT"]), **kwargs
    )
    WeightBandFactory.create(method=method, from_kg=D("0"), to_kg=D("5"), cost_net=D(cost))
    return method


def _items(language: str) -> list[Any]:
    return list(ElementTree.fromstring(google_feed_xml(language).encode()).iterfind("channel/item"))


def test_a_buyable_product_is_listed_with_the_gross_price_and_its_identifiers(
    vendor: Vendor,
) -> None:
    _ships(vendor)
    item = _product(
        vendor, price_net=D("10.00"), gtin="4006381333931", mpn="MUG-1", legacy_wp_id_en=4412
    )
    (found,) = _items("en")
    assert found.findtext("g:price", namespaces=NS) == "12.20 EUR"  # 10.00 + 22%
    assert found.findtext("g:id", namespaces=NS) == "4412"
    assert found.findtext("g:gtin", namespaces=NS) == "4006381333931"
    assert found.findtext("g:mpn", namespaces=NS) == "MUG-1"
    assert str(found.findtext("link")).endswith(f"/p-en-{item.pk}/")


def test_the_vendor_sku_is_never_the_mpn(vendor: Vendor) -> None:
    _ships(vendor)
    item = _product(vendor, mpn="")
    (found,) = _items("en")
    assert found.find("g:mpn", NS) is None
    assert item.sku not in google_feed_xml("en")


@pytest.mark.parametrize("mode", ["on_request", "catalog_only"])
def test_a_product_not_sold_online_is_not_in_the_feed(vendor: Vendor, mode: str) -> None:
    _product(vendor, sales_mode=mode)
    assert _items("en") == []


def test_italian_lists_only_products_with_a_published_italian_text(vendor: Vendor) -> None:
    main = primary_language()  # the primary language lists every product (`it` under it,de)
    _ships(vendor)
    both = _product(vendor, tuple(dict.fromkeys((main, "it"))), legacy_wp_id_it=991)
    _product(vendor, (main,))
    draft = _product(vendor, (main,))
    if main != "it":
        ProductTranslationFactory.create(
            product=draft, language="it", slug="bozza", status="machine"
        )
    assert len(_items(main)) == 3
    italian = _items("it")
    assert len(italian) == (3 if main == "it" else 1)
    assert "991" in [e.findtext("g:id", namespaces=NS) for e in italian]
    assert ProductTranslation.objects.filter(product=both, language="it").exists()


def test_a_product_the_tax_engine_cannot_price_is_left_out_not_listed_net(
    vendor: Vendor,
) -> None:
    _product(vendor, fiscal_category="reduced")  # no reduced rate configured
    assert _items("en") == []


def test_shipping_is_the_gross_entry_of_the_weight_band(vendor: Vendor) -> None:
    _product(vendor, weight_kg=D("0.500"))
    zone = ShippingZoneFactory.create(countries=["IT"])
    method = ShippingMethodFactory.create(vendor=vendor, zone=zone)
    WeightBandFactory.create(method=method, cost_net=D("9.90"))
    (found,) = _items("en")
    assert found.findtext("g:shipping/g:price", namespaces=NS) == "12.08 EUR"
    assert found.findtext("g:shipping/g:country", namespaces=NS) == "IT"


def test_the_feed_shipping_is_what_checkout_charges_for_the_item_not_the_band_top(
    vendor: Vendor,
) -> None:
    """Owner decision 2026-12-07: a light product in the 5-30 kg style wide band shows the price
    of its own weight (12.81 gross), not the price of the band's top (48.80). The product without
    a weight has no checkout quote: it is left out and counted, never listed without shipping."""
    from apps.seo.feed import feed_report

    _product(vendor, weight_kg=D("0.500"))
    _product(vendor, weight_kg=D("12.000"))
    _product(vendor, weight_kg=None)
    method = _ships(vendor, "10.50")
    WeightBandFactory.create(method=method, from_kg=D("5"), to_kg=D("30"), cost_net=D("40.00"))
    prices = [i.findtext("g:shipping/g:price", namespaces=NS) for i in _items("en")]
    assert prices == ["12.81 EUR", "48.80 EUR"]
    assert feed_report("en").left_out == {"no_weight": 1}


def test_an_item_whose_gross_price_reaches_the_free_shipping_threshold_ships_at_zero(
    vendor: Vendor,
) -> None:
    """SHP.17: the threshold is compared with the gross goods value the feed shows. With a 120.00
    threshold at 22% VAT: net 150.00 (gross 183.00) is free, net 98.36 (gross exactly 120.00) is
    free, net 98.35 (gross 119.99) and 90.00 pay the band; net 100.00 is free on its gross
    (122.00) though its net is under the threshold."""
    _ships(vendor, "10.50", free_shipping_threshold=D("120.00"))
    _product(vendor, price_net=D("150.00"))
    _product(vendor, price_net=D("98.36"))
    _product(vendor, price_net=D("100.00"))
    _product(vendor, price_net=D("98.35"))
    _product(vendor, price_net=D("90.00"))
    prices = [i.findtext("g:shipping/g:price", namespaces=NS) for i in _items("en")]
    assert prices == ["0.00 EUR", "0.00 EUR", "0.00 EUR", "12.81 EUR", "12.81 EUR"]


def test_a_surcharged_area_over_the_threshold_shows_the_surcharge_alone(vendor: Vendor) -> None:
    """In a surcharged area checkout still adds the surcharge to a free base: 7.00 net, 8.54."""
    method = _ships(vendor, "10.50", free_shipping_threshold=D("120.00"))
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code="it-sardinia"),
        mode="surcharge",
        surcharge_type="fixed",
        surcharge=D("7.00"),
    )
    _product(vendor, price_net=D("150.00"))
    (found,) = _items("en")
    prices = {
        bool(entry.findtext("g:postal_code", namespaces=NS)): entry.findtext(
            "g:price", namespaces=NS
        )
        for entry in found.iterfind("g:shipping", NS)
    }
    assert prices == {False: "0.00 EUR", True: "8.54 EUR"}


def test_items_checkout_cannot_ship_are_left_out_and_counted(vendor: Vendor) -> None:
    """No weight, a weight of 0, or a weight beyond the last band (the QUOTE policy): checkout
    gives no price, so the item is not listed (Merchant would price it from the account
    settings). The reason codes are SEO.21's, so both feeds report alike."""
    from apps.seo.feed import feed_report

    _ships(vendor, "10.50")  # 0-5 kg only
    _product(vendor, weight_kg=D("0.500"))
    _product(vendor, weight_kg=None)
    _product(vendor, weight_kg=D("0"))
    _product(vendor, weight_kg=D("40.000"))
    lone = VendorFactory.create(country="IT", status=Vendor.Status.ACTIVE)
    VendorTaxProfileFactory.create(vendor=lone, oss=True, valid_from=SINCE)
    _ships(lone)
    _product(lone, weight_kg=D("40.000"))  # its only weight: the vendor has no entry at all
    bare = VendorFactory.create(country="IT", status=Vendor.Status.ACTIVE)
    VendorTaxProfileFactory.create(vendor=bare, oss=True, valid_from=SINCE)
    _product(bare)  # no shipping method
    (found,) = _items("en")
    assert found.find("g:shipping", NS) is not None
    assert feed_report("en").left_out == {
        "no_shipping_for_weight": 2,
        "no_shipping_method": 1,
        "no_weight": 2,
    }


def test_northern_ireland_is_its_own_shipping_entry_with_its_postal_code(vendor: Vendor) -> None:
    """The gross export splits GB: the country at the GB price and `BT*` at the NI price (D-02);
    the feed must carry the code, or Google would price all of Britain at the Belfast price."""
    TaxRateFactory.create(
        country="GB", category="standard", rate=D("20"), valid_from=SINCE, valid_to=None
    )
    _product(vendor, weight_kg=D("0.500"))
    method = ShippingMethodFactory.create(
        vendor=vendor, zone=ShippingZoneFactory.create(countries=["GB"])
    )
    WeightBandFactory.create(method=method, cost_net=D("10.00"))
    SpecialAreaTreatmentFactory.create(
        method=method,
        area=SpecialArea.objects.get(code="gb-northern-ireland"),
        mode="surcharge",
        surcharge_type="fixed",
    )
    (found,) = _items("en")
    entries = {
        found_entry.findtext("g:postal_code", default="", namespaces=NS): found_entry.findtext(
            "g:price", namespaces=NS
        )
        for found_entry in found.iterfind("g:shipping", NS)
    }
    assert entries == {"": "10.00 EUR", "BT*": "12.00 EUR"}


def test_the_item_id_without_a_legacy_id_is_the_public_id_never_the_pk(vendor: Vendor) -> None:
    _ships(vendor)
    item = _product(vendor)
    (found,) = _items("en")
    assert found.findtext("g:id", namespaces=NS) == f"mpmv-{item.public_id}"
    assert str(found.findtext("g:id", namespaces=NS)) != f"mpmv-{item.pk}"


@pytest.mark.parametrize("status", [Vendor.Status.CLOSED, Vendor.Status.SUSPENDED])
def test_a_product_of_a_closed_or_suspended_vendor_is_not_in_the_feed(
    vendor: Vendor, status: str
) -> None:
    _ships(vendor)
    _product(vendor)
    other = VendorFactory.create(country="IT", status=status)
    VendorTaxProfileFactory.create(vendor=other, oss=True, valid_from=SINCE)
    _product(other)
    assert len(_items("en")) == 1


def test_the_channel_title_is_translated_per_feed_language(vendor: Vendor) -> None:
    _product(vendor, ("en", "it"))
    titles = {
        language: ElementTree.fromstring(google_feed_xml(language).encode()).findtext(
            "channel/title"
        )
        for language in ("en", "it")
    }
    assert titles["en"] == "Products"
    assert titles["it"] == "Prodotti"


def test_the_feed_reads_the_tax_tables_once_not_per_product(vendor: Vendor) -> None:
    others = []
    for _i in range(2):
        other = VendorFactory.create(country="IT", status=Vendor.Status.ACTIVE)
        VendorTaxProfileFactory.create(vendor=other, oss=True, valid_from=SINCE)
        others.append(other)
    vendors = [vendor, *others]

    def count(n: int) -> int:
        Product.objects.all().delete()
        for i in range(n):
            owner = vendors[i % len(vendors)]
            _product(owner, price_net=D("10.00"))
        with CaptureQueriesContext(connection) as ctx:
            google_feed_xml("en")
        return len(ctx)

    # three vendors in both runs: only the number of products grows
    assert count(9) == count(3)


def test_no_tax_table_is_logged_and_reported_not_a_silent_empty_feed(
    vendor: Vendor, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from apps.seo import feed
    from apps.seo.feed import feed_report
    from apps.tax.prices import PriceUnavailable

    def unavailable() -> None:
        raise PriceUnavailable("no tax table")

    _product(vendor, price_net=D("10.00"))
    monkeypatch.setattr(feed, "load_tables", unavailable)
    with caplog.at_level("WARNING", logger="apps.seo.feed"):
        report = feed_report("en")
    assert (report.no_tax_table, report.unpriced) == (True, 1)
    assert any("no tax table" in r.getMessage() for r in caplog.records)
    assert _items("en") == []


def test_a_product_the_tax_engine_cannot_price_is_counted_in_the_report(vendor: Vendor) -> None:
    from apps.seo.feed import feed_report

    _product(vendor, price_net=D("10.00"))
    _product(vendor, price_net=D("10.00"), fiscal_category="reduced")  # no reduced rate
    report = feed_report("en")
    assert (report.no_tax_table, report.unpriced) == (False, 1)


def test_a_method_wide_skip_is_reported_under_the_empty_country(
    vendor: Vendor, caplog: pytest.LogCaptureFixture
) -> None:
    from apps.seo.feed import feed_report

    _product(vendor, weight_kg=D("0.500"))
    ShippingMethodFactory.create(vendor=vendor, zone=ShippingZoneFactory.create(countries=["IT"]))
    with caplog.at_level("WARNING", logger="apps.seo.feed"):
        report = feed_report("en")  # a method without a weight band is skipped as a whole
    assert report.skipped_countries() == {"": 1}
    assert any("country -" in r.getMessage() for r in caplog.records)


def test_a_country_skipped_by_the_shipping_export_is_logged_and_reported(
    vendor: Vendor, caplog: pytest.LogCaptureFixture
) -> None:
    from apps.seo.feed import feed_report
    from apps.shipping.tests.factories import SpecialAreaFactory

    _product(vendor, weight_kg=D("0.500"))
    zone = ShippingZoneFactory.create(countries=["IT"])
    method = ShippingMethodFactory.create(vendor=vendor, zone=zone)
    WeightBandFactory.create(method=method, cost_net=D("9.90"))
    # A province-only area cannot be shown in the feed: the country is skipped, with the reason.
    SpecialAreaFactory.create(postcode_patterns=[], states=["NU"])
    with caplog.at_level("WARNING", logger="apps.seo.feed"):
        report = feed_report("en")
    assert report.skipped_countries() == {"IT": 1}
    assert [(s.vendor_id, s.country) for s in report.skipped] == [(vendor.pk, "IT")]
    assert any("country IT" in r.getMessage() for r in caplog.records)
    # Its only country is skipped: no shipping entry, so the item is left out, never listed bare.
    assert report.left_out == {"no_shipping_method": 1}
    assert _items("en") == []
