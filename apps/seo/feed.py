"""SEO.3: the Google Merchant product feed of one language (spec 10). Gathers the products,
their consumer prices (TAX.12) and the vendors' gross shipping entries (SHP.11), and hands them
to the pure `feed_engine`. Reads only.

A language lists the products with a published text of their own in it (the sitemap rule): the
primary language every product, Italian the ones with a published Italian text, the migrated
ones included (D-18 bis). The price is the one a buyer in the operator's country pays
(`current_operator()`); when the tax engine cannot decide, the product is left out, never listed
net. The sale price (`g:sale_price`, `g:sale_price_effective_date`) is the sale's net price through
the same tax path, so it is gross; a variant with its own price override never gets the product's
sale (owner decision Q1). It is published only while the checkout applies sales
(`SALE_APPLIED_AT_CHECKOUT`, off today: the cart still charges the regular price), because a
shown price is never below checkout.

Which products a language shows is the sitemap's own predicate (`public_product_texts`). A
simple product is one item; a variable product is one item per variant (`item_group_id` = the
parent's public id) with the variant's own price, GTIN, MPN, weight and stock, and size, colour
or material as the Google attributes. A variable product without variants is not listed.
`image_link` is the absolute URL (`SITE_BASE_URL`) of the cover rendition, then up to ten
`additional_image_link`; a product without an image is left out (Merchant rejects it). Images,
variants and their options are prefetched: the query count does not grow with the products.

Known limit: `not_deliverable_postal_codes` (shipping exclusions) are not in the item XML, because
`g:shipping` has no exclusion attribute (lane-a decision, 2026-12-01). The operator sets them in the
Merchant Center account's shipping settings (docs/dev/merchant-feed.md).

The route (`feed_views`) serves `cached_feed_xml`: a cache keyed by language and a fingerprint of
the catalogue (the sitemap version, the products and variants count and latest change) that a
product or variant save moves, so a price, stock or status change purges it. A tax or shipping
table change waits for the TTL (`CACHE_SECONDS`), which never outlives the next sale boundary, so a
sale starts and ends on time (the edges are absolute datetimes, so no time-zone conversion is
needed). The cache is per worker process (the project has no shared cache backend): each worker
builds its own copy, once at a time. Images and texts are in the fingerprint; a new rendition
file alone waits for the TTL. Follow-up: hook the SEO.6 purge when that lands.
"""

import datetime as dt
import hashlib
import logging
import time
import uuid
from collections import Counter
from dataclasses import dataclass, replace
from decimal import Decimal

from django.core.cache import cache
from django.db.models import Count, Max, Min, Prefetch, Q, QuerySet
from django.utils import timezone, translation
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
from apps.core.sitemap_version import sitemap_version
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
    images = Prefetch("product__images", queryset=ProductImage.objects.select_related("image"))
    variants = Prefetch(
        "product__variants",
        queryset=Variant.objects.prefetch_related(
            "variant_options__attribute", "variant_options__value__translations"
        ),
    )
    candidates: QuerySet[ProductTranslation] = (
        public_product_texts(language)
        .select_related("product__vendor", "product__brand")
        .prefetch_related(images)
        .prefetch_related(variants)
        .order_by("product_id")
    )
    rows = list(candidates)
    prefetch_renditions(img.image for row in rows for img in row.product.images.all())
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
    return FeedReport(out, tuple(export.skipped), unpriced, tables is None)


IMAGE_FILTER = "width-1200"  # a rendition the image job makes (core.images.EXTRA_OPERATIONS)
SALE_APPLIED_AT_CHECKOUT = False  # flip with the checkout (ORD.3) charging the sale price
CACHE_SECONDS = 900
BUILD_LOCK_SECONDS = 60  # a crashed builder's lock expires
BUILD_WAIT_SECONDS = 10  # how long a request waits for the builder before building itself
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


def _sale(
    product: Product, override: Decimal | None, country: str, tables: PriceTables | None
) -> tuple[Decimal | None, dt.datetime | None, dt.datetime | None]:
    if not SALE_APPLIED_AT_CHECKOUT or override is not None or product.sale_price_net is None:
        return None, None, None
    return (
        _gross(product.sale_price_net, product, country, tables),
        product.sale_from,
        product.sale_to,
    )


