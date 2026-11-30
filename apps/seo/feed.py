"""SEO.3: the Google Merchant product feed of one language (spec 10). Gathers the products,
their consumer prices (TAX.12) and the vendors' gross shipping entries (SHP.11), and hands them
to the pure `feed_engine`. Reads only.

A language lists the products with a published text of their own in it (the sitemap rule): the
primary language every product, Italian the ones with a published Italian text, the migrated
ones included (D-18 bis). The price is the one a buyer in the operator's country pays
(`current_operator()`); when the tax engine cannot decide, the product is left out, never listed
net. The sale price is not published yet: the regular price is never below checkout.
"""

from django.utils.html import strip_tags

from apps.catalog import slugs
from apps.catalog.models import ProductStatus, ProductTranslation
from apps.core import translations
from apps.core.i18n import primary_language
from apps.core.money import CURRENCY
from apps.core.services import current_operator
from apps.core.site_url import absolute_url, site_root_url
from apps.tax.prices import PriceUnavailable, consumer_price
from apps.vendors.models import Vendor

from . import feed_engine as engine
from .merchant_shipping import merchant_shipping_gross


def feed_products(language: str) -> list[engine.FeedProduct]:
    """The snapshots of the language's candidates; the engine decides what is listed."""
    country = str(current_operator().country)
    rows = list(
        ProductTranslation.objects.filter(
            language=language,
            status=translations.PUBLISHED,
            slug__gt="",
            product__status=ProductStatus.PUBLISHED,
            product__vendor__status=Vendor.Status.ACTIVE,
        )
        .select_related("product__vendor", "product__brand")
        .order_by("product_id")
    )
    vendors = {row.product.vendor_id: row.product.vendor for row in rows}
    shipping: dict[int, list[engine.FeedShipping]] = {}
    for gross in merchant_shipping_gross(vendors.values()).entries:
        entry = gross.entry
        shipping.setdefault(entry.vendor_id, []).append(
            engine.FeedShipping(
                country=entry.country,
                service=entry.service,
                price=gross.price,
                currency=entry.currency,
                min_weight_kg=entry.min_weight_kg,
                max_weight_kg=entry.max_weight_kg,
                postal_codes=entry.postal_codes,
            )
        )
    return [_snapshot(row, language, country, shipping) for row in rows]


def _snapshot(
    row: ProductTranslation,
    language: str,
    country: str,
    shipping: dict[int, list[engine.FeedShipping]],
) -> engine.FeedProduct:
    product = row.product
    price = None
    if product.sales_mode == engine.BUY and product.price_net is not None:
        try:
            price = consumer_price(
                product.price_net, product.fiscal_category, vendor=product.vendor, country=country
            ).gross
        except PriceUnavailable:
            price = None
    path = slugs.product_path(language, row.slug, default_language=primary_language())
    legacy = product.legacy_wp_id_it if language == "it" else product.legacy_wp_id_en
    return engine.FeedProduct(
        product_id=product.pk,
        language=language,
        status=product.status,
        sales_mode=product.sales_mode,
        stock_status=product.stock_status,
        title=row.title,
        description=strip_tags(row.description or row.short_description),
        link=absolute_url(None, path),
        price_gross=price,
        currency=CURRENCY,
        legacy_id=legacy,
        gtin=product.gtin,
        mpn=product.mpn,
        brand=product.brand.name if product.brand else "",
        google_category_id=product.google_category_id,
        weight_kg=product.weight_kg,
        shipping=tuple(shipping.get(product.vendor_id, ())),
    )


def google_feed_xml(language: str, *, title: str = "") -> str:
    items = engine.build_items(feed_products(language))
    return engine.feed_xml(
        items, title=title or "Products", link=site_root_url(), language=language
    )
