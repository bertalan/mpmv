"""SHP.11: the Google Merchant `shipping` entries with the price a consumer pays (VAT included).

The shipping tables give NET entries (`apps.shipping.services.merchant_shipping_export`). The
feed must show what checkout charges, like the product price (TAX.12), so this adapter adds the
VAT through the tax app's public price API (`apps.tax.prices.consumer_price`: the vendor's tax
position, the destination country and territories, the goods' category; the same decision as
`resolve_goods_tax` at checkout). `shipping` cannot import `tax` (same layer, spec 01 graph), so
the gross step lives here, in `seo`, which may import both.

Shipping follows the goods (D-03, TAX.17): checkout splits it over the goods' VAT rates pro rata.
A Merchant entry is one price per vendor, destination country and weight band, without a cart,
so each entry carries the highest gross price over the categories of the vendor's published
buyable products for that destination. A single-rate package (the usual one) is then exact; a
mixed package pays less at checkout, never more. A vendor that charges no VAT adds none (an
exempt regime gives rate 0, the same as at checkout). When no decision can be made (a missing
rate, no tax profile) the entry is reported in `skipped`, never published net and never at 0%.
`free_above` is the net threshold converted at the entry's rate: a gross threshold at or above
what checkout compares, so the feed never promises free shipping before checkout does.
"""

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from apps.catalog.models import Product, ProductStatus, SalesMode
from apps.shipping.engine import MerchantShipping, SkippedMethod
from apps.shipping.services import merchant_shipping_export
from apps.tax.engine import gross_amount
from apps.tax.prices import ConsumerPrice, PriceUnavailable, consumer_price
from apps.vendors.models import Vendor

SKIP_NO_GOODS = "no_goods_to_follow"  # shipping follows the goods: a vendor without any has no VAT
SKIP_TAX_UNAVAILABLE = "tax_unavailable"


@dataclass(frozen=True)
class GrossMerchantShipping:
    """A Merchant `shipping` entry: `price` and `free_above` include the VAT consumers pay."""

    entry: MerchantShipping  # the net entry (`price_net`, `free_above_net`)
    price: Decimal  # what the consumer pays for the shipment, VAT included
    free_above: Decimal | None  # the net threshold at the same rate (gross)
    vat_rate: Decimal  # the percentage applied (0 for a vendor that charges none)


@dataclass(frozen=True)
class GrossMerchantExport:
    entries: tuple[GrossMerchantShipping, ...]
    skipped: tuple[SkippedMethod, ...] = ()


def _categories(vendor: Vendor) -> list[str]:
    return sorted(
        Product.objects.filter(
            vendor=vendor, status=ProductStatus.PUBLISHED, sales_mode=SalesMode.BUY
        )
        .values_list("fiscal_category", flat=True)
        .distinct()
    )


def merchant_shipping_gross(
    vendors: Iterable[Vendor], *, at: dt.datetime | None = None
) -> GrossMerchantExport:
    """The Merchant shipping entries of `vendors` at the consumer's price (see the module doc)."""
    vendor_list = list(vendors)
    by_id = {vendor.pk: vendor for vendor in vendor_list}
    categories = {vendor.pk: _categories(vendor) for vendor in vendor_list}
    net = merchant_shipping_export(vendor_list)
    entries: list[GrossMerchantShipping] = []
    skipped = list(net.skipped)
    seen: set[tuple[int, str, str]] = set()

    def skip(entry: MerchantShipping, reason: str) -> None:
        key = (entry.vendor_id, entry.method_key, reason)
        if key not in seen:
            seen.add(key)
            skipped.append(SkippedMethod(entry.vendor_id, entry.method_key, reason))

    for entry in net.entries:
        if not categories[entry.vendor_id]:
            skip(entry, SKIP_NO_GOODS)
            continue
        try:
            prices: list[ConsumerPrice] = [
                consumer_price(
                    entry.price_net,
                    category,
                    vendor=by_id[entry.vendor_id],
                    country=entry.country,
                    at=at,
                )
                for category in categories[entry.vendor_id]
            ]
        except PriceUnavailable:
            skip(entry, SKIP_TAX_UNAVAILABLE)
            continue
        worst = max(prices, key=lambda p: (p.gross, p.rate))  # never below checkout
        threshold = entry.free_above_net
        entries.append(
            GrossMerchantShipping(
                entry=entry,
                price=worst.gross,
                free_above=None if threshold is None else gross_amount(threshold, worst.rate),
                vat_rate=worst.rate,
            )
        )
    return GrossMerchantExport(tuple(entries), tuple(skipped))
