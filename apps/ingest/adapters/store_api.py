"""Generic Store API adapter (ING.3, spec 08): any shop exposing a WooCommerce-style Store API
(`GET <base>/products?page=N&per_page=M`, prices as integer strings in minor units).

The adapter never opens a connection. It talks to a `StoreApiTransport` that the caller
supplies; the production transport is `store_api_transport.SafeStoreApiTransport` on the
SSRF-guarded client (MIG.12), wired into import runs by `apps.ingest.fetch`, so this module is not
an outbound call site. Tests use an in-memory transport.

The response is untrusted JSON: every shape problem is a `StoreApiResponseError`, never an
`AttributeError`/`KeyError`. Pagination, variants and total requests are capped; responses
are byte-capped by the transport. Images and variants have no column in `ExtractedProduct`;
they travel in the observation payload.
"""

import html
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final, Protocol
from urllib.parse import SplitResult, urlsplit

from apps.ingest.adapters import base

CODE: Final = "store_api"
_TAG: Final = re.compile(r"<[^>]{0,2000}>")  # bounded: no unbounded scan on hostile markup


class StoreApiError(base.AdapterError):
    """Base of every error this adapter raises."""


class StoreApiHttpError(StoreApiError):
    """The transport got a non-success HTTP status (status 0: no answer)."""

    def __init__(self, status: int) -> None:
        super().__init__(f"The store API answered with status {status}.")
        self.status = status


class StoreApiResponseError(StoreApiError):
    """The answer is not the JSON shape the Store API promises."""


class StoreApiLimitError(StoreApiError):
    """The catalog is larger than the source caps allow."""


class StoreApiSourceError(StoreApiError):
    """The source configuration is not acceptable."""


MAX_URL: Final = 2048
MAX_SKU: Final = 100
MAX_TITLE: Final = 500
MAX_DESCRIPTION: Final = 20_000
MAX_RAW_DESCRIPTION: Final = 200_000  # checked before the tag strip, so the regex input is bounded
MAX_IMAGES: Final = 50
_MINOR_DIGITS: Final = re.compile(r"[0-9]{1,20}")


def split_url(value: object) -> SplitResult:
    """`urlsplit` that fails with a fixed-text `StoreApiSourceError`: the parser's own message
    can quote the URL (a bad IPv6 host does), so it and its cause are dropped."""
    if not isinstance(value, str):
        raise StoreApiSourceError("The URL is not text.")
    try:
        parts = urlsplit(value)
        parts.hostname  # noqa: B018 - parsing the host is lazy and may raise ValueError
    except ValueError:
        raise StoreApiSourceError("The URL cannot be parsed.") from None
    return parts


def _check_url(value: str, what: str) -> str:
    """https only, bounded length, no userinfo. Host and SSRF checks stay in the transport."""
    try:
        parts = split_url(value)
    except StoreApiSourceError:
        raise StoreApiResponseError(f"The {what} is not a usable https URL.") from None
    if (
        len(value) > MAX_URL
        or parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
    ):
        raise StoreApiResponseError(f"The {what} is not a usable https URL.")
    return value


