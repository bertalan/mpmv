"""VEN.6 / D-19, derived at read time: a vendor without a payout account ready for payouts is
on request everywhere buyers meet its products, and the vendor's own on-request mode overrides
a product set to `buy`. No backfill: the answer comes from the account row (or its absence).

Lives in payments because only payments may know both the account row and the storefront.
"""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.test import Client
from django.utils.html import escape
from wagtail.models import Site

from apps.cart import services as cart
from apps.cart.tests.factories import CartFactory
from apps.catalog import product_pages
from apps.catalog import services as catalog
from apps.catalog.models import Product
from apps.catalog.services import ListingFilter
from apps.catalog.tests.factories import ProductFactory, ProductTranslationFactory
from apps.core.i18n import configured_languages, primary_language
from apps.core.models import PlatformOperator, TranslationStatus
from apps.core.tests.factories import PlatformOperatorFactory
from apps.payments import stripe_engine
from apps.payments.tests.factories import ConnectedAccountFactory
from apps.tax.prices import consumer_price
from apps.vendors import services as vendors
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import SalesTermsVersionFactory, VendorFactory
from tests.i18n import product_url, translated

pytestmark = pytest.mark.django_db

PRICE = Decimal("12.34")
ON_REQUEST = translated("Price on request")


@pytest.fixture(autouse=True)
def _site_allows_indexing() -> None:
    apps.get_model("seo", "SeoSettings").objects.create(
        site=Site.objects.get(is_default_site=True), allow_indexing=True
    )


def ready(vendor: Vendor) -> None:
    ConnectedAccountFactory.create(vendor=vendor, status=stripe_engine.ACTIVE)


def live(vendor: Vendor, **kwargs: Any) -> Product:
    kwargs.setdefault("status", Product.Status.PUBLISHED)
    kwargs.setdefault("stock_qty", 10)
    product = ProductFactory.create(vendor=vendor, price_net=PRICE, **kwargs)
    for language in configured_languages():
        ProductTranslationFactory.create(
            product=product,
            language=language,
            title=f"Mug {language}",
            slug=f"mug-{language}",
            status=TranslationStatus.PUBLISHED,
        )
    return product


def active_vendor(**fields: Any) -> Vendor:
    fields.setdefault("sales_mode_default", Vendor.SalesMode.BUY)
    return VendorFactory.create(status=Vendor.Status.ACTIVE, **fields)


def page(product: Product) -> product_pages.ProductPage:
    language = primary_language()
    found = product_pages.find(f"mug-{language}", language)
    assert found is not None
    assert found.product.pk == product.pk
    return found


def html(client: Client) -> str:
    language = primary_language()
    response = client.get(product_url(language, f"mug-{language}"))
    assert response.status_code == 200
    return response.content.decode()


def priced() -> set[int]:
    found = catalog.listing_products(filters=ListingFilter(price_min=Decimal("0.00")))
    return set(found.values_list("pk", flat=True))


# --- No payout account row at all: on request, consistently


def test_a_vendor_without_an_account_row_is_on_request_everywhere(client: Client) -> None:
    vendor = active_vendor()
    product = live(vendor)
    assert vendors.effective_sales_mode(product) == "on_request"
    shown = page(product)
    assert (shown.on_request, shown.purchasable, shown.price) == (True, False, None)
    text = html(client)
    assert escape(ON_REQUEST) in text
    assert "12.34" not in text
    assert "Add to cart" not in text
    assert '"offers"' not in text  # the page's JSON-LD has no offer either
    assert product.pk not in priced()
    with pytest.raises(ValidationError, match="on request"):
        cart.add_to_cart(CartFactory.create(), product)
    card = catalog.product_cards([product], primary_language())[0]
    assert card.price is None


