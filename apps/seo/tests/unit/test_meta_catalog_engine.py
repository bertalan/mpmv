"""SEO.4: the pure Meta catalog engine: field names, values and the price format."""

from dataclasses import replace
from decimal import Decimal

import pytest
from defusedxml import ElementTree

from apps.seo import feed_engine as google
from apps.seo import meta_catalog_engine as meta

D = Decimal
NS = {"g": google.NAMESPACE}
SHIPS = google.FeedShipping("IT", "std", D("12.08"), "EUR", D("0.500"))


def google_item(**kwargs: object) -> google.FeedItem:
    product = google.FeedProduct(
        public_id="3f2c9a1e-0000-4000-8000-000000000007",
        language="it",
        status="published",
        sales_mode="buy",
        stock_status="in_stock",
        title="Mug",
        description="A mug.",
        link="https://shop.example/it/mug/",
        image_link="https://shop.example/media/mug.jpg",
        price_gross=D("12.2"),
        currency="EUR",
        gtin="4006381333931",
        mpn="MUG-1",
        brand="Acme",
        weight_kg=D("0.5"),
        shipping=(SHIPS,),
    )
    item = google.build_item(product)
    assert item is not None
    return replace(item, **kwargs)  # type: ignore[arg-type]


def as_dict(item: google.FeedItem) -> dict[str, str]:
    return dict(meta.fields(item))


def test_the_required_meta_fields_are_present_with_the_documented_names() -> None:
    values = as_dict(google_item())
    for name in (
        "id",
        "title",
        "description",
        "availability",
        "condition",
        "price",
        "link",
        "image_link",
        "brand",
    ):
        assert values[name]
    assert values["condition"] == "new"


def test_the_price_is_the_google_price_in_meta_format() -> None:
    assert as_dict(google_item())["price"] == "12.20 EUR"


@pytest.mark.parametrize(
    ("google_value", "expected"),
    [
        ("in_stock", "in stock"),
        ("out_of_stock", "out of stock"),
        ("backorder", "out of stock"),
        ("surprise", "out of stock"),
    ],
)
def test_availability_uses_meta_values(google_value: str, expected: str) -> None:
    assert as_dict(google_item(availability=google_value))["availability"] == expected


def test_a_variant_keeps_its_item_group_id_and_attributes() -> None:
    values = as_dict(google_item(item_group_id="grp-1", attributes=(("size", "L"),)))
    assert values["item_group_id"] == "grp-1"
    assert values["size"] == "L"
    assert "item_group_id" not in as_dict(google_item())


def test_no_identifier_says_identifier_exists_no_and_omits_empty_fields() -> None:
    values = as_dict(
        google_item(gtin="", mpn="", brand="", identifier_exists=False, additional_images=())
    )
    assert values["identifier_exists"] == "no"
    for name in ("brand", "gtin", "mpn", "additional_image_link"):
        assert name not in values


def test_shipping_is_one_country_region_service_price_string_without_duplicates() -> None:
    twin = replace(SHIPS, postal_codes=("00100",))
    item = google_item(shipping=(SHIPS, twin, replace(SHIPS, service="exp, 1", price=D("20"))))
    assert as_dict(item)["shipping"] == "IT::std:12.08 EUR,IT::exp  1:20.00 EUR"


def test_additional_images_are_one_comma_separated_list() -> None:
    item = google_item(additional_images=("https://a/1.jpg", "https://a/2.jpg"))
    assert as_dict(item)["additional_image_link"] == "https://a/1.jpg,https://a/2.jpg"


def test_lengths_follow_the_meta_limits() -> None:
    values = as_dict(google_item(title="t" * 400, id="i" * 300, brand="b" * 300))
    assert len(values["title"]) == meta.MAX_TITLE
    assert len(values["id"]) == meta.MAX_ID
    assert len(values["brand"]) == meta.MAX_BRAND


def test_the_xml_is_rss_with_g_fields_and_escapes_text() -> None:
    xml = meta.feed_xml(
        [google_item(title="Tea & <cup>")],
        title="Prodotti",
        link="https://shop.example/",
        language="it",
    )
    root = ElementTree.fromstring(xml)
    (item,) = root.findall("./channel/item")
    assert item.findtext("title") == "Tea & <cup>"
    assert item.findtext("g:availability", namespaces=NS) == "in stock"
    assert item.findtext("g:price", namespaces=NS) == "12.20 EUR"
    assert item.findtext("g:image_link", namespaces=NS)
    assert root.findtext("./channel/language") == "it"
