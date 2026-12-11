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
from typing import TYPE_CHECKING

from django.db.models import QuerySet
from django.http import HttpRequest

if TYPE_CHECKING:
    from .models import Product

ListingPredicate = Callable[
    ["QuerySet[Product]", HttpRequest, Collection[int]], "QuerySet[Product]"
]

_PREDICATES: dict[str, ListingPredicate] = {}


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
