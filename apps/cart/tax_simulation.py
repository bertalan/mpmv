"""TAX.9: cart lines for the tax simulator (`apps.tax.simulator`) from product and variant ids.

Each line gets its vendor, fiscal category and the unit net price the cart would show now
(`services._unit_price`, the price the checkout charges). The tax app never reads the catalog,
so this lookup lives here, above both. Staff simulate any product, draft or archived included,
like the shipping simulator; a product without an online price (on request) cannot be simulated.
Reads only.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from django.core.exceptions import ValidationError

from apps.catalog.models import Product, Variant
from apps.tax.simulator import SimLine

from .services import _unit_price


@dataclass(frozen=True)
class Item:
    product: uuid.UUID
    quantity: int
    variant: uuid.UUID | None = None


def simulation_lines(items: Sequence[Item]) -> list[SimLine]:
    """The simulator lines of `items`, in order; unknown ids, a variant of another product and a
    product without an online price raise `ValidationError` on `lines`, naming each item."""
    products = Product.objects.select_related("vendor").in_bulk(
        {item.product for item in items}, field_name="public_id"
    )
    variants = Variant.objects.in_bulk(
        {item.variant for item in items if item.variant is not None}, field_name="public_id"
    )
    errors: list[str] = []
    lines: list[SimLine] = []
    for number, item in enumerate(items, start=1):
        product = products.get(item.product)
        variant = None if item.variant is None else variants.get(item.variant)
        if product is None:
            errors.append(f"Line {number}: no product with this id.")
            continue
        if item.variant is not None and (variant is None or variant.product_id != product.pk):
            errors.append(f"Line {number}: no variant with this id for this product.")
            continue
        price = _unit_price(product, variant)
        if price is None:
            errors.append(f"Line {number}: the product has no online price.")
            continue
        lines.append(
            SimLine(
                vendor=product.vendor,
                fiscal_category=product.fiscal_category,
                unit_price_net=price,
                quantity=item.quantity,
                product=str(product.public_id),
                variant="" if variant is None else str(variant.public_id),
            )
        )
    if errors:
        raise ValidationError({"lines": errors})
    return lines
