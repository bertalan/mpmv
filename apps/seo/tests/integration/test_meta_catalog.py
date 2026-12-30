"""SEO.4: the Meta feed of a pair equals the Google items of the pair: same price, currency, link
and the same exclusions. Needs human tax review: it publishes prices."""

from xml.etree.ElementTree import Element

import pytest
from defusedxml import ElementTree

from apps.catalog.models import Product
from apps.catalog.tests.factories import VariantFactory
from apps.seo.feed_engine import NAMESPACE
from apps.seo.feed_pair_engine import PairSpec
from apps.seo.merchant_items import merchant_items
from apps.seo.meta_catalog import meta_catalog_feed
from apps.seo.tests.integration.test_merchant_items import (
    IT,
    TODAY,
    _platform_and_rates,  # noqa: F401 (autouse fixture)
    _product,
    _ship,
    _sold,
    _vendor,
)

pytestmark = pytest.mark.django_db
NS = {"g": NAMESPACE}


def _items(pair: tuple[str, str]) -> list[Element]:
    spec = PairSpec(*pair)
    report = merchant_items(spec, today=TODAY)
    root = ElementTree.fromstring(meta_catalog_feed(spec, report=report))
    return list(root.findall("./channel/item"))


def test_a_meta_item_has_the_price_currency_and_link_of_the_google_item() -> None:
    _sold("oss")
    spec = PairSpec(*IT)
    (google,) = merchant_items(spec, today=TODAY).items
    (item,) = _items(IT)
    assert item.findtext("g:price", namespaces=NS) == google.price == "122.00 EUR"
    assert item.findtext("link") == google.link
    assert item.findtext("g:id", namespaces=NS) == google.id
    assert item.findtext("g:availability", namespaces=NS) == "in stock"
    assert item.findtext("g:condition", namespaces=NS) == "new"


def test_a_product_left_out_of_the_google_feed_is_left_out_of_the_meta_feed() -> None:
    vendor, _p = _sold("oss")
    _product(vendor, cover=False)  # no image: not listed
    vendor2 = _vendor()  # no shipping method
    _product(vendor2)
    assert len(merchant_items(PairSpec(*IT), today=TODAY).items) == 1
    assert len(_items(IT)) == 1


def test_variants_share_the_group_and_an_out_of_stock_one_says_so() -> None:
    vendor = _vendor()
    _ship(vendor)
    parent = _product(vendor, kind=Product.Kind.VARIABLE)
    VariantFactory.create(product=parent, stock_qty=0, stock_status="out_of_stock", is_default=True)
    (item,) = _items(IT)
    assert item.findtext("g:item_group_id", namespaces=NS) == str(parent.public_id)
    assert item.findtext("g:availability", namespaces=NS) == "out of stock"
    assert "variant=" in (item.findtext("link") or "")