def _snapshots(
    row: ProductTranslation,
    language: str,
    country: str,
    shipping: dict[int, list[engine.FeedShipping]],
    tables: PriceTables | None,
) -> list[engine.FeedProduct]:
    product = row.product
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
    )
    sale_gross, sale_from, sale_to = _sale(product, None, country, tables)
    base = replace(base, sale_price_gross=sale_gross, sale_from=sale_from, sale_to=sale_to)
    shared = catalog_engine.gallery_selection(gallery, language)
    if product.kind != Product.Kind.VARIABLE:
        link, more = _images(shared)
        return [replace(base, image_link=link, additional_images=more)]
    items = []
    # A migrated variable product was one item whose id was the legacy post id: the main
    # variant (`Variant.is_default`, else the lowest position) keeps it, so Merchant history
    # follows. If the engine drops that variant, the id passes to the next one listed.
    variants = sorted(product.variants.all(), key=lambda v: (not v.is_default, v.position, v.pk))
    for variant in variants:
        own = [r for r in product.images.all() if r.variant_id == variant.pk]
        cover = next((r for r in product.images.all() if r.pk == variant.cover_image_id), None)
        shown = catalog_engine.variant_gallery(own, gallery, cover, language) or shared
        link, more = _images(shown)
        net = catalog_engine.public_variant_price(product, variant)
        sale_gross, sale_from, sale_to = _sale(product, variant.price_net_override, country, tables)
        items.append(
            replace(
                base,
                public_id=str(variant.public_id),
                item_group_id=str(product.public_id),
                legacy_id=None,  # given below to the main variant that is listed
                stock_status=variant.stock_status,
                price_gross=_gross(net, product, country, tables),
                sale_price_gross=sale_gross,
                sale_from=sale_from,
                sale_to=sale_to,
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
        if engine.listed(item):
            items[index] = replace(item, legacy_id=legacy)
            break
    return items


def render_feed(report: FeedReport, language: str, *, title: str = "") -> str:
    items = engine.build_items(report.products, timezone.now())
    with translation.override(language):
        channel_title = title or str(_("Products"))
    return engine.feed_xml(items, title=channel_title, link=site_root_url(), language=language)


def google_feed_xml(language: str, *, title: str = "") -> str:
    return render_feed(feed_report(language), language, title=title)


def cache_seconds(now: dt.datetime) -> int:
    """The TTL: `CACHE_SECONDS`, cut at the next sale start or end so no sale is shown late."""
    edges = Product.objects.filter(sale_price_net__isnull=False).aggregate(
        start=Min("sale_from", filter=Q(sale_from__gt=now)),
        end=Min("sale_to", filter=Q(sale_to__gt=now)),
    )
    waits = [int((edge - now).total_seconds()) + 1 for edge in edges.values() if edge]
    return max(1, min([CACHE_SECONDS, *waits]))


def _fingerprint(language: str) -> str:
    """What the cache key follows: the sitemap version, and the count and latest change of the
    products, their variants, their images and the texts of `language` (an Italian text published
    later adds the product to the `it` feed). A new rendition file is not here: a cover that
    changes without a `ProductImage` save shows after the TTL."""
    parts = [f"v{sitemap_version()}"]
    for model, rows in (
        ("p", Product.objects.all()),
        ("v", Variant.objects.all()),
        ("i", ProductImage.objects.all()),
        ("t", ProductTranslation.objects.filter(language=language)),
    ):
        found = rows.aggregate(n=Count("pk"), last=Max("updated_at"))
        parts.append(f"{model}{found['n']}:{found['last']}")
    return ":".join(parts)


def skipped_key(language: str) -> str:
    return f"seo:feed:skipped:{language}"


def feed_skipped_countries(language: str) -> dict[str, int]:
    """Per country, how many shipping methods the last feed build of `language` left out, so
    staff see why a country has no shipping in the feed (also logged on every rebuild). Built
    on demand when no feed was built yet in this process (the cache is per worker)."""
    found: dict[str, int] | None = cache.get(skipped_key(language))
    return found if found is not None else feed_report(language).skipped_countries()


def _build(language: str, key: str) -> str:
    now = timezone.now()
    report = feed_report(language)
    xml = render_feed(report, language)
    ttl = cache_seconds(now)
    cache.set(key, xml, ttl)
    cache.set(skipped_key(language), report.skipped_countries(), ttl)
    return xml


def feed_cache_key(language: str) -> str:
    """The cache key of the feed of `language` as it is now (follows `_fingerprint`)."""
    return "seo:feed:" + hashlib.sha256(f"{language}:{_fingerprint(language)}".encode()).hexdigest()


def cached_feed_xml(language: str) -> str:
    """The feed of `language`, cached per worker process (there is no shared cache backend; the
    key is `feed_cache_key`). On a miss one builder runs per process (`cache.add` lock holding a
    token of its own: a builder that outlives the lock never releases another's); concurrent
    requests wait for its copy instead of rebuilding the whole feed.

    A failed build releases the lock at once, but waiters do not learn of the failure: each waits
    up to `BUILD_WAIT_SECONDS`, then builds for itself (a failure marker would let them fail fast;
    not needed while the build is rare and read only)."""
    key = feed_cache_key(language)
    xml: str | None = cache.get(key)
    if xml is not None:
        return xml
    lock = key + ":lock"
    token = uuid.uuid4().hex
    if cache.add(lock, token, BUILD_LOCK_SECONDS):
        try:
            return _build(language, key)
        finally:
            if cache.get(lock) == token:
                cache.delete(lock)
    deadline = time.monotonic() + BUILD_WAIT_SECONDS
    while time.monotonic() < deadline:
        time.sleep(0.05)
        xml = cache.get(key)
        if xml is not None:
            return xml
    return _build(language, key)  # the builder failed or is slow: build rather than fail
