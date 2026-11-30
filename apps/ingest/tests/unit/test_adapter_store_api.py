"""Generic Store API adapter (ING.3): synthetic JSON, no network."""

import json
from collections.abc import Mapping
from typing import Any

import pytest

from apps.ingest.adapters import base
from apps.ingest.adapters.store_api import (
    StoreApiAdapter,
    StoreApiHttpError,
    StoreApiLimitError,
    StoreApiResponseError,
    StoreApiSource,
    StorePage,
)

SOURCE = StoreApiSource(base_url="https://shop.example.test/api", page_size=2, max_pages=5)


def _product(pid: int, **kw: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": pid,
        "name": f"Pan {pid}",
        "sku": f"A-{pid}",
        "permalink": f"https://shop.example.test/p/{pid}",
        "description": "<p>Cast iron</p>",
        "prices": {"price": "1250", "currency_code": "EUR", "currency_minor_unit": 2},
        "images": [{"src": f"https://img.example.test/{pid}.jpg"}],
        "is_in_stock": True,
        "variations": [],
    }
    item.update(kw)
    return item


class FakeTransport:
    def __init__(self, pages: list[list[Any]], variations: Mapping[int, list[Any]] | None = None):
        self.pages = pages
        self.variations = variations or {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get_page(self, url: str, params: Mapping[str, Any]) -> StorePage:
        self.calls.append((url, dict(params)))
        if params.get("parent"):
            return StorePage(self.variations[int(params["parent"])], 1)
        return StorePage(self.pages[int(params["page"]) - 1], len(self.pages))


def _run(transport: FakeTransport, **kw: Any) -> list[base.ParsedRow]:
    adapter = StoreApiAdapter(transport, **kw)
    out = []
    for ref in adapter.discover(SOURCE):
        raw = adapter.fetch(ref)
        out.append(base.ParsedRow(raw, adapter.extract(raw)))
    return out


def test_pagination_walks_every_page_and_maps_fields() -> None:
    t = FakeTransport([[_product(1), _product(2)], [_product(3)]])
    rows = _run(t)
    assert [r.product.sku for r in rows] == ["A-1", "A-2", "A-3"]
    first = rows[0].product
    assert first.title == "Pan 1"
    assert first.price == "12.50"
    assert first.description == "Cast iron"
    assert first.url == "https://shop.example.test/p/1"
    assert [c[1]["page"] for c in t.calls] == [1, 2]
    json.dumps(rows[0].observation.payload)


def test_images_and_variants_land_in_the_payload() -> None:
    variation = {"id": 11, "sku": "A-1-R", "prices": {"price": "1399", "currency_minor_unit": 2}}
    t = FakeTransport([[_product(1, variations=[{"id": 11}])]], {1: [variation]})
    (row,) = _run(t)
    payload = row.observation.payload
    assert payload["images"] == ["https://img.example.test/1.jpg"]
    assert payload["variants"] == [{"id": 11, "sku": "A-1-R", "price": "13.99"}]
    assert payload["in_stock"] is True


def test_price_uses_the_minor_unit() -> None:
    t = FakeTransport(
        [[_product(1, prices={"price": "1250", "currency_minor_unit": 0})]],
    )
    assert _run(t)[0].product.price == "1250.00"


def test_product_without_sku_gets_a_stable_identity() -> None:
    (row,) = _run(FakeTransport([[_product(7, sku="")]]))
    assert row.product.sku == "store-7"


def test_http_error_is_typed() -> None:
    class Boom:
        def get_page(self, url: str, params: Mapping[str, Any]) -> StorePage:
            raise StoreApiHttpError(503)

    with pytest.raises(StoreApiHttpError) as exc:
        list(StoreApiAdapter(Boom()).discover(SOURCE))
    assert exc.value.status == 503
    assert isinstance(exc.value, base.AdapterError)


@pytest.mark.parametrize("bad", [{"id": 1}, [1, 2], [_product(1, prices="x")]])
def test_malformed_response_is_a_typed_error(bad: Any) -> None:
    t = FakeTransport([bad if isinstance(bad, list) else [bad]])
    with pytest.raises(StoreApiResponseError):
        _run(t)


def test_page_cap_stops_a_runaway_catalog() -> None:
    pages = [[_product(i)] for i in range(1, 9)]
    with pytest.raises(StoreApiLimitError):
        _run(FakeTransport(pages))


def test_fetch_of_an_unknown_ref_is_typed() -> None:
    adapter = StoreApiAdapter(FakeTransport([[]]))
    with pytest.raises(StoreApiResponseError):
        adapter.fetch(base.SourceRef("nope"))
