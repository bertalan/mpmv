"""SEO.3: the pure feed engine. Prices are gross inputs; exclusions per Q-31 and Q-33."""

from dataclasses import replace
from decimal import Decimal

import pytest
from defusedxml import ElementTree

from apps.seo import feed_engine as engine

D = Decimal
NS = {"g": engine.NAMESPACE}


def product(**kwargs: object) -> engine.FeedProduct:
    base = engine.FeedProduct(
        public_id="3f2c9a1e-0000-4000-8000-000000000007",
        language="en",
        status="published",
        sales_mode="buy",
        stock_status="in_stock",
        title="Mug",
        description="A mug.",
        link="https://shop.example/en/mug/",
        price_gross=D("12.2"),
        currency="EUR",
        gtin="4006381333931",
        mpn="MUG-1",
        brand="Acme",
        weight_kg=D("0.5"),
    )
    return replace(base, **kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize("mode", ["on_request", "catalog_only"])
def test_a_product_not_sold_online_is_left_out(mode: str) -> None:
    assert engine.build_items([product(sales_mode=mode)]) == []


@pytest.mark.parametrize("status", ["draft", "retired"])
def test_an_unpublished_product_is_left_out(status: str) -> None:
    assert engine.build_items([product(status=status)]) == []


def test_a_product_without_a_decided_price_is_left_out_never_net() -> None:
    assert engine.build_items([product(price_gross=None)]) == []


def test_the_price_is_the_gross_amount_with_two_decimals_and_the_currency() -> None:
    (item,) = engine.build_items([product()])
    assert item.price == "12.20 EUR"


def test_the_id_is_the_legacy_post_id_else_the_public_id() -> None:
    assert engine.build_item(product(legacy_id=4412)).id == "4412"  # type: ignore[union-attr]
    assert engine.build_item(product()).id == "mpmv-3f2c9a1e-0000-4000-8000-000000000007"  # type: ignore[union-attr]


def test_the_mpn_is_the_product_field_and_a_product_without_identifiers_says_so() -> None:
    plain = engine.build_item(product(gtin="", mpn="", brand=""))
    assert plain is not None
    assert plain.mpn == ""
    assert plain.identifier_exists is False
    xml = engine.feed_xml([plain], title="t", link="https://shop.example", language="en")
    assert "<g:mpn>" not in xml
    assert "<g:identifier_exists>no<" in xml


def test_availability_maps_the_stock_status() -> None:
    states = {"in_stock": "in_stock", "out_of_stock": "out_of_stock", "on_backorder": "backorder"}
    for stock, expected in states.items():
        assert engine.build_item(product(stock_status=stock)).availability == expected  # type: ignore[union-attr]


def test_an_item_carries_the_shipping_priced_at_its_own_weight() -> None:
    light = engine.FeedShipping("IT", "std", D("5.00"), "EUR", D("0.500"))
    heavy = engine.FeedShipping("IT", "std", D("9.00"), "EUR", D("12.000"))
    assert engine.applicable_shipping([light, heavy], D("0.5")) == (light,)
    assert engine.applicable_shipping([light, heavy], D("0.5004")) == (
        light,
    )  # rounded as checkout
    assert engine.applicable_shipping([light, heavy], D("12")) == (heavy,)
    assert engine.applicable_shipping([light, heavy], D("0.501")) == ()
    assert engine.applicable_shipping([light, heavy], None) == ()


def test_the_xml_is_safe_and_well_formed() -> None:
    nasty = product(title="Tom & <Jerry> \x00\x0b", description="<script>x</script>")
    xml = engine.feed_xml(
        engine.build_items([nasty]), title="t&t", link="https://shop.example", language="en"
    )
    root = ElementTree.fromstring(xml.encode())
    assert root.findtext("channel/item/title") == "Tom & <Jerry> "
    assert root.findtext("channel/item/g:price", namespaces=NS) == "12.20 EUR"


def test_one_shipping_element_per_postal_code() -> None:
    entry = engine.FeedShipping("IT", "std", D("5"), "EUR", D("0.5"), ("20*", "00100-00199"))
    xml = engine.feed_xml(
        engine.build_items([product(shipping=(entry,))]),
        title="t",
        link="https://shop.example",
        language="en",
    )
    root = ElementTree.fromstring(xml.encode())
    codes = [e.text for e in root.iterfind("channel/item/g:shipping/g:postal_code", NS)]
    assert codes == ["20*", "00100-00199"]
