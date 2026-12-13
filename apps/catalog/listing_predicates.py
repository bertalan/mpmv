"""Queryset predicates other apps add to listings and search (CAT.8, CAT.9, FIT.8 1/n).

Some listing rules belong to apps above the catalog in the dependency graph (spec 01 §1.3): the
active garage is `apps.fitment` (spec 17 §17.5.1). The catalog cannot import them, so those apps
register a predicate here from their `AppConfig.ready()`, and the listing services call
`apply_listing_predicates(products, request, keep=...)` when they are given the request.

A predicate takes the products, the request and the primary keys that must stay (an exact SKU,
GTIN or MPN match of a search, spec 17 §17.5.2), and returns the products narrowed. It only
filters: it never orders, and the callers sort after it, so a predicate cannot reorder a listing.
"""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.db.models import QuerySet
from django.http import HttpRequest

if TYPE_CHECKING:
    from .models import Product

ListingPredicate = Callable[
    ["QuerySet[Product]", HttpRequest, Collection[int]], "QuerySet[Product]"
]

_PREDICATES: dict[str, ListingPredicate] = {}


@dataclass(frozen=True)
class ListingCounts:
    """The "N of M" figures of a narrowed listing (spec 17 §17.5.1): `shown` of `total` products
    are listed, and `unknown` of the others carry no data the narrowing could use."""

    shown: int
    total: int
    unknown: int

    @property
    def hidden(self) -> int:
        return self.total - self.shown


# A counter takes the products *before* the predicates, the request and the kept pks, and answers
# in one query; None when it has nothing to say for this visitor. A badge function takes product
# pks and the request and returns the pks that carry the badge (one query for a page).
ListingCounter = Callable[["QuerySet[Product]", HttpRequest, Collection[int]], ListingCounts | None]
CardBadge = Callable[[Collection[int], HttpRequest], set[int]]
_COUNTERS: dict[str, ListingCounter] = {}
_BADGES: dict[str, CardBadge] = {}


def register_listing_counter(name: str, counter: ListingCounter) -> None:
    _COUNTERS[name] = counter


def register_card_badge(name: str, badge: CardBadge) -> None:
    _BADGES[name] = badge


def listing_counts(
    products: "QuerySet[Product]", request: HttpRequest | None, keep: Collection[int] = ()
) -> ListingCounts | None:
    """The counts of the first registered counter that answers; `products` are not yet narrowed."""
    if request is None:
        return None
    for counter in _COUNTERS.values():
        counts = counter(products.order_by(), request, keep)
        if counts is not None:
            return counts
    return None


def card_badge_pks(pks: Collection[int], request: HttpRequest | None) -> set[int]:
    """The pks among `pks` that carry the check badge."""
    if request is None or not pks:
        return set()
    return {pk for badge in _BADGES.values() for pk in badge(pks, request)}


def register_listing_predicate(name: str, predicate: ListingPredicate) -> None:
    """Add `predicate` under `name`; registering the same name again replaces it (reloads)."""
    _PREDICATES[name] = predicate


def unregister_listing_predicate(name: str) -> None:
    _PREDICATES.pop(name, None)


def registered_listing_predicates() -> tuple[str, ...]:
    return tuple(_PREDICATES)


def apply_listing_predicates(
    products: "QuerySet[Product]", request: HttpRequest | None, *, keep: Collection[int] = ()
) -> "QuerySet[Product]":
    """`products` narrowed by every registered predicate, in registration order. Without a
    request there is no visitor context, so nothing is applied."""
    if request is None:
        return products
    for predicate in _PREDICATES.values():
        products = predicate(products, request, keep)
    return products
