"""ING.3 3/n: supplier URL failures stay inside the Store API error type, with a safe message;
the observation a Store API product becomes in the source state. No database, no network."""

import secrets
from typing import Any

import pytest

from apps.core import safe_http
from apps.ingest import engine, fetch
from apps.ingest.adapters.store_api import (
    StoreApiAdapter,
    StoreApiError,
    StoreApiResponseError,
    StoreApiSource,
    StoreApiSourceError,
    StorePage,
    TransportLimits,
)
from apps.ingest.adapters.store_api_transport import SafeStoreApiTransport
from apps.ingest.models import SupplierSource

SECRET = secrets.token_urlsafe()  # random per run; compared only against itself
ORIGIN = "https://shop.example.test"


def _assert_safe(exc: BaseException) -> None:
    assert SECRET not in str(exc)
    assert SECRET not in repr(exc.args)
    assert exc.__cause__ is None
    assert exc.__suppress_context__


@pytest.mark.parametrize(
    "base_url",
    [
        f"{ORIGIN}/api?key={SECRET}",
        f"{ORIGIN}/api?",
        f"{ORIGIN}/api#{SECRET}",
        f"{ORIGIN}/api#",
    ],
)
def test_a_base_url_with_a_query_or_fragment_is_refused(base_url: str) -> None:
    with pytest.raises(StoreApiSourceError) as caught:
        StoreApiSource(base_url)
    assert SECRET not in str(caught.value)


@pytest.mark.parametrize("base_url", [f"https://[::1/{SECRET}", f"https://[{SECRET}]/api", 42])
def test_an_unparsable_base_url_is_a_source_error_with_a_safe_message(base_url: Any) -> None:
    with pytest.raises(StoreApiSourceError) as caught:
        StoreApiSource(base_url)
    _assert_safe(caught.value)


def test_the_transport_wraps_an_unparsable_url_and_never_calls_out() -> None:
    def never(*_a: Any, **_k: Any) -> safe_http.SafeResponse:
        raise AssertionError("no request for a bad URL")

    transport = SafeStoreApiTransport(get=never)
    with pytest.raises(StoreApiError) as caught:
        transport.get_page(
            f"https://[::1/products?token={SECRET}", {}, TransportLimits(10, (ORIGIN,))
        )
    _assert_safe(caught.value)


class _OnePage:
    def __init__(self, items: list[dict[str, Any]]) -> None:
        self.items = items

    def get_page(self, url: str, params: Any, limits: TransportLimits) -> StorePage:
        return StorePage(self.items, 1)


def test_an_unparsable_image_url_in_the_answer_is_a_response_error() -> None:
    item = {"id": 1, "name": "A", "images": [{"src": f"https://[::1/{SECRET}"}]}
    adapter = StoreApiAdapter(_OnePage([item]))
    with pytest.raises(StoreApiResponseError) as caught:
        list(adapter.discover(StoreApiSource(f"{ORIGIN}/api")))
    _assert_safe(caught.value)


def _source(config: Any) -> SupplierSource:
    return SupplierSource(code="s", adapter_code="store_api", config=config)


def test_source_config_reads_the_store_api_settings() -> None:
    cfg = fetch.source_config(_source({"store_api": {"base_url": f"{ORIGIN}/api", "page_size": 5}}))
    assert (cfg.base_url, cfg.page_size) == (f"{ORIGIN}/api", 5)


@pytest.mark.parametrize(
    "config",
    [
        {},
        {"store_api": "x"},
        {"store_api": {"base_url": f"{ORIGIN}/api", "headers": SECRET}},
        {"store_api": {"base_url": f"{ORIGIN}/api?key={SECRET}"}},
        {"store_api": {"base_url": f"{ORIGIN}/api", "page_size": "many"}},
    ],
)
def test_bad_store_api_settings_are_a_source_error(config: Any) -> None:
    with pytest.raises(StoreApiSourceError) as caught:
        fetch.source_config(_source(config))
    assert SECRET not in str(caught.value)


def _payload(**kw: Any) -> dict[str, Any]:
    base = {
        "id": 7,
        "sku": "SUP-1",
        "title": "A product",
        "price": "12.30",
        "url": f"{ORIGIN}/p/7",
        "in_stock": None,
        "variants": [],
    }
    return {**base, **kw}


def test_a_simple_product_out_of_stock_is_exactly_zero() -> None:
    state = engine.validate_state(fetch.observation(_payload(in_stock=False)))
    assert state["kind"] == engine.SIMPLE
    assert (state["stock_status"], state["stock_quantity"]) == (engine.STOCK_OUT, 0)
    assert state["price"] == "12.30"
    assert state["native_id"] == 7
    assert state["source_urls"] == [f"{ORIGIN}/p/7"]


@pytest.mark.parametrize("in_stock", [True, None])
def test_in_stock_without_a_quantity_states_no_stock(in_stock: bool | None) -> None:
    state = engine.validate_state(fetch.observation(_payload(in_stock=in_stock)))
    assert "stock_status" not in state
    assert "stock_quantity" not in state


def test_a_product_with_variants_is_a_variable_item() -> None:
    variants = [{"id": 8, "sku": "SUP-1-S", "price": "10.00"}, {"id": 9, "sku": "", "price": None}]
    state = engine.validate_state(fetch.observation(_payload(variants=variants, in_stock=False)))
    assert state["kind"] == engine.VARIABLE
    assert set(state["variations"]) == {"8", "9"}
    assert state["variations"]["8"]["price"] == "10.00"
    assert "stock_status" not in state