@dataclass(frozen=True)
class StoreApiSource:
    base_url: str
    page_size: int = 100
    max_pages: int = 200
    max_items: int = 20_000
    max_variants: int = 200  # per product
    max_variant_pages: int = 5  # per product
    max_requests: int = 2_000  # every get_page call of one discovery run
    max_bytes: int = base.DEFAULT_MAX_BYTES  # per response, enforced by the transport

    def __post_init__(self) -> None:
        try:
            _check_url(self.base_url, "base URL")
        except StoreApiResponseError as exc:
            raise StoreApiSourceError(str(exc)) from None
        if "?" in self.base_url or "#" in self.base_url:
            # The adapter appends its own path and query: a query or fragment here would end up
            # in every request (and in what might be logged), so it is refused, not merged.
            raise StoreApiSourceError("The base URL must not carry a query or a fragment.")
        if not 1 <= self.page_size <= 100:
            raise StoreApiSourceError("page_size must be between 1 and 100.")
        for name in (
            "max_pages",
            "max_items",
            "max_variants",
            "max_variant_pages",
            "max_requests",
            "max_bytes",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise StoreApiSourceError(f"{name} must be a positive integer.")

    @property
    def origin(self) -> str:
        parts = split_url(self.base_url)
        return f"{parts.scheme}://{parts.netloc}"


@dataclass(frozen=True)
class StorePage:
    items: Any  # decoded JSON, validated by the adapter
    total_pages: int

    def __post_init__(self) -> None:
        if isinstance(self.total_pages, bool) or not isinstance(self.total_pages, int):
            raise StoreApiResponseError("total_pages is not an integer.")
        if self.total_pages < 0:
            raise StoreApiResponseError("total_pages is negative.")


@dataclass(frozen=True)
class TransportLimits:
    """What the transport must enforce on every request it makes for one `get_page` call.

    `max_bytes`: abort while streaming once the body passes it (raise `StoreApiResponseError`).
    `allowed_origins`: scheme://host[:port] values; every hop, redirects included, must stay in
    this set (hook for the per-origin allow-list of ING.3 2/n; 1/n only passes the base origin).
    """

    max_bytes: int
    allowed_origins: tuple[str, ...]


class StoreApiTransport(Protocol):
    """Production transport = `SafeStoreApiTransport` on the SSRF-guarded client (MIG.12).

    Failure contract: a non-2xx status or a connect/timeout failure raises `StoreApiHttpError`
    (status 0 for no answer); an oversize or non-JSON body raises `StoreApiResponseError`.
    """

    def get_page(
        self, url: str, params: Mapping[str, Any], limits: TransportLimits
    ) -> StorePage: ...


def _price(prices: object) -> str | None:
    """Integer-string minor units to a 2-place Decimal string (ROUND_HALF_UP); strict."""
    if not isinstance(prices, dict):
        raise StoreApiResponseError("The prices block is not an object.")
    raw = prices.get("price")
    if raw in (None, ""):
        return None
    if isinstance(raw, int) and not isinstance(raw, bool):
        raw = str(raw)
    if not isinstance(raw, str) or not _MINOR_DIGITS.fullmatch(raw):
        raise StoreApiResponseError("The price is not a non-negative integer string.")
    minor = prices.get("currency_minor_unit", 2)
    if isinstance(minor, bool) or not isinstance(minor, int) or not 0 <= minor <= 6:
        raise StoreApiResponseError("The currency minor unit is not usable.")
    amount = Decimal(raw).scaleb(-minor)
    if not amount.is_finite() or not 0 <= amount <= base.MAX_AMOUNT:
        raise StoreApiResponseError("The price is out of range.")
    return str(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _text(value: object, limit: int, what: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise StoreApiResponseError(f"The {what} is not text.")
    value = value.strip()
    if len(value) > limit:
        raise StoreApiResponseError(f"The {what} is too long.")
    return value


def _int_id(value: object, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise StoreApiResponseError(f"The {what} has no integer id.")
    return value


def _flag(value: object) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    raise StoreApiResponseError("is_in_stock is not a boolean.")


class StoreApiAdapter:
    """One-shot per `discover` call: the whole catalog is read and validated eagerly, so a bad
    item aborts the run and leaves the cache of the previous run untouched."""

    code = CODE

    def __init__(self, transport: StoreApiTransport) -> None:
        self.transport = transport
        self._cache: dict[str, base.RawObservation] = {}

    def _get(
        self, source: StoreApiSource, counter: list[int], params: Mapping[str, Any]
    ) -> StorePage:
        counter[0] += 1
        if counter[0] > source.max_requests:
            raise StoreApiLimitError("The discovery needed more requests than allowed.")
        limits = TransportLimits(source.max_bytes, (source.origin,))
        url = source.base_url.rstrip("/") + "/products"
        return self.transport.get_page(url, params, limits)

    def _items(self, source: StoreApiSource, counter: list[int]) -> Iterator[Mapping[str, Any]]:
        page, seen = 1, 0
        while True:
            if page > source.max_pages:
                raise StoreApiLimitError("The catalog has more pages than allowed.")
            result = self._get(source, counter, {"page": page, "per_page": source.page_size})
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

    def _variants(
        self, source: StoreApiSource, counter: list[int], item: Mapping[str, Any], pid: int
    ) -> list[dict[str, Any]]:
        stubs = item.get("variations") or []
        if not isinstance(stubs, list):
            raise StoreApiResponseError("The variations are not a list.")
        if not stubs:
            return []
        out: list[dict[str, Any]] = []
        page = 1
        while True:
            if page > source.max_variant_pages:
                raise StoreApiLimitError(f"Product {pid} has more variant pages than allowed.")
            result = self._get(
                source,
                counter,
                {"parent": pid, "type": "variation", "page": page, "per_page": source.page_size},
            )
            if not isinstance(result.items, list) or not all(
                isinstance(v, dict) for v in result.items
            ):
                raise StoreApiResponseError(
                    f"The variations answer of product {pid} is not a list of objects."
                )
            for v in result.items:
                if len(out) >= source.max_variants:
                    raise StoreApiLimitError(f"Product {pid} has more variants than allowed.")
                try:
                    out.append(
                        {
                            "id": _int_id(v.get("id"), "variant"),
                            "sku": _text(v.get("sku"), MAX_SKU, "variant SKU"),
                            "price": _price(v.get("prices", {})),
                        }
                    )
                except StoreApiResponseError as exc:
                    raise StoreApiResponseError(f"Product {pid}: {exc}") from None
            if page >= result.total_pages:
                return out
            page += 1

    def _payload(
        self, source: StoreApiSource, counter: list[int], item: Mapping[str, Any]
    ) -> dict[str, Any]:
        pid = _int_id(item.get("id"), "product")
        images = item.get("images") or []
        if not isinstance(images, list):
            raise StoreApiResponseError("The images are not a list.")
        if len(images) > MAX_IMAGES:
            raise StoreApiResponseError("The product has too many images.")
        srcs = []
        for image in images:
            if not isinstance(image, dict):
                raise StoreApiResponseError("An image is not an object.")
            src = _text(image.get("src"), MAX_URL, "image URL")
            if src:
                srcs.append(_check_url(src, "image URL"))
        permalink = _text(item.get("permalink"), MAX_URL, "product URL")
        raw_description = _text(item.get("description"), MAX_RAW_DESCRIPTION, "description")
        description = html.unescape(_TAG.sub("", raw_description)).strip()
        if len(description) > MAX_DESCRIPTION:
            raise StoreApiResponseError("The description is too long.")
        return {
            "id": pid,
            "sku": _text(item.get("sku"), MAX_SKU, "SKU") or f"store-{pid}",
            "title": _text(item.get("name"), MAX_TITLE, "name"),
            "description": description,
            "price": _price(item.get("prices", {})),
            "url": _check_url(permalink, "product URL") if permalink else "",
            "in_stock": _flag(item.get("is_in_stock")),
            "images": srcs,
            "variants": self._variants(source, counter, item, pid),
        }

    def discover(self, source: Any) -> Iterator[base.SourceRef]:
        counter = [0]
        cache: dict[str, base.RawObservation] = {}
        refs: list[base.SourceRef] = []
        for item in self._items(source, counter):
            payload = self._payload(source, counter, item)
            identity = payload["sku"]
            if identity in cache:
                raise StoreApiResponseError(f"Duplicate product identity {identity!r}.")
            ref = base.SourceRef(identity=identity, locator=f"product:{payload['id']}")
            cache[identity] = base.RawObservation(ref, payload)
            refs.append(ref)
        self._cache = cache
        return iter(refs)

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
