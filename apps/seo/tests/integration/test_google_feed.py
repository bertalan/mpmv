"""SEO.3: the Google feed of a language, from real products, tax rates and shipping tables.
Needs human tax review: the price is compared with the tax engine's own consumer price."""

from decimal import Decimal
from typing import Any

import pytest
from defusedxml import ElementTree
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.catalog.models import Attribute, Product, ProductTranslation
from apps.catalog.tests.factories import (
    ProductFactory,
    ProductImageFactory,
    ProductTranslationFactory,
    VariantFactory,
    VariantOptionFactory,
    clothing_attributes,
)
from apps.core.i18n import primary_language
from apps.core.site_url import absolute_url, site_root_url
from apps.core.tests.factories import MediaImageRenditionFactory, PlatformOperatorFactory, utc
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


def _product(
    vendor: Vendor,
    languages: tuple[str, ...] = ("en",),
    *,
    image: bool = True,
    **kwargs: object,
) -> Product:
    kwargs.setdefault("status", Product.Status.PUBLISHED)
    item = ProductFactory.create(vendor=vendor, **kwargs)
    if image:
        ProductImageFactory.create(product=item, is_cover=True)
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


def test_the_image_link_is_the_absolute_cover_url_and_the_rest_are_additional(
    vendor: Vendor,
) -> None:
    _ships(vendor)
    item = _product(vendor, image=False)
    ProductImageFactory.create(product=item, position=2)
    cover = ProductImageFactory.create(product=item, position=5, is_cover=True)
    ProductImageFactory.create(product=item, position=1)
    (found,) = _items("en")
    link = str(found.findtext("g:image_link", namespaces=NS))
    assert link.startswith(site_root_url() + "/")
    assert cover.image.file.name.rsplit("/", 1)[-1].split(".")[0] in link
    assert len(found.findall("g:additional_image_link", NS)) == 2
    assert str(item.pk) not in link.removeprefix(site_root_url())


def test_a_product_without_an_image_is_left_out(vendor: Vendor) -> None:
    _ships(vendor)
    _product(vendor, image=False)
    assert _items("en") == []


def _variable(vendor: Vendor) -> Product:
    item = _product(vendor, kind=Product.Kind.VARIABLE, price_net=D("10.00"), gtin="")
    axis = Attribute.objects.filter(code="size").first() or clothing_attributes()["size"]
    for sku, size, override, stock, gtin in (
        ("V-S", "s", None, "in_stock", "4006381333931"),
        ("V-L", "l", D("20.00"), "out_of_stock", ""),
    ):
        variant = VariantFactory.create(
            product=item,
            sku=f"{sku}-{item.pk}",
            price_net_override=override,
            stock_status=stock,
            gtin=gtin,
            mpn=f"MPN-{size}",
        )
        value = axis.values.get(value=size)
        VariantOptionFactory.create(variant=variant, value=value)
    return item


def test_a_variable_product_is_one_item_per_variant_with_its_own_price_and_stock(
    vendor: Vendor,
) -> None:
    _ships(vendor)
    item = _variable(vendor)
    found = {e.findtext("g:mpn", namespaces=NS): e for e in _items("en")}
    assert set(found) == {"MPN-s", "MPN-l"}
    small, large = found["MPN-s"], found["MPN-l"]
    assert small.findtext("g:price", namespaces=NS) == "12.20 EUR"  # the product's price
    assert large.findtext("g:price", namespaces=NS) == "24.40 EUR"  # the override, with VAT
    assert small.findtext("g:availability", namespaces=NS) == "in_stock"
    assert large.findtext("g:availability", namespaces=NS) == "out_of_stock"
    assert small.findtext("g:gtin", namespaces=NS) == "4006381333931"
    assert large.find("g:gtin", NS) is None  # the product's barcode is never reused
    assert small.findtext("g:size", namespaces=NS) == "S"
    assert large.findtext("g:size", namespaces=NS) == "L"
    for entry in found.values():
        assert entry.findtext("g:item_group_id", namespaces=NS) == str(item.public_id)
        assert str(entry.findtext("g:id", namespaces=NS)).startswith("mpmv-")
    assert len({e.findtext("g:id", namespaces=NS) for e in found.values()}) == 2


def test_a_variant_ships_at_its_own_weight_override_like_checkout(vendor: Vendor) -> None:
    item = _variable(vendor)
    item.weight_kg = D("0.500")
    item.save()
    item.variants.filter(sku__startswith="V-L").update(weight_kg_override=D("12.000"))
    method = ShippingMethodFactory.create(
        vendor=vendor, zone=ShippingZoneFactory.create(countries=["IT"])
    )
    WeightBandFactory.create(method=method, from_kg=D("0"), to_kg=D("5"), cost_net=D("10.50"))
    WeightBandFactory.create(method=method, from_kg=D("5"), to_kg=D("30"), cost_net=D("40.00"))
    found = {e.findtext("g:mpn", namespaces=NS): e for e in _items("en")}
    assert found["MPN-s"].findtext("g:shipping/g:price", namespaces=NS) == "12.81 EUR"
    assert found["MPN-l"].findtext("g:shipping/g:price", namespaces=NS) == "48.80 EUR"


