"""SEO.21: the Google Merchant items of one enabled (country, language) pair (spec 10, owner
decisions 2026-12-07). Reads only. Needs human tax review: it publishes prices.

`merchant_items(pair)` reuses the SEO.3 snapshots (`feed._snapshots`) for one pair: the price is
the gross consumer price checkout charges in the pair's country (`consumer_price` with the
destination forced; the tax tables are loaded once per run), the shipping is the vendor's own
checkout quote for that country at the product's weight (SHP.11), `external_seller_id` is the
vendor's public id, `feed_label` the country and `content_language` the language. What is left
out is counted per reason and per item (a product, or each variant of a variable product), never
dropped silently: an item checkout cannot ship (no weight, no band for its weight) is left out,
never listed without shipping.

The link is the product URL under the pair's language. A variant item adds `?variant=<public id>`
and a country is named (`?country=XX`) only when the item's gross price differs between the
countries of the enabled pairs; the landing page that reads the parameter is SEO.23.
"""

import datetime as dt
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Protocol
from urllib.parse import urlencode

from django.db.models import Count
from django.utils import timezone

from apps.catalog.models import Category, Product, ProductStatus, SalesMode
from apps.core.money import CURRENCY
from apps.core.services import business_tz
from apps.shipping.engine import SKIP_WEIGHT_NOT_PRICED
from apps.vendors.models import Vendor

from . import feed
from . import feed_engine as engine
from . import feed_exclusion_engine as exclusion
from .feed_exclusions import _rule
from .feed_pairs import feed_pairs
from .merchant_shipping import SKIP_TAX_UNAVAILABLE, merchant_shipping_gross
from .models import FeedExclusion

NO_SHIPPING_METHOD = "no_shipping_method"
NO_SHIPPING_FOR_WEIGHT = "no_shipping_for_weight"  # the vendor ships there, no band prices it
NO_WEIGHT = "no_weight"  # no weight, no checkout quote
NO_PRICE = "no_price"  # the tax cannot decide the goods' price, or the shipping's that follows it
NO_TEXT = "no_published_text"
CURRENCY_MISMATCH = "currency_mismatch"
FEED_EXCLUSION = "feed_exclusion"
NOT_LISTED = "not_listed"  # not for sale online, no title or no image: the SEO.3 predicate
IMAGE_FLOOR_NOTICE = "image_floor_notice"  # listed today, will leave the feed at the floor date


class Pair(Protocol):
    """A feed pair: `FeedPair` or `PairSpec`."""

    @property
    def country(self) -> str: ...

    @property
    def language(self) -> str: ...


@dataclass(frozen=True)
class PairItems:
    """The items of a pair, what was left out by reason code, the exclusion rule behind each
    `feed_exclusion` (`detail`) and the items that stay listed with a warning (`notices`)."""

    country: str
    language: str
    items: list[engine.FeedItem]
    left_out: dict[str, int]
    detail: dict[str, int]
    notices: dict[str, int]


def item_currency(product: Product) -> str:
    """The currency a product's price is in; one for the whole platform today (decision 4)."""
    del product
    return CURRENCY


def _facts_loader() -> Callable[[Product], exclusion.FeedFacts]:
    """`feed_exclusions.feed_facts` for many products: the rules are read once, the category
    chain comes from the materialized path and the cover size from the loaded images."""
    rules = list(FeedExclusion.objects.select_related("category"))
    by_product = {row.product_id: _rule(row) for row in rules if row.product_id}
    by_path = {str(row.category.path): _rule(row) for row in rules if row.category}
    step = Category.steplen

    def facts(product: Product) -> exclusion.FeedFacts:
        chain: list[exclusion.Rule] = []
        if product.category is not None:
            path = str(product.category.path)
            chain = [
                by_path[p] for p in (path[:n] for n in range(len(path), 0, -step)) if p in by_path
            ]
        covers = sorted(
            (i for i in product.images.all() if i.variant_id is None and i.is_cover),
            key=lambda i: (i.language, i.position),
        )
        size = (int(covers[0].image.width), int(covers[0].image.height)) if covers else None
        return exclusion.FeedFacts(by_product.get(product.pk), tuple(chain), size)

    return facts


def _link(item: engine.FeedProduct, country: str) -> str:
    prices = {price for _, price in item.country_prices if price is not None}
    params: list[tuple[str, str]] = []
    if item.item_group_id:
        params.append(("variant", item.public_id))
    if len(prices) > 1:
        params.append(("country", country))
    return f"{item.link}?{urlencode(params)}" if params else item.link


