"""VEN.43: one warning per vendor naming the products that cannot get a consumer price.

A published product for sale (`buy`) is unpriced when the tax engine cannot decide its consumer
price (`apps.tax.prices.pricing_gaps`: the platform operator, the vendor's tax profile or a VAT
rate is missing). The check is read only and nothing is sent: the warning goes away on its own
once prices compute. The queries do not grow with the number of products: one grouped read of the
products, the tax tables once, and at most `SKU_LIMIT` product codes for the vendor's own page.
"""

from dataclasses import dataclass
from typing import Final

from django.db.models import Count, QuerySet

from apps.catalog.models import Product
from apps.tax.prices import PricingGap, pricing_gaps
from apps.vendors.models import Vendor

SKU_LIMIT: Final = 10
VENDOR_LIMIT: Final = 20  # vendors listed on the platform dashboard


@dataclass(frozen=True)
class UnpricedWarning:
    vendor: Vendor
    reasons: tuple[PricingGap, ...]  # in the order of `PricingGap`
    count: int  # products that cannot be priced
    skus: tuple[str, ...]  # the first `SKU_LIMIT` of them, by code (the vendor's own page)


def _for_sale(products: QuerySet[Product]) -> QuerySet[Product]:
    return products.filter(status=Product.Status.PUBLISHED, sales_mode=Product.SalesMode.BUY)


def unpriced_warnings(
    products: QuerySet[Product], *, with_skus: bool, limit: int | None = None
) -> list[UnpricedWarning]:
    """The warnings for the vendors of `products` (already scoped to what the actor may see),
    by vendor name; `limit` keeps the first vendors only."""
    groups = list(
        _for_sale(products)
        .order_by()
        .values("vendor_id", "fiscal_category")
        .annotate(total=Count("pk"))
    )
    if not groups:
        return []
    categories: dict[int, set[str]] = {}
    for row in groups:
        categories.setdefault(row["vendor_id"], set()).add(row["fiscal_category"])
    vendors = list(Vendor.objects.filter(pk__in=categories).order_by("display_name", "pk"))
    gaps = pricing_gaps(vendors, categories)
    found: list[UnpricedWarning] = []
    for vendor in vendors:
        reasons = gaps.get(vendor.pk)
        if not reasons:
            continue
        blocked = set().union(*reasons.values())
        count = sum(
            row["total"]
            for row in groups
            if row["vendor_id"] == vendor.pk and row["fiscal_category"] in blocked
        )
        skus: tuple[str, ...] = ()
        if with_skus:
            skus = tuple(
                _for_sale(products)
                .filter(vendor=vendor, fiscal_category__in=blocked)
                .order_by("sku")
                .values_list("sku", flat=True)[:SKU_LIMIT]
            )
        found.append(
            UnpricedWarning(vendor, tuple(g for g in PricingGap if g in reasons), count, skus)
        )
        if limit is not None and len(found) >= limit:
            break
    return found
