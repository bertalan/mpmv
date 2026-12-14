"""Production transport of the Store API adapter (ING.3): fake `safe_get`, no network."""

import json
import secrets
from collections.abc import Mapping
from typing import Any

import pytest

from apps.core import safe_http
from apps.ingest.adapters.store_api import (
    StoreApiAdapter,
    StoreApiHttpError,
    StoreApiResponseError,
    StoreApiSource,
    TransportLimits,
)
from apps.ingest.adapters.store_api_transport import SafeStoreApiTransport

ORIGIN = "https://shop.example.test"
URL = f"{ORIGIN}/api/products"
LIMITS = TransportLimits(1000, (ORIGIN,))
SECRET = secrets.token_urlsafe()  # random per run; compared only against itself


class FakeGet:
    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, url: str, **kw: Any) -> safe_http.SafeResponse:
        self.calls.append((url, kw))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        assert isinstance(answer, safe_http.SafeResponse)
        return answer


def _resp(
    body: Any, status: int = 200, headers: Mapping[str, str] | None = None
) -> safe_http.SafeResponse:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return safe_http.SafeResponse(status, safe_http.Headers(dict(headers or {})), raw, ORIGIN)


def test_page_with_header_and_guard_arguments() -> None:
    get = FakeGet(_resp([{"id": 1}], headers={"X-WP-TotalPages": "3"}))
    page = SafeStoreApiTransport(get=get).get_page(URL, {"per_page": 2, "page": 1}, LIMITS)
    assert page.items == [{"id": 1}]
    assert page.total_pages == 3
    url, kw = get.calls[0]
    assert url == f"{URL}?page=1&per_page=2"
    assert kw["max_bytes"] == 1000
    assert kw["max_redirects"] == 0
    assert kw["allowed_schemes"] == ("https",)
    assert kw["timeout"][0] > 0
    assert kw["deadline"] > 0


def test_total_pages_inferred_without_header() -> None:
    get = FakeGet(_resp([1, 2]), _resp([1]))
    t = SafeStoreApiTransport(get=get)
    assert t.get_page(URL, {"page": 1, "per_page": 2}, LIMITS).total_pages == 2
    assert t.get_page(URL, {"page": 2, "per_page": 2}, LIMITS).total_pages == 2


@pytest.mark.parametrize("value", ["abc", "-1", "1" * 12, "٣"])
def test_bad_page_count_header(value: str) -> None:
    get = FakeGet(_resp([], headers={"X-WP-TotalPages": value}))
    with pytest.raises(StoreApiResponseError):
        SafeStoreApiTransport(get=get).get_page(URL, {"page": 1}, LIMITS)


def test_origin_outside_allow_list_makes_no_request() -> None:
    get = FakeGet()
    with pytest.raises(StoreApiHttpError):
        SafeStoreApiTransport(get=get).get_page("https://evil.example.test/p", {}, LIMITS)
    assert get.calls == []


@pytest.mark.parametrize(
    "exc",
    [
        safe_http.UnsafeUrl("https://shop.example.test/api?token=" + SECRET),
        safe_http.BlockedAddress("10.0.0.1"),
        safe_http.TooManyRedirects("redirect refused"),
        safe_http.TransportFailure("boom"),
        safe_http.DeadlineExceeded("deadline"),
        safe_http.ResolutionFailed("nx"),
    ],
)
def test_guard_failures_become_status_zero_without_echo(exc: Exception) -> None:
    t = SafeStoreApiTransport(headers={"X-Api-Key": SECRET}, get=FakeGet(exc))
    with pytest.raises(StoreApiHttpError) as info:
        t.get_page(URL, {"page": 1, "token": SECRET}, LIMITS)
    assert info.value.status == 0
    assert info.value.__cause__ is None
    assert info.value.__suppress_context__
    assert SECRET not in str(info.value)
    assert "shop.example" not in str(info.value)


def test_http_refused_by_the_guard() -> None:
    # No fake: the real guard refuses a plain http URL before any I/O.
    limits = TransportLimits(1000, ("http://shop.example.test",))
    with pytest.raises(StoreApiHttpError) as info:
        SafeStoreApiTransport().get_page("http://shop.example.test/p", {}, limits)
    assert info.value.status == 0


def test_blocked_address_refused_by_the_real_guard() -> None:
    limits = TransportLimits(1000, ("https://127.0.0.1",))
    with pytest.raises(StoreApiHttpError):
        SafeStoreApiTransport().get_page("https://127.0.0.1/p?k=" + SECRET, {}, limits)


def test_oversize_is_a_response_error() -> None:
    t = SafeStoreApiTransport(get=FakeGet(safe_http.ResponseTooLarge("body")))
    with pytest.raises(StoreApiResponseError):
        t.get_page(URL, {}, LIMITS)


@pytest.mark.parametrize("status", [301, 401, 404, 500])
def test_non_success_status(status: int) -> None:
    with pytest.raises(StoreApiHttpError) as info:
        SafeStoreApiTransport(get=FakeGet(_resp([], status))).get_page(URL, {}, LIMITS)
    assert info.value.status == status


def test_non_json_body_does_not_echo_it() -> None:
    t = SafeStoreApiTransport(get=FakeGet(_resp(b"<html>" + SECRET.encode())))
    with pytest.raises(StoreApiResponseError) as info:
        t.get_page(URL, {}, LIMITS)
    assert SECRET not in str(info.value)


def test_deeply_nested_json_is_a_response_error() -> None:
    t = SafeStoreApiTransport(get=FakeGet(_resp(b"[" * 100_000)))
    with pytest.raises(StoreApiResponseError):
        t.get_page(URL, {}, LIMITS)


def test_custom_headers_sent_and_repr_hides_them() -> None:
    get = FakeGet(_resp([]))
    t = SafeStoreApiTransport(headers={"X-Api-Key": SECRET}, timeout=(1.0, 2.0), get=get)
    t.get_page(URL, {}, LIMITS)
    kw = get.calls[0][1]
    assert kw["headers"]["X-Api-Key"] == SECRET
    assert kw["timeout"] == (1.0, 2.0)
    assert SECRET not in repr(t)


def test_adapter_walks_pages_through_the_transport() -> None:
    def item(n: int) -> dict[str, Any]:
        return {"id": n, "name": f"P{n}", "sku": f"S{n}", "prices": {"price": "100"}}

    get = FakeGet(_resp([item(1), item(2)]), _resp([item(3)]))
    source = StoreApiSource(base_url=f"{ORIGIN}/api", page_size=2)
    refs = list(StoreApiAdapter(SafeStoreApiTransport(get=get)).discover(source))
    assert [r.identity for r in refs] == ["S1", "S2", "S3"]
    assert [c[0] for c in get.calls] == [
        f"{ORIGIN}/api/products?page=1&per_page=2",
        f"{ORIGIN}/api/products?page=2&per_page=2",
    ]
