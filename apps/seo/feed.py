"""SEO.3: the Google Merchant product feed of one language (spec 10). Gathers the products,
their consumer prices (TAX.12) and the vendors' gross shipping entries (SHP.11), and hands them
to the pure `feed_engine`. Reads only.

A language lists the products with a published text of their own in it (the sitemap rule): the
primary language every product, Italian the ones with a published Italian text, the migrated
ones included (D-18 bis). The price is the one a buyer in the operator's country pays
(`current_operator()`); when the tax engine cannot decide, the product is left out, never listed
net. The sale price is not published yet: the regular price is never below checkout.

Which products a language shows is the sitemap's own predicate (`public_product_texts`). A
simple product is one item; a variable product is one item per variant (`item_group_id` = the
parent's public id) with the variant's own price, GTIN, MPN, weight and stock, and size, colour
or material as the Google attributes. A variable product without variants is not listed.
`image_link` is the absolute URL (`SITE_BASE_URL`) of the cover rendition, then up to ten
`additional_image_link`; a product without an image is left out (Merchant rejects it). Images,
variants and their options are prefetched: the query count does not grow with the products.
"""

import logging
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal

from django.db.models import Prefetch, QuerySet
from django.utils import translation
from django.utils.html import strip_tags
from django.utils.translation import gettext as _

from apps.catalog import engine as catalog_engine
from apps.catalog import slugs
from apps.catalog.models import Product, ProductImage, ProductTranslation, Variant
from apps.core.i18n import primary_language
from apps.core.images import prefetch_renditions, rendition_or_original
from apps.core.money import CURRENCY
from apps.core.services import current_operator
from apps.core.site_url import absolute_url, site_root_url
from apps.shipping.engine import SkippedMethod
from apps.tax.prices import PriceTables, PriceUnavailable, consumer_price, load_tables

from . import feed_engine as engine
from .merchant_shipping import GrossMerchantShipping, merchant_shipping_gross
from .sitemaps import public_product_texts

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FeedReport:
    """The candidates of a language and what the shipping export left out (SHP.11): a country
    skipped for a vendor's method has no shipping entry, so staff must see why it disappeared.
    `left_out` counts the items checkout cannot ship (`engine.shipping_gap`, the reason codes of
    SEO.21): they are not listed, never listed without shipping."""

    products: list[engine.FeedProduct]
    skipped: tuple[SkippedMethod, ...] = ()
    unpriced: int = 0  # products for sale left without a price (tax engine could not decide)
    no_tax_table: bool = False  # no tax table at all: every product is unpriced
    left_out: dict[str, int] = field(default_factory=dict)  # items without shipping, by reason

    def skipped_countries(self) -> dict[str, int]:
        """Per country, how many methods were skipped (the empty key is a method-wide skip)."""
        return dict(sorted(Counter(item.country for item in self.skipped).items()))


def feed_shipping(gross: GrossMerchantShipping) -> engine.FeedShipping:
    """The feed's entry for a gross export entry, with the method's threshold and the price
    checkout charges once an item reaches it (`engine.applicable_shipping` applies them)."""
    entry = gross.entry
    return engine.FeedShipping(
        country=entry.country,
        service=entry.service,
        price=gross.price,
        currency=entry.currency,
        weight_kg=entry.weight_kg,
        postal_codes=gross.postal_codes,
        free_from=entry.goods_threshold,
        free_price=gross.price_free,
    )


def feed_products(language: str) -> list[engine.FeedProduct]:
    return feed_report(language).products


def candidate_rows(language: str) -> list[ProductTranslation]:
    """The product texts a language lists, with their vendor, brand, category, images and
    variants loaded (a fixed number of queries)."""
    images = Prefetch("product__images", queryset=ProductImage.objects.select_related("image"))
    variants = Prefetch(
        "product__variants",
        queryset=Variant.objects.prefetch_related(
            "variant_options__attribute", "variant_options__value__translations"
        ),
    )
    candidates: QuerySet[ProductTranslation] = (
        public_product_texts(language)
        .select_related("product__vendor", "product__brand", "product__category")
        .prefetch_related(images)
        .prefetch_related(variants)
        .order_by("product_id")
    )
    rows = list(candidates)
    prefetch_renditions(img.image for row in rows for img in row.product.images.all())
    return rows