def test_a_variable_product_without_variants_is_not_listed(vendor: Vendor) -> None:
    _ships(vendor)
    _product(vendor, kind=Product.Kind.VARIABLE, price_net=D("10.00"))
    assert _items("en") == []


def test_the_feed_query_count_does_not_grow_with_products_variants_or_images(
    vendor: Vendor,
) -> None:
    _ships(vendor)

    def count(n: int) -> int:
        Product.objects.all().delete()
        for _i in range(n):
            item = _variable(vendor)
            ProductImageFactory.create(product=item, position=9)
        with CaptureQueriesContext(connection) as ctx:
            google_feed_xml("en")
        return len(ctx)

    assert count(4) == count(1)


def test_the_query_count_covers_simple_products_renditions_and_variant_images(
    vendor: Vendor,
) -> None:
    _ships(vendor)

    def count(n: int) -> int:
        Product.objects.all().delete()
        for _i in range(n):
            item = _variable(vendor)
            cover = ProductImageFactory.create(product=item, position=7)
            MediaImageRenditionFactory.create(image=cover.image, filter_spec="width-1200")
            ProductImageFactory.create(product=item, variant=item.variants.first(), position=3)
            _product(vendor, price_net=D("10.00"))
        with CaptureQueriesContext(connection) as ctx:
            google_feed_xml("en")
        return len(ctx)

    assert count(4) == count(1)


def _stem(row: Any) -> str:
    return str(row.image.file.name).rsplit("/", 1)[-1].split(".")[0]


def test_the_image_link_is_the_width_1200_rendition_when_it_exists(vendor: Vendor) -> None:
    _ships(vendor)
    item = _product(vendor, image=False)
    cover = ProductImageFactory.create(product=item, position=0, is_cover=True)
    rendition = MediaImageRenditionFactory.create(image=cover.image, filter_spec="width-1200")
    (found,) = _items("en")
    link = str(found.findtext("g:image_link", namespaces=NS))
    assert link == absolute_url(None, str(rendition.url))  # the exact rendition file
    assert str(cover.image.file.url) not in google_feed_xml("en")  # the original appears nowhere


def test_an_image_dedicated_to_another_language_is_never_the_image_link(vendor: Vendor) -> None:
    _ships(vendor)
    item = _product(vendor, image=False)
    german = ProductImageFactory.create(product=item, position=0, is_cover=True, language="de")
    neutral = ProductImageFactory.create(product=item, position=1)
    (found,) = _items("en")
    assert _stem(neutral) in str(found.findtext("g:image_link", namespaces=NS))
    assert _stem(german) not in google_feed_xml("en")


def test_a_variant_gallery_leads_with_its_own_images_then_falls_back_to_the_product(
    vendor: Vendor,
) -> None:
    _ships(vendor)
    item = _variable(vendor)
    shared = ProductImageFactory.create(product=item, position=0)
    small, large = item.variants.order_by("position")
    own = ProductImageFactory.create(product=item, variant=small, position=1)
    foreign = ProductImageFactory.create(product=item, variant=large, position=1, language="de")
    found = {e.findtext("g:mpn", namespaces=NS): e for e in _items("en")}
    first = found["MPN-s"]
    assert _stem(own) in str(first.findtext("g:image_link", namespaces=NS))
    more = " ".join(str(e.text) for e in first.findall("g:additional_image_link", NS))
    assert _stem(shared) in more
    second = found["MPN-l"]  # its only own image is for German: the product gallery shows
    shown = [second.findtext("g:image_link", namespaces=NS)]
    shown += [e.text for e in second.findall("g:additional_image_link", NS)]
    assert any(_stem(shared) in str(link) for link in shown)
    assert _stem(foreign) not in google_feed_xml("en")


def _ids_by_mpn() -> dict[str, str]:
    return {
        str(e.findtext("g:mpn", namespaces=NS)): str(e.findtext("g:id", namespaces=NS))
        for e in _items("en")
    }


def test_the_first_variant_of_a_migrated_variable_product_keeps_the_legacy_id(
    vendor: Vendor,
) -> None:
    _ships(vendor)
    item = _variable(vendor)
    Product.objects.filter(pk=item.pk).update(legacy_wp_id_en=4412)
    ids = _ids_by_mpn()
    large = item.variants.get(mpn="MPN-l")
    assert ids["MPN-s"] == "4412"  # the lowest position
    assert ids["MPN-l"] == f"mpmv-{large.public_id}"


