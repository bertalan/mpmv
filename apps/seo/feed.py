"""SEO.3: the Google Merchant product feed of one language (spec 10). Gathers the products,
their consumer prices (TAX.12) and the vendors' gross shipping entries (SHP.11), and hands them
to the pure `feed_engine`. Reads only.

A language lists the products with a published text of their own in it (the sitemap rule): the
primary language every product, Italian the ones with a published Italian text, the migrated
ones included (D-18 bis). The price is the one a buyer in the operator's country pays
(`current_operator()`); when the tax engine cannot decide, the product is left out, never listed
net. The sale price is not published yet: the regular price is never below checkout.

Which products a language shows is the sitemap's own predicate (`public_product_texts`). One item
per product, with no `image_link` and no variants yet: both come in SEO.3 2/n (the cover rendition
and one item per variant with `item_group_id` are a second query set and their own tests).
"""

import logging
from collections import Counter
from dataclasses import dataclass

from django.utils import translation
from django.utils.html import strip_tags
from django.utils.translation import gettext as _

from apps.catalog import slugs
from apps.catalog.models import ProductTranslation
from apps.core.i18n import primary_language
from apps.core.money import CURRENCY
from apps.core.services import current_operator
from apps.core.site_url import absolute_url, site_root_url
from apps.shipping.engine import SkippedMethod
from apps.tax.prices import PriceTables, PriceUnavailable, consumer_price, load_tables

from . import feed_engine as engine
from .merchant_shipping import merchant_shipping_gross
from .sitemaps import public_product_texts

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FeedReport:
    """The candidates of a language and what the shipping export left out (SHP.11): a country
    skipped for a vendor's method has no shipping entry, so staff must see why it disappeared."""

    products: list[engine.FeedProduct]
    skipped: tuple[SkippedMethod, ...] = ()
    unpriced: int = 0  # products for sale left without a price (tax engine could not decide)
    no_tax_table: bool = False  # no tax table at all: every product is unpriced

    def skipped_countries(self) -> dict[str, int]:
        """Per country, how many methods were skipped (the empty key is a method-wide skip)."""
        return dict(sorted(Counter(item.country for item in self.skipped).items()))


def feed_products(language: str) -> list[engine.FeedProduct]:
    return feed_report(language).products


def feed_report(language: str) -> FeedReport:
    """The snapshots of the language's candidates (the engine decides what is listed) and the
    shipping skips, each logged with vendor, method, country and reason."""
    country = str(current_operator().country)
    rows = list(
        public_product_texts(language)
        .select_related("product__vendor", "product__brand")
        .order_by("product_id")
    )
    vendors = {row.product.vendor_id: row.product.vendor for row in rows}
    shipping: dict[int, list[engine.FeedShipping]] = {}
    export = merchant_shipping_gross(vendors.values())
    for item in export.skipped:
        logger.warning(
            "Merchant feed %s: shipping skipped for vendor %s, method %s, country %s: %s",
            language,
            item.vendor_id,
            item.method_key,
            item.country or "-",
            item.reason,
        )
    for gross in export.entries:
        entry = gross.entry
        shipping.setdefault(entry.vendor_id, []).append(
            engine.FeedShipping(
                country=entry.country,
                service=entry.service,
                price=gross.price,
                currency=entry.currency,
                min_weight_kg=entry.min_weight_kg,
                max_weight_kg=entry.max_weight_kg,
                postal_codes=gross.postal_codes,
            )
        )
    try:
        tables = load_tables()  # once per feed, not per product
    except PriceUnavailable:
        tables = None
        logger.warning("Merchant feed %s: no tax table, no product can be priced", language)
    products = [_snapshot(row, language, country, shipping, tables) for row in rows]
    unpriced = sum(
        1
        for row, item in zip(rows, products, strict=True)
        if row.product.sales_mode == engine.BUY
        and row.product.price_net is not None
        and item.price_gross is None
    )
    if unpriced and tables is not None:
        logger.warning(
            "Merchant feed %s: %s products left unpriced by the tax engine", language, unpriced
        )
    return FeedReport(products, tuple(export.skipped), unpriced, tables is None)


def _snapshot(
    row: ProductTranslation,
    language: str,
    country: str,
    shipping: dict[int, list[engine.FeedShipping]],
    tables: PriceTables | None,
) -> engine.FeedProduct:
    product = row.product
    price = None
    if tables is not None and product.sales_mode == engine.BUY and product.price_net is not None:
        try:
            price = consumer_price(
                product.price_net,
                product.fiscal_category,
                vendor=product.vendor,
                country=country,
                tables=tables,
            ).gross
        except PriceUnavailable:
            price = None
    path = slugs.product_path(language, row.slug, default_language=primary_language())
    legacy = product.legacy_wp_id_it if language == "it" else product.legacy_wp_id_en
    return engine.FeedProduct(
        public_id=str(product.public_id),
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
    with translation.override(language):
        channel_title = title or str(_("Products"))
    return engine.feed_xml(items, title=channel_title, link=site_root_url(), language=language)
