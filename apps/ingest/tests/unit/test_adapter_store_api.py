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
    StoreApiSourceError,
    StorePage,
    TransportLimits,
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

    def get_page(self, url: str, params: Mapping[str, Any], limits: TransportLimits) -> StorePage:
        self.calls.append((url, dict(params)))
        self.limits = limits
        if params.get("parent"):
            pages = self.variations[int(params["parent"])]
            if isinstance(pages, list) and pages and isinstance(pages[0], list):  # list of pages
                return StorePage(pages[int(params["page"]) - 1], len(pages))
            return StorePage(pages, 1)
        return StorePage(self.pages[int(params["page"]) - 1], len(self.pages))


def _run(transport: FakeTransport, source: StoreApiSource = SOURCE) -> list[base.ParsedRow]:
    adapter = StoreApiAdapter(transport)
    out = []
    for ref in adapter.discover(source):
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
        def get_page(
            self, url: str, params: Mapping[str, Any], limits: TransportLimits
        ) -> StorePage:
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


def _one(**kw: Any) -> FakeTransport:
    return FakeTransport([[_product(1, **kw)]])


def test_transport_gets_the_byte_cap_and_the_origin_allow_list() -> None:
    t = _one()
    _run(t, StoreApiSource(base_url=SOURCE.base_url, max_bytes=1234))
    assert t.limits == TransportLimits(1234, ("https://shop.example.test",))


def test_max_items_cap() -> None:
    t = FakeTransport([[_product(1), _product(2)]])
    with pytest.raises(StoreApiLimitError):
        _run(t, StoreApiSource(base_url=SOURCE.base_url, max_items=1))


def test_request_cap_counts_variant_calls() -> None:
    items = [_product(i, variations=[{"id": 1}]) for i in (1, 2)]
    var = {1: [{"id": 5, "prices": {}}], 2: [{"id": 6, "prices": {}}]}
    t = FakeTransport([items], var)
    with pytest.raises(StoreApiLimitError):
        _run(t, StoreApiSource(base_url=SOURCE.base_url, max_requests=2))


def test_variants_are_capped_and_paginated() -> None:
    v = [{"id": i, "sku": f"V{i}", "prices": {"price": "100"}} for i in range(1, 5)]
    big = FakeTransport([[_product(1, variations=[{"id": 1}])]], {1: v})
    with pytest.raises(StoreApiLimitError):
        _run(big, StoreApiSource(base_url=SOURCE.base_url, max_variants=3))
    paged = FakeTransport([[_product(1, variations=[{"id": 1}])]], {1: [v[:2], v[2:]]})
    (row,) = _run(paged)
    assert [x["id"] for x in row.observation.payload["variants"]] == [1, 2, 3, 4]
    assert [c[1]["page"] for c in paged.calls if "parent" in c[1]] == [1, 2]
    with pytest.raises(StoreApiLimitError):
        _run(paged, StoreApiSource(base_url=SOURCE.base_url, max_variant_pages=1))


@pytest.mark.parametrize(
    "kw",
    [
        {"base_url": "http://shop.example.test/api"},
        {"base_url": "https://u:p@shop.example.test/api"},
        {"base_url": "https://shop.example.test/" + "a" * 2100},
        {"base_url": "ftp://shop.example.test"},
        {"base_url": "https://shop.example.test", "page_size": 0},
        {"base_url": "https://shop.example.test", "page_size": 101},
        {"base_url": "https://shop.example.test", "max_pages": 0},
        {"base_url": "https://shop.example.test", "max_items": -1},
        {"base_url": "https://shop.example.test", "max_bytes": 0},
        {"base_url": "https://shop.example.test", "max_requests": True},
    ],
)
def test_source_validation(kw: dict[str, Any]) -> None:
    with pytest.raises(StoreApiSourceError):
        StoreApiSource(**kw)


@pytest.mark.parametrize("total", [True, "3", -1, 1.5, None])
def test_total_pages_is_validated(total: Any) -> None:
    with pytest.raises(StoreApiResponseError):
        StorePage([], total)


