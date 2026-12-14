"""SHP.11: the Google Merchant `shipping` entries with the price a consumer pays (VAT included).

The feed shows what checkout charges (owner decision 2026-12-07): the entries are priced at the
weight of each product (variant override, else product weight), not at the top of a weight band,
so for one product and destination the feed value is `quote_shipping` for that product alone.

The shipping tables give NET entries (`apps.shipping.services.merchant_shipping_export`). The
feed must show what checkout charges, like the product price (TAX.12), so this adapter adds the
VAT through the tax app's public price API (`apps.tax.prices.consumer_price`: the vendor's tax
position, the destination country, postcode and territories, the goods' category; the same
decision as `resolve_goods_tax` at checkout). `shipping` cannot import `tax` (same layer, spec 01
graph), so the gross step lives here, in `seo`, which may import both. Tax code: human tax review.

Never below checkout (owner rule, lane-a 2026-11-30). Shipping follows the goods (D-03, TAX.17):
checkout splits it over the goods' VAT rates pro rata. A Merchant entry is one price per vendor,
destination, postal-code group and product weight, without a cart, so each entry carries the highest
gross price over the categories of the vendor's published buyable products for that destination.
A single-rate package (the usual one) is then exact; a mixed package pays less at checkout, never
more. A vendor that charges no VAT adds none (an exempt regime gives rate 0, as at checkout). When
no decision can be made (a missing rate, no tax profile) the entry is reported in `skipped` with
its country, never published net and never at 0%.

The postcode changes the tax in Great Britain: a `BT` postcode is Northern Ireland, where goods
follow the EU rules (D-02) and the rate is not the one of the rest of the country. A GB entry
without postal codes is therefore split in two: the country entry at the GB price and a `BT*`
entry at the Northern Ireland price (omitted when both are equal, when the method does not
deliver there, or when a special-area entry already prices `BT`). Postal-code groups are priced at
each code (an exact code, a prefix, the bounds of a range), at the bare country and at the
postcodes of the tax territories their patterns reach, whichever is highest; a group that may
include `BT` postcodes is priced for Northern Ireland too. Merchant reads the more specific
postal-code group first. The special areas of SHP.14 come as entries of their own from `shipping`
and go through the same step (see the notes in `shipping.engine`).
`free_above` is the vendor's threshold as stored: since SHP.17 checkout compares it with the
package's consumer gross goods (VAT included, before coupons; `free_shipping_applies` in
`shipping.engine`), so the feed publishes the same figure with no VAT step: converting it again
would move the threshold above the one checkout applies.
`price_free` is what the consumer pays once the goods reach the method's threshold (0.00, or an
area's surcharge alone) at the same rate; the SEO.3 feed shows it on an item whose own gross price
reaches the threshold, as checkout charges that item alone.
"""

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from apps.catalog.models import Product, ProductStatus, SalesMode
from apps.core.postcodes import PostcodePattern, match_postcode
from apps.shipping.engine import MerchantShipping, SkippedMethod, unit_weight_kg
from apps.shipping.services import merchant_shipping_export
from apps.tax.engine import POSTCODE_LENGTH, gross_amount
from apps.tax.prices import (
    ConsumerPrice,
    PriceTables,
    PriceUnavailable,
    consumer_price,
    load_tables,
)
from apps.tax.services import territory_rules
from apps.vendors.models import Vendor

SKIP_NO_GOODS = "no_goods_to_follow"  # shipping follows the goods: a vendor without any has no VAT
SKIP_TAX_UNAVAILABLE = "tax_unavailable"
SKIP_NO_WEIGHT = "product_without_weight"  # no weight, no checkout quote: no shipping to publish
NORTHERN_IRELAND_PROBE = "BT1 1AA"  # a postcode the D-02 rule treats as Northern Ireland
NORTHERN_IRELAND_CODES = ("BT*",)
_NI_PREFIX = "BT"


@dataclass(frozen=True)
class GrossMerchantShipping:
    """A Merchant `shipping` entry: `price` and `free_above` include the VAT consumers pay.
    `postal_codes` are the codes of this published entry (the net entry's, or `BT*` for the
    Northern Ireland split)."""

    entry: MerchantShipping  # the net entry (`price_net`, `free_above`)
    price: Decimal  # what the consumer pays for the shipment, VAT included
    free_above: Decimal | None  # the vendor's gross threshold, as checkout compares it (SHP.17)
    vat_rate: Decimal  # the percentage applied (0 for a vendor that charges none)
    postal_codes: tuple[str, ...] = ()
    price_free: Decimal | None = None  # `entry.price_net_free` at the same rate (gross)


@dataclass(frozen=True)
class GrossMerchantExport:
    entries: tuple[GrossMerchantShipping, ...]
    skipped: tuple[SkippedMethod, ...] = ()


@dataclass(frozen=True)
class _Group:
    codes: tuple[str, ...]  # the postal codes published for this group
    probes: tuple[str, ...]  # the postcodes priced; "" is the bare country