def test_the_default_variant_keeps_the_legacy_id_before_the_position(vendor: Vendor) -> None:
    _ships(vendor)
    item = _variable(vendor)
    Product.objects.filter(pk=item.pk).update(legacy_wp_id_en=4412)
    item.variants.filter(mpn="MPN-l").update(is_default=True)
    ids = _ids_by_mpn()
    assert ids["MPN-l"] == "4412"
    assert ids["MPN-s"] != "4412"


def test_the_legacy_id_passes_to_the_next_variant_when_the_first_is_not_listed(
    vendor: Vendor, monkeypatch: pytest.MonkeyPatch
) -> None:
    from apps.catalog import engine as catalog_engine

    _ships(vendor)
    item = _variable(vendor)
    Product.objects.filter(pk=item.pk).update(legacy_wp_id_en=4412)
    real = catalog_engine.public_variant_price

    def without_price_for_small(product: Any, variant: Any) -> Any:
        return None if variant.mpn == "MPN-s" else real(product, variant)

    monkeypatch.setattr(catalog_engine, "public_variant_price", without_price_for_small)
    ids = _ids_by_mpn()
    assert set(ids) == {"MPN-l"}  # the first variant has no price: it is not listed
    assert ids["MPN-l"] == "4412"


def test_a_zero_weight_override_is_a_weight_not_a_missing_one(vendor: Vendor) -> None:
    from apps.seo.feed import feed_products

    item = _variable(vendor)
    Product.objects.filter(pk=item.pk).update(weight_kg=D("0.500"))
    item.variants.filter(sku__startswith="V-S").update(weight_kg_override=D("0"))
    weights = {p.mpn: p.weight_kg for p in feed_products("en")}
    assert weights == {"MPN-s": D("0"), "MPN-l": D("0.500")}


def test_a_variant_of_a_draft_product_or_a_suspended_vendor_is_not_listed(
    vendor: Vendor,
) -> None:
    _ships(vendor)
    draft = _variable(vendor)
    Product.objects.filter(pk=draft.pk).update(status=Product.Status.DRAFT)
    assert _items("en") == []
    Product.objects.filter(pk=draft.pk).update(status=Product.Status.PUBLISHED)
    assert len(_items("en")) == 2
    Vendor.objects.filter(pk=vendor.pk).update(status=Vendor.Status.SUSPENDED)
    assert _items("en") == []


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


# --- Variants and checkout's shipping rules (lane-a review of #1238) ---------------------------


def test_a_variant_whose_gross_price_reaches_the_threshold_ships_free(
    vendor: Vendor,
) -> None:
    """SHP.17: the variant's own gross price (its override, else the product's, VAT included)
    is compared with the method's threshold: the 20.00 net variant (24.40) reaches 15.00 and ships
    at 0.00, the 10.00 net one (12.20) pays."""
    _ships(vendor, free_shipping_threshold=D("15.00"))
    _variable(vendor)
    found = {e.findtext("g:mpn", namespaces=NS): e for e in _items("en")}
    assert found["MPN-s"].findtext("g:shipping/g:price", namespaces=NS) == "12.08 EUR"
    assert found["MPN-l"].findtext("g:shipping/g:price", namespaces=NS) == "0.00 EUR"


def test_a_variant_with_a_zero_weight_override_is_left_out_and_counted(vendor: Vendor) -> None:
    """An override of 0 is a weight of 0 (checkout's `_unit_weight`): NO_WEIGHT, no quote."""
    from apps.seo.feed import feed_report

    _ships(vendor)
    item = _variable(vendor)
    item.variants.filter(sku__startswith="V-S").update(weight_kg_override=D("0"))
    assert set(_ids_by_mpn()) == {"MPN-l"}
    assert feed_report("en").left_out == {"no_weight": 1}


def test_a_variant_override_beyond_the_last_band_is_left_out_and_counted(vendor: Vendor) -> None:
    """40 kg against a 0-5 kg band and the QUOTE policy: checkout asks for a quote."""
    from apps.seo.feed import feed_report

    _ships(vendor)
    item = _variable(vendor)
    item.variants.filter(sku__startswith="V-L").update(weight_kg_override=D("40.000"))
    assert set(_ids_by_mpn()) == {"MPN-s"}
    assert feed_report("en").left_out == {"no_shipping_for_weight": 1}


def test_the_legacy_id_passes_on_when_checkout_cannot_ship_the_first_variant(
    vendor: Vendor,
) -> None:
    _ships(vendor)
    item = _variable(vendor)
    Product.objects.filter(pk=item.pk).update(legacy_wp_id_en=4412)
    item.variants.filter(sku__startswith="V-S").update(weight_kg_override=D("0"))
    assert _ids_by_mpn() == {"MPN-l": "4412"}
