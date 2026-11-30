"""Generic Store API adapter (ING.3, spec 08): any shop exposing a WooCommerce-style Store API
(`GET <base>/products?page=N&per_page=M`, prices as integer strings in minor units).

The adapter never opens a connection. It talks to a `StoreApiTransport` that the caller
supplies; the production transport must be the SSRF-guarded client (MIG.12) and is wired in a
later slice, so this module is not an outbound call site. Tests use an in-memory transport.

The response is untrusted JSON: every shape problem is a `StoreApiResponseError`, never an
`AttributeError`/`KeyError`. Pagination is capped (`max_pages`, `max_items`). Images and
variants have no column in `ExtractedProduct`; they travel in the observation payload.
"""

import html
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Final, Protocol

from apps.ingest.adapters import base

CODE: Final = "store_api"
_TAG: Final = re.compile(r"<[^>]{0,2000}>")  # bounded: no unbounded scan on hostile markup


class StoreApiError(base.AdapterError):
    """Base of every error this adapter raises."""


class StoreApiHttpError(StoreApiError):
    """The transport got a non-success HTTP status (or failed to connect: status 0)."""

    def __init__(self, status: int) -> None:
        super().__init__(f"The store API answered with status {status}.")
        self.status = status


class StoreApiResponseError(StoreApiError):
    """The answer is not the JSON shape the Store API promises."""


class StoreApiLimitError(StoreApiError):
    """The catalog is larger than `max_pages` / `max_items` allow."""


@dataclass(frozen=True)
class StoreApiSource:
    base_url: str
    page_size: int = 100
    max_pages: int = 200
    max_items: int = 20_000


@dataclass(frozen=True)
class StorePage:
    items: Any  # decoded JSON, validated by the adapter
    total_pages: int


class StoreApiTransport(Protocol):
    def get_page(self, url: str, params: Mapping[str, Any]) -> StorePage: ...


def _price(prices: object) -> str | None:
    if not isinstance(prices, dict):
        raise StoreApiResponseError("The prices block is not an object.")
    raw = prices.get("price")
    if raw in (None, ""):
        return None
    minor = prices.get("currency_minor_unit", 2)
    if isinstance(minor, bool) or not isinstance(minor, int) or not 0 <= minor <= 6:
        raise StoreApiResponseError("The currency minor unit is not usable.")
    try:
        amount = Decimal(str(raw)).scaleb(-minor)
    except InvalidOperation as exc:
        raise StoreApiResponseError("The price is not a number.") from exc
    if not amount.is_finite() or not 0 <= amount <= base.MAX_AMOUNT:
        raise StoreApiResponseError("The price is out of range.")
    return str(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


class StoreApiAdapter:
    code = CODE

    def __init__(self, transport: StoreApiTransport) -> None:
        self.transport = transport
        self._cache: dict[str, base.RawObservation] = {}

    def _items(self, source: StoreApiSource) -> Iterator[Mapping[str, Any]]:
        url = source.base_url.rstrip("/") + "/products"
        page, seen = 1, 0
        while True:
            if page > source.max_pages:
                raise StoreApiLimitError("The catalog has more pages than allowed.")
            result = self.transport.get_page(url, {"page": page, "per_page": source.page_size})
            if not isinstance(result.items, list):
                raise StoreApiResponseError("The products answer is not a list.")
            for item in result.items:
                if not isinstance(item, dict):
                    raise StoreApiResponseError("A product is not an object.")
                seen += 1
                if seen > source.max_items:
                    raise StoreApiLimitError("The catalog has more items than allowed.")
                yield item
            if page >= result.total_pages:
                return
            page += 1

    def _variants(self, source: StoreApiSource, item: Mapping[str, Any]) -> list[dict[str, Any]]:
        stubs = item.get("variations") or []
        if not isinstance(stubs, list):
            raise StoreApiResponseError("The variations are not a list.")
        if not stubs:
            return []
        url = source.base_url.rstrip("/") + "/products"
        result = self.transport.get_page(
            url, {"parent": item["id"], "type": "variation", "per_page": source.page_size}
        )
        if not isinstance(result.items, list) or not all(isinstance(v, dict) for v in result.items):
            raise StoreApiResponseError("The variations answer is not a list of objects.")
        return [
            {"id": v.get("id"), "sku": _text(v.get("sku")), "price": _price(v.get("prices", {}))}
            for v in result.items
        ]

    def discover(self, source: Any) -> Iterator[base.SourceRef]:
        self._cache.clear()
        for item in self._items(source):
            pid = item.get("id")
            if isinstance(pid, bool) or not isinstance(pid, int):
                raise StoreApiResponseError("A product has no integer id.")
            images = item.get("images") or []
            if not isinstance(images, list):
                raise StoreApiResponseError("The images are not a list.")
            identity = _text(item.get("sku")) or f"store-{pid}"
            payload: dict[str, Any] = {
                "id": pid,
                "sku": identity,
                "title": _text(item.get("name")),
                "description": html.unescape(_TAG.sub("", _text(item.get("description")))).strip(),
                "price": _price(item.get("prices", {})),
                "url": _text(item.get("permalink")),
                "in_stock": bool(item.get("is_in_stock")),
                "images": [i["src"] for i in images if isinstance(i, dict) and _text(i.get("src"))],
                "variants": self._variants(source, item),
            }
            ref = base.SourceRef(identity=identity, locator=f"product:{pid}")
            self._cache[identity] = base.RawObservation(ref, payload)
            yield ref

    def fetch(self, ref: base.SourceRef) -> base.RawObservation:
        try:
            return self._cache[ref.identity]
        except KeyError:
            raise StoreApiResponseError("The item was not discovered.") from None

    def extract(self, raw: base.RawObservation) -> base.ExtractedProduct:
        p = raw.payload
        if not p.get("title"):
            raise StoreApiResponseError("The product has no name.")
        return base.ExtractedProduct(
            sku=p["sku"],
            title=p["title"],
            description=p.get("description", ""),
            price=p.get("price"),
            url=p.get("url", ""),
        )