def _categories(vendors: Iterable[Vendor]) -> dict[int, list[str]]:
    """Per vendor, the fiscal categories of its published buyable products (one query)."""
    found: dict[int, set[str]] = {vendor.pk: set() for vendor in vendors}
    rows = (
        Product.objects.filter(
            vendor__in=list(found), status=ProductStatus.PUBLISHED, sales_mode=SalesMode.BUY
        )
        .order_by()
        .values_list("vendor_id", "fiscal_category")
        .distinct()
    )
    for vendor_id, category in rows:
        found[vendor_id].add(category)
    return {vendor_id: sorted(values) for vendor_id, values in found.items()}


def _weights(
    vendors: Iterable[Vendor],
) -> tuple[dict[int, set[Decimal]], list[SkippedMethod]]:
    """The weights checkout would ship, per vendor: each published buyable product's own weight,
    and each of its variants' (the variant's override, else the product's, as `_unit_weight` in
    checkout). A product or variant without a weight, or of 0, has no checkout quote (NO_WEIGHT),
    so it is reported and gets no shipping."""
    found: dict[int, set[Decimal]] = {}
    skipped: list[SkippedMethod] = []
    products = Product.objects.filter(
        vendor__in=list(vendors), status=ProductStatus.PUBLISHED, sales_mode=SalesMode.BUY
    ).prefetch_related("variants")
    for product in products.order_by("pk"):
        own = [product.weight_kg]
        own += [
            product.weight_kg if v.weight_kg_override is None else v.weight_kg_override
            for v in product.variants.all()
        ]
        if any(w is None or w <= 0 for w in own):
            skipped.append(
                SkippedMethod(product.vendor_id, "", SKIP_NO_WEIGHT, detail=f"product {product.pk}")
            )
        found[product.vendor_id] = found.get(product.vendor_id, set()) | {
            unit_weight_kg(w) for w in own if w is not None and w > 0
        }
    return found, skipped


def _probes(pattern: PostcodePattern) -> tuple[str, ...]:
    if pattern.kind == "exact":
        return (pattern.low,)
    if pattern.kind == "prefix":
        return (pattern.low, "")
    return (pattern.low, pattern.high, "")


def _northern_ireland_share(pattern: PostcodePattern) -> str:
    """ "only" for a pattern wholly in `BT`, "maybe" when it can include `BT` postcodes, else ""."""
    high = pattern.high or pattern.low
    if pattern.low.startswith(_NI_PREFIX) and high.startswith(_NI_PREFIX):
        return "only"
    if pattern.kind == "exact":
        return ""
    top = _NI_PREFIX + "\U0010ffff"
    return "maybe" if pattern.low <= top and high + "\U0010ffff" >= _NI_PREFIX else ""


def _territory_reach(pattern: PostcodePattern, territory: Sequence[str]) -> list[str]:
    """The tax-territory postcodes a group's pattern can reach: the territory probes it matches,
    and its own prefix or range low padded to the territory pattern's width (`91` is `9100`)."""
    found = [probe for probe in territory if pattern.matches(probe)]
    if pattern.kind != "exact":
        found.extend(pattern.low.ljust(len(probe), "0") for probe in territory)
    return found


def _group(
    pairs: list[tuple[str, PostcodePattern]], *, ni: bool = False, territory: Sequence[str] = ()
) -> _Group:
    probes = [p for _, pattern in pairs for p in _probes(pattern)]
    probes.extend(p for _, pattern in pairs for p in _territory_reach(pattern, territory))
    if ni or any(_northern_ireland_share(pattern) == "maybe" for _, pattern in pairs):
        probes.append(NORTHERN_IRELAND_PROBE)
    return _Group(tuple(c for c, _ in pairs), tuple(dict.fromkeys(probes)))


def _covers_northern_ireland(codes: tuple[str, ...]) -> bool:
    """True when a Merchant code (`12345-12399` is a range there) matches the `BT` probe."""
    return any(
        match_postcode(
            code.replace("-", "..") if code[:1].isalnum() and "-" in code else code,
            NORTHERN_IRELAND_PROBE,
        )
        for code in codes
    )


def _ni_split(entry: MerchantShipping, net: Iterable[MerchantShipping]) -> bool:
    """True when a GB country entry gets a `BT*` entry of its own: not when the method does not
    deliver to Northern Ireland (checkout asks for a quote there), nor when the export already
    has an area entry of the same vendor, method, country and weight that reaches `BT` (it is priced
    for Northern Ireland by itself, and a second `BT*` price would sit next to it)."""
    if _covers_northern_ireland(entry.not_deliverable_postal_codes):
        return False
    return not any(
        other.area_code
        and (other.vendor_id, other.method_key, other.country, other.weight_kg)
        == (entry.vendor_id, entry.method_key, entry.country, entry.weight_kg)
        and any(
            _northern_ireland_share(pattern) or _covers_northern_ireland((code,))
            for code, pattern in zip(other.postal_codes, other.patterns, strict=True)
        )
        for other in net
    )