@pytest.mark.usefixtures("consumer_prices")
def test_the_same_vendor_with_a_ready_account_sells_online(client: Client) -> None:
    vendor = active_vendor()
    ready(vendor)
    product = live(vendor)
    assert vendors.effective_sales_mode(product) == "buy"
    shown = page(product)
    assert (shown.on_request, shown.purchasable, shown.price) == (False, True, PRICE)
    text = html(client)
    # The page shows the consumer price with VAT (TAX.12): what checkout charges this vendor's
    # buyer in the operator's country (an English visitor's estimate).
    gross = consumer_price(PRICE, product.fiscal_category, vendor=vendor, country="IT").gross
    assert gross != PRICE
    assert f'value="{gross}"' in text
    assert escape(ON_REQUEST) not in text
    assert product.pk in priced()
    cart.add_to_cart(CartFactory.create(), product)
    assert catalog.product_cards([product], primary_language())[0].price == PRICE


@pytest.mark.parametrize("status", [stripe_engine.PENDING, stripe_engine.RESTRICTED])
def test_an_account_not_ready_for_payouts_keeps_the_vendor_on_request(status: str) -> None:
    vendor = active_vendor()
    ConnectedAccountFactory.create(vendor=vendor, status=status)
    product = live(vendor)
    assert page(product).on_request
    assert product.pk not in priced()
    with pytest.raises(ValidationError):
        cart.add_to_cart(CartFactory.create(), product)


# --- The vendor's own on-request mode overrides a product set to buy


def test_the_vendors_on_request_mode_overrides_a_buy_product(client: Client) -> None:
    vendor = active_vendor(sales_mode_default=Vendor.SalesMode.ON_REQUEST)
    ready(vendor)
    product = live(vendor, sales_mode=Product.SalesMode.BUY)
    shown = page(product)
    assert (shown.on_request, shown.purchasable) == (True, False)
    assert escape(ON_REQUEST) in html(client)
    assert product.pk not in priced()
    with pytest.raises(ValidationError, match="on request"):
        cart.add_to_cart(CartFactory.create(), product)


def test_the_buy_filter_is_one_query_for_many_vendors(
    django_assert_num_queries: Any,
) -> None:
    for _ in range(3):
        vendor = active_vendor()
        ready(vendor)
        live_without_text = ProductFactory.create(
            vendor=vendor, status=Product.Status.PUBLISHED, price_net=PRICE
        )
        assert live_without_text.pk
    # One constant lookup of the operator setting (VEN.35), then one query whatever the vendors.
    with django_assert_num_queries(2):
        assert len(priced()) == 3


# --- VEN.35: the operator setting `require_sales_terms` (versioned, off by default)


def _require_terms(on: bool) -> None:
    PlatformOperator.objects.all().delete()
    PlatformOperatorFactory.create(
        open_ended=True,
        valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC),
        require_sales_terms=on,
    )


def test_without_the_setting_a_vendor_without_terms_sells_by_purchase() -> None:
    _require_terms(False)
    vendor = active_vendor()
    ready(vendor)
    assert vendors.effective_sales_mode(live(vendor)) == "buy"
    assert vendors.vendor_sales_mode(vendor) == "buy"


def test_with_the_setting_a_vendor_without_terms_is_on_request() -> None:
    _require_terms(True)
    vendor = active_vendor()
    ready(vendor)
    product = live(vendor)
    assert vendors.effective_sales_mode(product) == "on_request"
    assert vendors.vendor_sales_mode(vendor) == "on_request"
    assert not Vendor.objects.filter(vendors.sells_online()).filter(pk=vendor.pk).exists()


def test_with_the_setting_a_vendor_with_terms_in_force_keeps_its_mode() -> None:
    _require_terms(True)
    vendor = active_vendor()
    ready(vendor)
    SalesTermsVersionFactory.create(vendor=vendor)
    assert vendors.effective_sales_mode(live(vendor)) == "buy"
    assert Vendor.objects.filter(vendors.sells_online()).filter(pk=vendor.pk).exists()
