"""Analytics events and their consent gate (SEO.5). Pure functions: no Django, no ORM.

Our commerce events (view item, add to cart, begin checkout, purchase) become one
provider-neutral payload. A provider (an `AnalyticsProvider`, external, SEO.5) turns that
payload into its own calls. Nothing here sends anything.

Rules, each tested:

- Money is a `Decimal` rendered as a fixed two-decimal string, never a float. The currency is an
  input (the operator's or the order snapshot's), never a literal.
- A payload is built from a fixed set of keys, so nothing else can leak into it: no email, name,
  address, IP or user id. Free text is not accepted; item ids and the transaction code are
  checked against a strict character set (an email address does not pass).
- No make, model or year (spec 17): items carry an id, a quantity and a price only.
- The purchase's transaction code is an anonymous code the caller made for this order. It must
  never equal or contain the order number.
- `may_fire` is the consent gate: a gated analytics category needs a granted choice, an opt-out
  always wins, and only a consent-free-capable provider running consent-free skips the choice.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from apps.seo import engine
from apps.seo.engine import ConsentState

VIEW_ITEM = "view_item"
ADD_TO_CART = "add_to_cart"
BEGIN_CHECKOUT = "begin_checkout"
PURCHASE = "purchase"
EVENTS = (VIEW_ITEM, ADD_TO_CART, BEGIN_CHECKOUT, PURCHASE)

# The consent category analytics belongs to (Consent Mode v2: `analytics_storage`).
ANALYTICS_CATEGORY = engine.STATISTICS

_CENT = Decimal("0.01")
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
MAX_ITEMS = 100


class AnalyticsError(ValueError):
    """The input cannot become a safe event. Nothing is sent."""


@dataclass(frozen=True)
class AnalyticsItem:
    item_id: str
    quantity: int
    unit_price: Decimal


def money(amount: Decimal) -> str:
    """A `Decimal` as a two-decimal string, half up. Floats are refused."""
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount < 0:
        raise AnalyticsError("an amount must be a finite, non-negative Decimal")
    return str(amount.quantize(_CENT, rounding=ROUND_HALF_UP))


def _item(item: AnalyticsItem) -> dict[str, Any]:
    if not _SAFE_ID.match(item.item_id):
        raise AnalyticsError("an item id must be a short code, not free text")
    if isinstance(item.quantity, bool) or not isinstance(item.quantity, int) or item.quantity < 1:
        raise AnalyticsError("an item quantity must be a positive integer")
    return {
        "item_id": item.item_id,
        "quantity": item.quantity,
        "price": money(item.unit_price),
    }


def _line_total(item: AnalyticsItem) -> Decimal:
    return (item.unit_price * item.quantity).quantize(_CENT, rounding=ROUND_HALF_UP)


def _items(items: Sequence[AnalyticsItem]) -> tuple[list[dict[str, Any]], Decimal]:
    if not items or len(items) > MAX_ITEMS:
        raise AnalyticsError(f"an event needs 1 to {MAX_ITEMS} items")
    total = sum(
        (_line_total(i) for i in items),
        Decimal("0"),
    )
    return [_item(i) for i in items], total


def _currency(currency: str) -> str:
    if not _CURRENCY.match(currency):
        raise AnalyticsError("the currency must be an ISO 4217 code, taken from the operator")
    return currency


def build_event(
    name: str,
    items: Sequence[AnalyticsItem],
    *,
    currency: str,
    transaction_code: str | None = None,
    order_number: str | None = None,
    shipping: Decimal = Decimal("0"),
    tax: Decimal = Decimal("0"),
) -> dict[str, Any]:
    """The provider-neutral payload of one event.

    `value` is the sum of the lines, each rounded half up. A purchase also needs the anonymous
    `transaction_code`; `order_number` is only used to refuse a code that reveals it.
    """
    if name not in EVENTS:
        raise AnalyticsError("unknown event")
    lines, total = _items(items)
    payload: dict[str, Any] = {
        "event": name,
        "currency": _currency(currency),
        "value": money(total),
        "items": lines,
    }
    if name != PURCHASE:
        return payload
    code = transaction_code or ""
    if not _SAFE_ID.match(code):
        raise AnalyticsError("a purchase needs an anonymous transaction code")
    if order_number and (order_number in code or code in order_number):
        raise AnalyticsError("the transaction code must not reveal the order number")
    payload["transaction_code"] = code
    payload["shipping"] = money(shipping)
    payload["tax"] = money(tax)
    return payload


def may_fire(
    state: ConsentState,
    category: str = ANALYTICS_CATEGORY,
    *,
    consent_free: bool = False,
    opted_out: bool = False,
) -> bool:
    """Whether an analytics event may be sent for this visitor.

    An opt-out always wins. `consent_free` is true only for a consent-free-capable provider
    on a language where the operator enabled that mode; anything else needs a granted choice
    in `category`. `necessary` is never a valid analytics category.
    """
    if opted_out:
        return False
    if consent_free:
        return True
    return category in engine.GATED_CATEGORIES and state.allows(category)


def gated_event(
    state: ConsentState,
    payload: dict[str, Any],
    *,
    category: str = ANALYTICS_CATEGORY,
    consent_free: bool = False,
    opted_out: bool = False,
) -> dict[str, Any] | None:
    """The payload when the consent gate lets it through, else `None`."""
    if may_fire(state, category, consent_free=consent_free, opted_out=opted_out):
        return payload
    return None