def tables_or_none() -> PriceTables | None:
    """The tax tables, read once per run; None when there is none (nothing can be priced)."""
    try:
        return load_tables()
    except PriceUnavailable:
        logger.warning("Merchant feed: no tax table, no product can be priced")
        return None


def feed_report(language: str) -> FeedReport:
    """The snapshots of the language's candidates (the engine decides what is listed) and the
    shipping skips, each logged with vendor, method, country and reason."""
    country = str(current_operator().country)
    rows = candidate_rows(language)
    vendors = {row.product.vendor_id: row.product.vendor for row in rows}
    shipping: dict[int, list[engine.FeedShipping]] = {}
    export = merchant_shipping_gross(vendors.values())
    skips: dict[int, set[str]] = {}
    for item in export.skipped:
        skips.setdefault(item.vendor_id, set()).add(item.reason)
        logger.warning(
            "Merchant feed %s: shipping skipped for vendor %s, method %s, country %s: %s%s",
            language,
            item.vendor_id,
            item.method_key,
            item.country or "-",
            item.reason,
            f" {item.detail}" if item.detail else "",
        )
    for gross in export.entries:
        shipping.setdefault(gross.entry.vendor_id, []).append(feed_shipping(gross))
    try:
        tables = load_tables()  # once per feed, not per product
    except PriceUnavailable:
        tables = None
        logger.warning("Merchant feed %s: no tax table, no product can be priced", language)
    out: list[engine.FeedProduct] = []
    unpriced = 0
    for row in rows:
        items = _snapshots(row, language, country, shipping, tables)
        out.extend(items)
        product = row.product
        if (
            product.sales_mode == engine.BUY
            and product.price_net is not None
            and any(item.price_gross is None for item in items)
        ):
            unpriced += 1  # a product with a price the tax engine could not turn into a gross one
    if unpriced and tables is not None:
        logger.warning(
            "Merchant feed %s: %s products left unpriced by the tax engine", language, unpriced
        )
    left_out = _left_out(out, skips)
    for reason, count in left_out.items():
        logger.warning(
            "Merchant feed %s: %s items left out, checkout cannot ship them: %s",
            language,
            count,
            reason,
        )
    return FeedReport(out, tuple(export.skipped), unpriced, tables is None, left_out)


def _left_out(products: list[engine.FeedProduct], skips: dict[int, set[str]]) -> dict[str, int]:
    """Per reason, the items that would be listed but that checkout cannot ship. An item counts
    once: an unpriced one is in `unpriced` already."""
    reasons: Counter[str] = Counter()
    for item in products:
        if not engine.listed(item):
            continue
        vendor_skips = skips.get(item.vendor_id, set()) if item.vendor_id is not None else set()
        reason = engine.shipping_gap(item, vendor_skips)
        if reason is not None:
            reasons[reason] += 1
    return dict(sorted(reasons.items()))


IMAGE_FILTER = "width-1200"  # a rendition the image job makes (core.images.EXTRA_OPERATIONS)
GOOGLE_ATTRIBUTES = ("size", "color", "material")  # attribute codes with a Google name


def _gross(
    net: Decimal | None, product: Product, country: str, tables: PriceTables | None
) -> Decimal | None:
    if tables is None or product.sales_mode != engine.BUY or net is None:
        return None
    try:
        return consumer_price(
            net, product.fiscal_category, vendor=product.vendor, country=country, tables=tables
        ).gross
    except PriceUnavailable:
        return None


def _url(row: ProductImage) -> str:
    return absolute_url(None, rendition_or_original(row.image, IMAGE_FILTER)[0])


def _images(rows: list[ProductImage]) -> tuple[str, tuple[str, ...]]:
    return (_url(rows[0]), tuple(_url(r) for r in rows[1:])) if rows else ("", ())