def merchant_items(
    pair: Pair,
    *,
    today: dt.date | None = None,
    charge_currency: str = CURRENCY,
) -> PairItems:
    """The items of `pair` (anything with `country` and `language`) and the leave-out report."""
    country, language = pair.country, pair.language
    today = today or timezone.localdate(timezone=business_tz())
    countries = sorted({p.country for p in feed_pairs()} | {country})
    rows = feed.candidate_rows(language)
    vendors = {row.product.vendor_id: row.product.vendor for row in rows}
    tables = feed.tables_or_none()
    export = merchant_shipping_gross(vendors.values(), tables=tables)
    skips: dict[int, set[str]] = {}  # per vendor, why the export has no entry in this country
    for skipped in export.skipped:
        if skipped.country in ("", country):
            skips.setdefault(skipped.vendor_id, set()).add(skipped.reason)
    shipping: dict[int, list[engine.FeedShipping]] = {}
    for gross in export.entries:
        if gross.entry.country != country:
            continue
        shipping.setdefault(gross.entry.vendor_id, []).append(
            engine.FeedShipping(
                gross.entry.country,
                gross.entry.service,
                gross.price,
                gross.entry.currency,
                gross.entry.weight_kg,
                gross.postal_codes,
            )
        )
    facts = _facts_loader()
    items: list[engine.FeedItem] = []
    left_out: Counter[str] = Counter()
    detail: Counter[str] = Counter()
    notices: Counter[str] = Counter()
    for row in rows:
        product = row.product
        for snap in feed._snapshots(row, language, country, shipping, tables, countries):
            reason = _left_out(
                snap,
                product,
                country,
                today,
                facts,
                shipping.get(snap.vendor_id, []),
                skips.get(snap.vendor_id, set()),
                charge_currency,
            )
            if reason is not None:
                left_out[reason[0]] += 1
                if reason[1]:
                    detail[reason[1]] += 1
                continue
            if exclusion.image_floor_notice(facts(product), today):
                notices[IMAGE_FLOOR_NOTICE] += 1
            built = engine.build_item(snap)
            if built is None:  # `_left_out` checked `listed`: kept for the type checker
                continue
            items.append(
                replace(
                    built,
                    link=_link(snap, country),
                    external_seller_id=snap.vendor_public_id,
                    feed_label=country,
                    content_language=language,
                )
            )
    without_text = (
        Product.objects.filter(
            status=ProductStatus.PUBLISHED,
            sales_mode=SalesMode.BUY,
            vendor__status=Vendor.Status.ACTIVE,
        )
        .exclude(pk__in=[row.product_id for row in rows])
        .annotate(variant_count=Count("variants"))
        .values_list("kind", "variant_count")
    )
    # Counted in items like every other reason: a variable product is one item per variant.
    missing = sum(n if kind == Product.Kind.VARIABLE else 1 for kind, n in without_text)
    if missing:
        left_out[NO_TEXT] += missing
    return PairItems(country, language, items, dict(left_out), dict(detail), dict(notices))


def _left_out(
    snap: engine.FeedProduct,
    product: Product,
    country: str,
    today: dt.date,
    facts: Callable[[Product], exclusion.FeedFacts],
    shipping: list[engine.FeedShipping],
    skips: set[str],
    charge_currency: str,
) -> tuple[str, str] | None:
    """(reason code, rule detail) when the snapshot must not be an item of this pair.

    An item is counted once, under the first reason that applies, in this order: shipping
    (`_shipping_reason`), feed exclusion, currency, price, then the SEO.3 `listed` predicate
    (`not_listed`: no title, link or image). So an excluded product without an image counts as
    `feed_exclusion`, not `not_listed`.
    """
    why_not_shipped = _shipping_reason(snap, shipping, skips)
    if why_not_shipped is not None:
        return why_not_shipped, ""
    why = exclusion.feed_exclusion(facts(product), country, today)
    if why is not None:
        return FEED_EXCLUSION, why
    if item_currency(product) != charge_currency:
        return CURRENCY_MISMATCH, ""
    if snap.sales_mode == engine.BUY and (
        snap.price_gross is None or snap.price_gross <= Decimal(0)
    ):
        return NO_PRICE, ""
    if not engine.listed(snap):
        return NOT_LISTED, ""
    return None


def _shipping_reason(
    snap: engine.FeedProduct, shipping: list[engine.FeedShipping], skips: set[str]
) -> str | None:
    """Why checkout has no shipping for this item in the pair's country, from the vendor's gross
    entries for that country and the export's skip reasons; None when it has one. With entries:
    no weight, then no band for the weight. Without: the tax cannot decide (`no_price`), no
    weight, no band for the weight, else no method to the country. A vendor whose products all
    lack a weight has no entry anywhere, so its items count as `no_weight` even in a country it
    does not ship to."""
    weightless = snap.weight_kg is None or snap.weight_kg <= 0
    if shipping:
        if weightless:
            return NO_WEIGHT
        if not engine.applicable_shipping(shipping, snap.weight_kg):
            return NO_SHIPPING_FOR_WEIGHT
        return None
    if SKIP_TAX_UNAVAILABLE in skips:
        return NO_PRICE
    if weightless:
        return NO_WEIGHT  # a vendor with no weight at all gets no entry in any country
    if SKIP_WEIGHT_NOT_PRICED in skips:
        return NO_SHIPPING_FOR_WEIGHT
    return NO_SHIPPING_METHOD


__all__ = ["PairItems", "merchant_items"]