@pytest.mark.parametrize(
    "kw",
    [
        {"permalink": "javascript:alert(1)"},
        {"permalink": "http://shop.example.test/p"},
        {"permalink": "https://shop.example.test/" + "a" * 2100},
        {"images": [{"src": "javascript:alert(1)"}]},
        {"images": [{"src": "http://img.example.test/a.jpg"}]},
        {"images": [{"src": "https://img.example.test/" + "a" * 2100}]},
        {"images": [{"src": "https://img.example.test/a.jpg"}] * 51},
        {"images": [42]},
        {"images": {"src": "x"}},
        {"sku": "S" * 101},
        {"name": "N" * 501},
        {"name": ["x"]},
        {"description": "D" * 200_001},
        {"description": "D" * 20_001},
        {"id": "7"},
        {"id": True},
        {"variations": {"a": 1}},
    ],
)
def test_hostile_text_and_urls_are_rejected(kw: dict[str, Any]) -> None:
    with pytest.raises(StoreApiResponseError):
        _run(_one(**kw))


@pytest.mark.parametrize(
    "price",
    [
        "-5",
        "NaN",
        "sNaN",
        "inf",
        "Infinity",
        "1e999999",
        "1e3",
        "12,50",
        "1,250",
        "12.505",
        "1 250",
        " 5",
        "9" * 30,
        "100000000001",
        ["1"],
        {"a": 1},
        True,
        12.5,
        "0x10",
    ],
)
def test_hostile_prices_are_rejected(price: Any) -> None:
    with pytest.raises(StoreApiResponseError):
        _run(_one(prices={"price": price, "currency_minor_unit": 2}))


@pytest.mark.parametrize("minor", [True, -1, 7, "2", 2.0, None])
def test_hostile_minor_units_are_rejected(minor: Any) -> None:
    with pytest.raises(StoreApiResponseError):
        _run(_one(prices={"price": "100", "currency_minor_unit": minor}))


def test_price_limits_and_rounding() -> None:
    top = _run(_one(prices={"price": "100000000000", "currency_minor_unit": 2}))
    assert top[0].product.price == "1000000000.00"
    half_up = _run(_one(prices={"price": "1255", "currency_minor_unit": 3}))
    assert half_up[0].product.price == "1.26"
    assert _run(_one(prices={"price": 1250}))[0].product.price == "12.50"
    assert _run(_one(prices={"price": ""}))[0].product.price is None
    assert _run(_one(prices={"price": "0"}))[0].product.price == "0.00"


def test_duplicate_skus_are_an_error_not_an_overwrite() -> None:
    t = FakeTransport([[_product(1, sku="DUP"), _product(2, sku="DUP")]])
    with pytest.raises(StoreApiResponseError):
        _run(t)
    clash = FakeTransport([[_product(1, sku=""), _product(2, sku="store-1")]])
    with pytest.raises(StoreApiResponseError):
        _run(clash)


@pytest.mark.parametrize("flag", ["false", "true", 0, 1, "", []])
def test_stock_flag_is_strictly_boolean(flag: Any) -> None:
    with pytest.raises(StoreApiResponseError):
        _run(_one(is_in_stock=flag))


def test_stock_flag_values() -> None:
    assert _run(_one(is_in_stock=False))[0].observation.payload["in_stock"] is False
    assert _run(_one(is_in_stock=None))[0].observation.payload["in_stock"] is None


@pytest.mark.parametrize(
    "variations",
    [
        [{"id": "x", "prices": {}}],
        [{"id": True, "prices": {}}],
        [{"id": 5, "prices": {"price": "-1"}}],
        [{"id": 5, "prices": {"price": "NaN"}}],
        [{"id": 5, "sku": "S" * 101}],
        [3],
        {"not": "a list"},
    ],
)
def test_hostile_variants_are_rejected_and_name_the_parent(variations: Any) -> None:
    t = FakeTransport([[_product(1, variations=[{"id": 1}])]], {1: variations})
    with pytest.raises(StoreApiResponseError) as exc:
        _run(t)
    assert "1" in str(exc.value)


def test_a_bad_item_aborts_the_whole_catalog_and_keeps_the_old_cache() -> None:
    adapter = StoreApiAdapter(FakeTransport([[_product(1)]]))
    (ref,) = list(adapter.discover(SOURCE))
    adapter.transport = FakeTransport([[_product(2), _product(3, prices={"price": "x"})]])
    with pytest.raises(StoreApiResponseError):
        adapter.discover(SOURCE)
    assert adapter.fetch(ref).payload["id"] == 1


def test_two_discoveries_do_not_mix_state() -> None:
    adapter = StoreApiAdapter(FakeTransport([[_product(1)]]))
    first = adapter.discover(SOURCE)  # eager: already complete, abandoned unused
    second = list(adapter.discover(SOURCE))
    assert list(first) == second
