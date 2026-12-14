"""FIT.8 1/n: the registry of listing predicates (CAT.8, CAT.9)."""

from collections.abc import Collection, Iterator
from typing import Any, cast

import pytest
from django.test import RequestFactory

from apps.catalog import listing_predicates as registry


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    before = dict(registry._PREDICATES)
    registry._PREDICATES.clear()  # apps register theirs at startup: test the registry alone
    yield
    registry._PREDICATES.clear()
    registry._PREDICATES.update(before)


def _tag(name: str) -> Any:
    def predicate(products: Any, request: Any, keep: Collection[int]) -> Any:
        return [*products, f"{name}:{sorted(keep)}"]

    return predicate


def test_predicates_apply_in_registration_order_and_get_the_keep_set() -> None:
    registry.register_listing_predicate("a", _tag("a"))
    registry.register_listing_predicate("b", _tag("b"))
    request = RequestFactory().get("/")
    result: Any = registry.apply_listing_predicates(cast(Any, ["p"]), request, keep=[3, 1])
    assert result == ["p", "a:[1, 3]", "b:[1, 3]"]


def test_without_a_request_nothing_is_applied() -> None:
    registry.register_listing_predicate("a", _tag("a"))
    kept: Any = registry.apply_listing_predicates(cast(Any, ["p"]), None)
    assert kept == ["p"]


def test_registering_a_name_again_replaces_it_and_unregister_removes_it() -> None:
    registry.register_listing_predicate("a", _tag("old"))
    registry.register_listing_predicate("a", _tag("new"))
    assert registry.registered_listing_predicates().count("a") == 1
    request = RequestFactory().get("/")
    replaced: Any = registry.apply_listing_predicates(cast(Any, []), request)
    assert replaced == ["new:[]"]
    registry.unregister_listing_predicate("a")
    registry.unregister_listing_predicate("a")  # unknown name: nothing happens
    assert "a" not in registry.registered_listing_predicates()