def _territory_probes() -> dict[str, tuple[str, ...]]:
    """A postcode in every tax territory with postcodes, by country (the tax app's rules): the
    bare country price is not the highest when a territory has its own, higher, rate."""
    probes: dict[str, list[str]] = {}
    for rule in territory_rules():
        for pattern in rule.patterns:
            found: tuple[str, ...]
            if pattern.kind == "prefix":
                length = POSTCODE_LENGTH.get(rule.country, len(pattern.low))
                found = (pattern.low.ljust(length, "0"),)
            else:
                found = (pattern.low,) if pattern.kind == "exact" else (pattern.low, pattern.high)
            probes.setdefault(rule.country, []).extend(found)
    return {country: tuple(dict.fromkeys(values)) for country, values in probes.items()}


def _groups(
    entry: MerchantShipping,
    *,
    ni_split: bool = True,
    territories: Mapping[str, tuple[str, ...]] | None = None,
) -> list[_Group]:
    """The postal-code groups to price for one net entry (Northern Ireland apart in GB). A
    country entry without postal codes is also priced in every tax territory of the country, and a
    postal group probes the territory postcodes too, so a zone mixing a territory postcode and a
    pattern is priced at the territory's tax."""
    pairs = list(zip(entry.postal_codes, entry.patterns, strict=True))
    extra = (territories or {}).get(entry.country, ())
    if entry.country != "GB":
        return [_group(pairs, territory=extra)] if pairs else [_Group((), ("", *extra))]
    if not pairs:
        country = _Group((), ("", *extra))
        return [country, _Group(NORTHERN_IRELAND_CODES, (NORTHERN_IRELAND_PROBE,))][
            : 2 if ni_split else 1
        ]
    only = [pair for pair in pairs if _northern_ireland_share(pair[1]) == "only"]
    rest = [pair for pair in pairs if pair not in only]
    return [_group(part, ni=part is only, territory=extra) for part in (rest, only) if part]


def merchant_shipping_gross(
    vendors: Iterable[Vendor],
    *,
    at: dt.datetime | None = None,
    weights: Mapping[int, Iterable[Decimal]] | None = None,
    tables: PriceTables | None = None,
) -> GrossMerchantExport:
    """The Merchant shipping entries of `vendors` at the consumer's price (see the module doc),
    one per product weight: `weights` (vendor id to kg) or, by default, the weights of the
    vendors' published buyable products and variants. The tax tables are read once for the whole
    export (`tables`, else loaded here), so the queries do not grow with the vendors (SEO.21)."""
    vendor_list = list(vendors)
    try:
        tables = tables or load_tables(at)
    except PriceUnavailable:
        tables = None  # every entry is then reported as `tax_unavailable`
    no_weight: list[SkippedMethod] = []
    if weights is None:
        weights, no_weight = _weights(vendor_list)
    by_id = {vendor.pk: vendor for vendor in vendor_list}
    categories = _categories(vendor_list)
    net = merchant_shipping_export(vendor_list, weights)
    territories = _territory_probes()
    entries: list[GrossMerchantShipping] = []
    skipped = [*net.skipped, *no_weight]
    seen: set[tuple[int, str, str, str]] = set()

    def skip(entry: MerchantShipping, reason: str) -> None:
        key = (entry.vendor_id, entry.method_key, entry.country, reason)
        if key not in seen:
            seen.add(key)
            skipped.append(SkippedMethod(entry.vendor_id, entry.method_key, reason, entry.country))

    def worst_price(entry: MerchantShipping, probes: tuple[str, ...]) -> ConsumerPrice:
        prices = [
            consumer_price(
                entry.price_net,
                category,
                vendor=by_id[entry.vendor_id],
                country=entry.country,
                postcode=probe or None,
                at=at,
                tables=tables,
            )
            for category in categories[entry.vendor_id]
            for probe in probes
        ]
        return max(prices, key=lambda p: (p.gross, p.rate))  # never below checkout

    for entry in net.entries:
        if not categories[entry.vendor_id]:
            skip(entry, SKIP_NO_GOODS)
            continue
        try:
            groups = _groups(entry, ni_split=_ni_split(entry, net.entries), territories=territories)
            priced = [(group, worst_price(entry, group.probes)) for group in groups]
        except PriceUnavailable:
            skip(entry, SKIP_TAX_UNAVAILABLE)
            continue
        free = entry.price_net_free
        base = priced[0][1]
        for index, (group, worst) in enumerate(priced):
            if (
                index
                and not entry.postal_codes
                and (worst.gross, worst.rate) == (base.gross, base.rate)
            ):
                continue  # the Northern Ireland price equals the country's: no entry of its own
            entries.append(
                GrossMerchantShipping(
                    entry=entry,
                    price=worst.gross,
                    free_above=entry.free_above,
                    vat_rate=worst.rate,
                    postal_codes=group.codes,
                    price_free=None if free is None else gross_amount(free, worst.rate),
                )
            )
    return GrossMerchantExport(tuple(entries), tuple(skipped))
