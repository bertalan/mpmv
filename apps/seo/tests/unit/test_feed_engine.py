"""SEO.3: the pure feed engine. Prices are gross inputs; exclusions per Q-31 and Q-33."""

from dataclasses import replace
from decimal import Decimal

import pytest
from defusedxml import ElementTree

from apps.seo import feed_engine as engine

D = Decimal
NS = {"g": engine.NAMESPACE}
SHIPS = engine.FeedShipping("IT", "std", D("12.08"), "EUR", D("0.500"))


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
        image_link="https://shop.example/media/mug.jpg",
        price_gross=D("12.2"),
        currency="EUR",
        gtin="4006381333931",
        mpn="MUG-1",
        brand="Acme",
        weight_kg=D("0.5"),
        shipping=(SHIPS,),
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


def test_a_product_without_an_image_is_left_out_merchant_rejects_it() -> None:
    assert engine.build_items([product(image_link="")]) == []


def test_extra_images_are_capped_at_ten_and_written_as_additional_image_link() -> None:
    urls = tuple(f"https://shop.example/media/{n}.jpg" for n in range(12))
    (item,) = engine.build_items([product(additional_images=urls)])
    assert len(item.additional_images) == engine.MAX_ADDITIONAL_IMAGES == 10
    root = ElementTree.fromstring(
        engine.feed_xml([item], title="t", link="https://shop.example/", language="en").encode()
    )
    found = root.findall("channel/item/g:additional_image_link", NS)
    assert [e.text for e in found] == list(urls[:10])
    assert root.findtext("channel/item/g:image_link", namespaces=NS) == product().image_link


def test_a_variant_item_carries_the_group_id_and_the_google_attributes() -> None:
    variant = product(
        item_group_id="3f2c9a1e-0000-4000-8000-0000000000aa",
        attributes=(("size", "L"), ("color", "Red")),
    )
    root = ElementTree.fromstring(
        engine.feed_xml(
            engine.build_items([variant]), title="t", link="https://shop.example/", language="en"
        ).encode()
    )
    assert root.findtext("channel/item/g:item_group_id", namespaces=NS) == variant.item_group_id
    assert root.findtext("channel/item/g:size", namespaces=NS) == "L"
    assert root.findtext("channel/item/g:color", namespaces=NS) == "Red"


def test_an_item_whose_gross_price_reaches_the_threshold_ships_at_the_free_price() -> None:
    """SHP.17: the threshold is compared with the GROSS goods value (VAT included), the price the
    buyer sees. An item alone that reaches it ships at 0.00 (or an area's surcharge alone)."""
    plain = engine.FeedShipping(
        "IT", "std", D("12.81"), "EUR", D("0.500"), free_from=D("50.00"), free_price=D("0")
    )
    area = engine.FeedShipping(
        "IT", "std", D("21.35"), "EUR", D("0.500"), ("07*",), D("50.00"), D("8.54")
    )
    shown = engine.applicable_shipping([plain, area], D("0.5"), D("60.00"))
    assert [e.price for e in shown] == [D("0"), D("8.54")]
    # equality counts (>=); a cent below stays paid
    assert [e.price for e in engine.applicable_shipping([plain], D("0.5"), D("50.00"))] == [D("0")]
    assert engine.applicable_shipping([plain, area], D("0.5"), D("49.99")) == (plain, area)
    assert engine.applicable_shipping([plain, area], D("0.5")) == (plain, area)  # no gross price
    item = engine.build_item(product(price_gross=D("60.00"), shipping=(plain,)))
    assert item is not None
    assert [e.price for e in item.shipping] == [D("0")]
    xml = engine.feed_xml([item], title="t", link="https://shop.example", language="en")
    assert (
        ElementTree.fromstring(xml.encode()).findtext(
            "channel/item/g:shipping/g:price", namespaces=NS
        )
        == "0.00 EUR"
    )


def test_a_net_price_below_the_threshold_does_not_keep_a_gross_one_above_it_paid() -> None:
    """Net 49.18 is gross 60.00 at 22% VAT: with a 50.00 threshold it ships free (SHP.17)."""
    plain = engine.FeedShipping(
        "IT", "std", D("12.81"), "EUR", D("0.500"), free_from=D("50.00"), free_price=D("0")
    )
    item = engine.build_item(product(price_gross=D("60.00"), shipping=(plain,)))
    assert item is not None
    assert [e.price for e in item.shipping] == [D("0")]


def test_an_entry_without_a_threshold_is_never_free() -> None:
    entry = engine.FeedShipping("IT", "std", D("12.81"), "EUR", D("0.500"))
    assert engine.applicable_shipping([entry], D("0.5"), D("10000.00")) == (entry,)


def test_an_item_checkout_cannot_ship_is_left_out_never_listed_without_shipping() -> None:
    """Merchant prices an item without `g:shipping` from the account settings: a wrong price."""
    assert engine.build_items([product(weight_kg=None)]) == []
    assert engine.build_items([product(weight_kg=D("0"))]) == []
    assert engine.build_items([product(weight_kg=D("40"))]) == []  # no entry at 40 kg
    assert engine.build_items([product(shipping=())]) == []


def test_the_reason_an_item_has_no_shipping_uses_the_per_country_codes() -> None:
    """The codes of SEO.21 (`merchant_items`), so both feeds report alike."""
    assert engine.shipping_gap(product()) is None
    assert engine.shipping_gap(product(weight_kg=None)) == engine.NO_WEIGHT
    assert engine.shipping_gap(product(weight_kg=D("0"))) == engine.NO_WEIGHT
    assert engine.shipping_gap(product(weight_kg=D("40"))) == engine.NO_SHIPPING_FOR_WEIGHT
    # The vendor's only weight is beyond the last band: no entry at all, the export says why.
    lone = product(weight_kg=D("40"), shipping=())
    assert engine.shipping_gap(lone, {"weight_not_priced"}) == engine.NO_SHIPPING_FOR_WEIGHT
    assert engine.shipping_gap(lone) == engine.NO_SHIPPING_METHOD
    assert engine.shipping_gap(product(weight_kg=None, shipping=())) == engine.NO_WEIGHT
    assert (engine.NO_WEIGHT, engine.NO_SHIPPING_FOR_WEIGHT) == (
        "no_weight",
        "no_shipping_for_weight",
    )
