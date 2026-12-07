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

from apps.cart.models import Cart, CartLine
from apps.catalog.models import Product, Variant

from .checkout import build_checkout
from .services import CheckoutPreview


class UnknownItem(ValueError):
    """A simulated line names a product or variant that does not exist."""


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
    product. An empty `lines` gives the checkout's own empty-cart block.
    """
    resolved: list[tuple[Product, Variant | None, int]] = []
    for line in lines:
        product = Product.objects.filter(public_id=line.product).first()
        if product is None:
            raise UnknownItem(f"product {line.product} not found")
        variant = None
        if line.variant is not None:
            variant = Variant.objects.filter(public_id=line.variant, product=product).first()
            if variant is None:
                raise UnknownItem(f"variant {line.variant} not found for product {line.product}")
        resolved.append((product, variant, line.quantity))
    with transaction.atomic():
        cart = Cart.objects.create(session_key=f"simulator-{secrets.token_hex(8)}")
        for product, variant, quantity in resolved:
            existing = CartLine.objects.filter(cart=cart, product=product, variant=variant)
            if existing.exists():  # the same item twice: add up, like the cart does
                row = existing.get()
                row.quantity += quantity
                row.save(update_fields=["quantity"])
            else:
                CartLine.objects.create(
                    cart=cart, product=product, variant=variant, quantity=quantity
                )
        preview = build_checkout(
            cart, address, language=language, quotes_enabled=quotes_enabled, now=now
        )
        transaction.set_rollback(True)
    return dataclasses.replace(preview, cart=None)