def _attributes(variant: Variant, language: str) -> tuple[tuple[str, str], ...]:
    found = []
    for option in variant.variant_options.all():
        code = option.attribute.code
        if code not in GOOGLE_ATTRIBUTES:
            continue
        labels = {t.language: t.label for t in option.value.translations.all() if t.label}
        label = labels.get(language) or labels.get(primary_language()) or option.value.value
        found.append((code, label))
    return tuple(found)


def _snapshots(
    row: ProductTranslation,
    language: str,
    country: str,
    shipping: dict[int, list[engine.FeedShipping]],
    tables: PriceTables | None,
    countries: Sequence[str] = (),
) -> list[engine.FeedProduct]:
    """The snapshots of one text; `countries` also prices each one for those target countries
    (SEO.21 decides from them whether the link names a country)."""
    product = row.product

    def prices(net: Decimal | None) -> tuple[tuple[str, Decimal | None], ...]:
        return tuple((c, _gross(net, product, c, tables)) for c in countries)

    gallery = [r for r in product.images.all() if r.variant_id is None]
    path = slugs.product_path(language, row.slug, default_language=primary_language())
    legacy = product.legacy_wp_id_it if language == "it" else product.legacy_wp_id_en
    base = engine.FeedProduct(
        public_id=str(product.public_id),
        language=language,
        status=product.status,
        sales_mode=product.sales_mode,
        stock_status=product.stock_status,
        title=row.title,
        description=strip_tags(row.description or row.short_description),
        link=absolute_url(None, path),
        price_gross=_gross(product.price_net, product, country, tables),
        currency=CURRENCY,
        legacy_id=legacy,
        gtin=product.gtin,
        mpn=product.mpn,
        brand=product.brand.name if product.brand else "",
        google_category_id=product.google_category_id,
        weight_kg=product.weight_kg,
        shipping=tuple(shipping.get(product.vendor_id, ())),
        vendor_id=product.vendor_id,
        vendor_public_id=str(product.vendor.public_id),
        country_prices=prices(product.price_net),
    )
    shared = catalog_engine.gallery_selection(gallery, language)
    if product.kind != Product.Kind.VARIABLE:
        link, more = _images(shared)
        return [replace(base, image_link=link, additional_images=more)]
    items = []
    # A migrated variable product was one item whose id was the legacy post id: the main
    # variant (`Variant.is_default`, else the lowest position) keeps it, so Merchant history
    # follows. If the engine drops that variant (not listed, or checkout cannot ship it), the id
    # passes to the next one the feed lists.
    variants = sorted(product.variants.all(), key=lambda v: (not v.is_default, v.position, v.pk))
    for variant in variants:
        own = [r for r in product.images.all() if r.variant_id == variant.pk]
        cover = next((r for r in product.images.all() if r.pk == variant.cover_image_id), None)
        shown = catalog_engine.variant_gallery(own, gallery, cover, language) or shared
        link, more = _images(shown)
        net = catalog_engine.public_variant_price(product, variant)
        items.append(
            replace(
                base,
                public_id=str(variant.public_id),
                item_group_id=str(product.public_id),
                legacy_id=None,  # given below to the main variant that is listed
                stock_status=variant.stock_status,
                price_gross=_gross(net, product, country, tables),
                country_prices=prices(net),
                gtin=variant.gtin,
                mpn=variant.mpn,
                weight_kg=product.weight_kg
                if variant.weight_kg_override is None
                else variant.weight_kg_override,
                image_link=link,
                additional_images=more,
                attributes=_attributes(variant, language),
            )
        )
    for index, item in enumerate(items):
        if engine.build_item(item) is not None:
            items[index] = replace(item, legacy_id=legacy)
            break
    return items


def google_feed_xml(language: str, *, title: str = "") -> str:
    items = engine.build_items(feed_products(language))
    with translation.override(language):
        channel_title = title or str(_("Products"))
    return engine.feed_xml(items, title=channel_title, link=site_root_url(), language=language)
