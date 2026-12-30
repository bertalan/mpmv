"""SEO.28 (1/2): unit pricing data and page (Directive 98/6/EC).

Done when: a 500 ml item at 12.20 gross shows 24.40 per l; a 1 l variant carries its own
measure; a product with no net quantity shows no unit price; the unit price uses the same
country as the price.
"""

import re
from decimal import Decimal
from typing import Any

import pytest
from bs4 import BeautifulSoup
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.test import Client
from wagtail.models import Site

from apps.catalog import services
from apps.catalog.models import Product
from apps.catalog.tests.factories import (
    CategoryFactory,
    ProductFactory,
    ProductTranslationFactory,
    VariantFactory,
    VariantTranslationFactory,
)
from apps.core.i18n import configured_languages, primary_language
from apps.core.models import TranslationStatus
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory
from tests.i18n import product_url

pytestmark = pytest.mark.django_db
PUBLISHED = TranslationStatus.PUBLISHED


@pytest.fixture(autouse=True)
def _site_allows_indexing() -> None:
    apps.get_model("seo", "SeoSettings").objects.create(
        site=Site.objects.get(is_default_site=True), allow_indexing=True
    )


def live(**kwargs: Any) -> Product:
    """A published product, 10.00 net: 12.20 gross for an Italian (22 %) visitor."""
    kwargs.setdefault(
        "vendor", VendorFactory.create(status=Vendor.Status.ACTIVE, sells_online=True)
    )
    kwargs.setdefault("status", Product.Status.PUBLISHED)
    product = ProductFactory.create(**kwargs)
    for language in configured_languages():
        ProductTranslationFactory.create(
            product=product,
            language=language,
            title=f"Oil {language}",
            slug=f"oil-{language}",
            status=PUBLISHED,
        )
    return product


def page(language: str | None = None) -> Any:
    language = language or primary_language()
    response = Client().get(product_url(language, f"oil-{language}"))
    assert response.status_code == 200
    return BeautifulSoup(response.content, "html.parser")


def digits(tag: Any) -> str:
    return re.sub(r"\D", "", tag.get_text())


def gross(language: str, net: str = "10.00") -> Decimal:
    rate = {"de": Decimal("19"), "fr": Decimal("20")}.get(language, Decimal("22"))
    return Decimal(net) * (100 + rate) / 100


def card_html(product: Product) -> str:
    card = services.product_cards([product], primary_language())[0]
    return render_to_string("catalog/includes/product_card.html", {"card": card, "currency": "EUR"})


# --- data


def test_a_quantity_needs_its_unit_and_the_other_way_round() -> None:
    for quantity, unit in ((Decimal("500"), ""), (None, "ml"), (Decimal("0"), "ml")):
        product = ProductFactory.build(net_quantity=quantity, net_quantity_unit=unit)
        with pytest.raises(ValidationError) as error:
            product.clean()
        assert "net_quantity" in error.value.message_dict


def test_the_database_refuses_a_quantity_without_a_unit() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductFactory.create(net_quantity=Decimal("500"), net_quantity_unit="")


def test_the_database_refuses_a_variant_quantity_without_a_unit() -> None:
    product = ProductFactory.create(kind=Product.Kind.VARIABLE)
    with pytest.raises(IntegrityError), transaction.atomic():
        VariantFactory.create(product=product, net_quantity=Decimal("1"), net_quantity_unit="")


def test_the_database_refuses_an_unknown_unit_and_an_unknown_base() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductFactory.create(net_quantity=Decimal("5"), net_quantity_unit="oz")
    with pytest.raises(IntegrityError), transaction.atomic():
        CategoryFactory.create(unit_price_base="1oz")


def test_a_product_without_a_net_quantity_is_valid() -> None:
    ProductFactory.build().clean()


# --- product page


@pytest.mark.usefixtures("consumer_prices")
def test_the_page_shows_24_40_per_litre_for_500_ml_at_12_20_gross() -> None:
    live(net_quantity=Decimal("500"), net_quantity_unit="ml")
    unit = page().select_one(".product-price .unit-price")
    assert unit is not None
    assert digits(unit) == "2440"
    assert unit.get_text().rstrip(")").endswith("l")


@pytest.mark.usefixtures("consumer_prices")
def test_the_category_base_sets_what_the_unit_price_is_per() -> None:
    category = CategoryFactory.create(unit_price_base="100ml")
    live(net_quantity=Decimal("500"), net_quantity_unit="ml", category=category)
    unit = page().select_one(".product-price .unit-price")
    assert unit is not None
    assert digits(unit) == "244100"  # 2.44 per 100 ml
    assert "100 ml" in unit.get_text()


@pytest.mark.usefixtures("consumer_prices")
def test_a_product_with_no_net_quantity_shows_no_unit_price() -> None:
    live()
    assert page().select_one(".unit-price") is None


@pytest.mark.usefixtures("consumer_prices")
def test_an_on_request_product_shows_no_unit_price() -> None:
    live(
        net_quantity=Decimal("500"),
        net_quantity_unit="ml",
        sales_mode=Product.SalesMode.ON_REQUEST,
    )
    assert page().select_one(".unit-price") is None


@pytest.mark.usefixtures("consumer_prices")
@pytest.mark.parametrize("language", configured_languages())
def test_the_unit_price_uses_the_country_of_the_price(language: str) -> None:
    live(net_quantity=Decimal("500"), net_quantity_unit="ml")
    html = page(language)
    data = html.select_one(".product-price data")
    if data is None:  # a language whose country has no VAT rate in the fixture: no price
        assert html.select_one(".unit-price") is None
        return
    shown = Decimal(data["value"])
    assert shown == gross(language).quantize(Decimal("0.01"))
    unit = html.select_one(".product-price .unit-price")
    assert unit is not None
    expected = (shown * 2).quantize(Decimal("0.01"))
    assert digits(unit) == str(expected).replace(".", "")


