"""SHP.7: the cart simulator. A virtual cart goes through `build_checkout`, the checkout's own path.

There is no second pricing path: the simulator builds the same preview a buyer sees (goods VAT
from the tax engine, shipping from `quote_shipping`, closures, blocks). `build_checkout` reads a
saved `Cart`, so the virtual cart is saved inside a transaction that is always rolled back: no
cart, line, hold or order survives, and the preview is returned detached from the rolled-back rows.
"""

import dataclasses
import datetime as dt
import secrets
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from django.db import transaction

from apps.cart.engine import MAX_LINE_QUANTITY
from apps.cart.models import Cart, CartLine
from apps.catalog.models import Product, Variant

from .checkout import build_checkout
from .services import CheckoutPreview


class UnknownItem(ValueError):
    """A simulated line names a product or variant that does not exist."""


class InvalidQuantity(ValueError):
    """A simulated quantity is outside 1..MAX_LINE_QUANTITY (the cart's own line maximum)."""


@dataclass(frozen=True)
class SimulatedLine:
    """One virtual cart line: a product (and variant) by `public_id`, and a quantity."""

    product: uuid.UUID
    quantity: int = 1
    variant: uuid.UUID | None = None


def simulate_cart(
    lines: Sequence[SimulatedLine],
    address: Mapping[str, Any],
    *,
    language: str = "en",
    quotes_enabled: bool = True,
    now: dt.datetime | None = None,
) -> CheckoutPreview:
    """Preview the checkout of a virtual cart for `address`. Writes nothing.

    Raises `UnknownItem` for a product or variant that is not found or a variant of another
    product, and `InvalidQuantity` for a quantity outside 1..MAX_LINE_QUANTITY, also as the sum
    of repeated lines of one item. An empty `lines` gives the checkout's own empty-cart block.
    Products are found whatever their status: staff may simulate a draft or archived product
    (the checkout then answers with its own not-for-sale block).
    """
    totals: dict[tuple[int, int | None], int] = {}
    items: dict[tuple[int, int | None], tuple[Product, Variant | None]] = {}
    for line in lines:
        if not 1 <= line.quantity <= MAX_LINE_QUANTITY:
            raise InvalidQuantity(f"quantity must be 1 to {MAX_LINE_QUANTITY}")
        product = Product.objects.filter(public_id=line.product).first()
        if product is None:
            raise UnknownItem(f"product {line.product} not found")
        variant = None
        if line.variant is not None:
            variant = Variant.objects.filter(public_id=line.variant, product=product).first()
            if variant is None:
                raise UnknownItem(f"variant {line.variant} not found for product {line.product}")
        key = (product.pk, variant.pk if variant else None)
        totals[key] = totals.get(key, 0) + line.quantity
        if totals[key] > MAX_LINE_QUANTITY:
            raise InvalidQuantity(f"quantity of one item must be at most {MAX_LINE_QUANTITY}")
        items[key] = (product, variant)
    with transaction.atomic():
        cart = Cart.objects.create(session_key=f"simulator-{secrets.token_hex(8)}")
        for key, (product, variant) in items.items():
            CartLine.objects.create(
                cart=cart, product=product, variant=variant, quantity=totals[key]
            )
        preview = build_checkout(
            cart, address, language=language, quotes_enabled=quotes_enabled, now=now
        )
        transaction.set_rollback(True)
    return dataclasses.replace(preview, cart=None)