@pytest.mark.usefixtures("consumer_prices")
def test_a_variant_carries_its_own_measure_else_the_products() -> None:
    product = live(kind=Product.Kind.VARIABLE, net_quantity=Decimal("500"), net_quantity_unit="ml")
    own = VariantFactory.create(
        product=product,
        sku="OIL-1L",
        is_default=True,
        net_quantity=Decimal("1"),
        net_quantity_unit="l",
    )
    inherits = VariantFactory.create(product=product, sku="OIL-500")
    for variant in (own, inherits):
        VariantTranslationFactory.create(
            variant=variant, language=primary_language(), label=variant.sku, status=PUBLISHED
        )
    prices = {
        item.select_one("input")["value"]: item.select_one(".variant-price .unit-price")
        for item in page().select(".product-variants li")
    }
    assert digits(prices["OIL-1L"]) == "1220"  # 12.20 per l
    assert digits(prices["OIL-500"]) == "2440"  # the product's 500 ml


# --- cards


@pytest.mark.usefixtures("consumer_prices")
def test_a_card_shows_the_unit_price_next_to_the_price() -> None:
    product = live(net_quantity=Decimal("500"), net_quantity_unit="ml")
    unit = BeautifulSoup(card_html(product), "html.parser").select_one(
        ".product-card-price .unit-price"
    )
    assert unit is not None
    assert digits(unit) == "2440"


@pytest.mark.usefixtures("consumer_prices")
def test_a_card_without_a_net_quantity_shows_no_unit_price() -> None:
    assert "unit-price" not in card_html(live())


@pytest.mark.usefixtures("consumer_prices")
def test_the_price_path_rounds_half_up() -> None:
    live(net_quantity=Decimal("8"), net_quantity_unit="l")
    unit = page().select_one(".product-price .unit-price")
    assert unit is not None
    assert digits(unit) == "153"  # 12.20 gross for 8 l is 1.525 per l: half up, not half even


@pytest.mark.usefixtures("consumer_prices")
def test_a_surcharged_variant_without_its_own_measure_shows_no_unit_price() -> None:
    product = live(kind=Product.Kind.VARIABLE, net_quantity=Decimal("1"), net_quantity_unit="l")
    plain = VariantFactory.create(product=product, sku="OIL-PLAIN", is_default=True)
    surcharged = VariantFactory.create(
        product=product, sku="OIL-BIG", price_net_override=Decimal("20.00")
    )
    for variant in (plain, surcharged):
        VariantTranslationFactory.create(
            variant=variant, language=primary_language(), label=variant.sku, status=PUBLISHED
        )
    items = {
        item.select_one("input")["value"]: item.select_one(".variant-price .unit-price")
        for item in page().select(".product-variants li")
    }
    assert items["OIL-PLAIN"] is not None
    assert items["OIL-BIG"] is None


@pytest.mark.usefixtures("consumer_prices")
def test_a_free_product_shows_no_unit_price() -> None:
    live(
        net_quantity=Decimal("500"),
        net_quantity_unit="ml",
        price_net=None,
        sales_mode=Product.SalesMode.CATALOG_ONLY,
    )
    assert page().select_one(".unit-price") is None


@pytest.mark.usefixtures("consumer_prices")
def test_the_unit_price_follows_the_net_amount_of_a_business_net_view() -> None:
    live(net_quantity=Decimal("500"), net_quantity_unit="ml")
    client = Client()
    session = client.session
    session["tax_business_net_view"] = True  # the tax app's opt-in key (MQ-12)
    session.save()
    response = client.get(product_url(primary_language(), f"oil-{primary_language()}"))
    html = BeautifulSoup(response.content, "html.parser")
    data = html.select_one(".product-price data")
    assert data is not None
    assert data["value"] == "10.00"
    unit = html.select_one(".product-price .unit-price")
    assert unit is not None
    assert digits(unit) == "2000"  # 10.00 net for 500 ml = 20.00 per l


@pytest.mark.usefixtures("consumer_prices")
def test_the_unit_price_comes_before_the_price_note() -> None:
    live(net_quantity=Decimal("500"), net_quantity_unit="ml")
    price = page().select_one(".product-price")
    classes = [tag.get("class", [""])[0] for tag in price.find_all(["data", "small"])]
    assert classes.index("unit-price") < classes.index("price-note")


@pytest.mark.usefixtures("consumer_prices")
def test_cards_read_the_category_in_one_query() -> None:
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    vendor = VendorFactory.create(status=Vendor.Status.ACTIVE, sells_online=True)

    def products(count: int) -> list[Product]:
        for _ in range(count):
            ProductFactory.create(
                vendor=vendor,
                net_quantity=Decimal("500"),
                net_quantity_unit="ml",
                category=CategoryFactory.create(unit_price_base="100ml"),
            )
        return list(Product.objects.select_related("vendor").order_by("pk"))

    two = products(2)
    services.product_cards(two, primary_language())  # warm the operator cache
    two = list(Product.objects.select_related("vendor").filter(pk__in=[p.pk for p in two]))
    with CaptureQueriesContext(connection) as small:
        services.product_cards(two, primary_language())
    five = products(3)
    assert len(five) == 5
    with CaptureQueriesContext(connection) as big:
        services.product_cards(five, primary_language())
    assert len(big) == len(small)
