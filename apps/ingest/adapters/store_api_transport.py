"""Production transport of the Store API adapter (ING.3): `StoreApiTransport` on `safe_get`.

Every request goes through the SSRF-guarded client (MIG.12): https only, no redirects, vetted
addresses, connect/read timeouts, a total deadline and a byte cap. The shop's Store API is
public, so there is no stored credential; a caller may pass extra request headers (an API key
header, say). They are never logged and never reach an error message.

Error contract: every failure is a fixed-text `StoreApiError`. Messages and `__cause__` never
carry the URL (its query included), the headers or the guard's own message; the cause is
dropped with `from None`.
"""

import json
from collections.abc import Callable, Mapping
from typing import Any, Final
from urllib.parse import urlencode

from apps.core import safe_http
from apps.ingest.adapters.store_api import (
    StoreApiHttpError,
    StoreApiResponseError,
    StorePage,
    TransportLimits,
    split_url,
)

TOTAL_PAGES_HEADER: Final = "X-WP-TotalPages"
DEFAULT_TIMEOUT: Final = (5.0, 15.0)  # (connect, read) seconds per step
DEFAULT_DEADLINE: Final = 30.0  # seconds for one page, all steps together

SafeGet = Callable[..., safe_http.SafeResponse]


class SafeStoreApiTransport:
    def __init__(
        self,
        *,
        headers: Mapping[str, str] | None = None,
        timeout: tuple[float, float] = DEFAULT_TIMEOUT,
        deadline: float = DEFAULT_DEADLINE,
        get: SafeGet = safe_http.safe_get,
    ) -> None:
        self._headers = {"Accept": "application/json", **(headers or {})}
        self._timeout = timeout
        self._deadline = deadline
        self._get = get

    def __repr__(self) -> str:  # headers may hold a secret
        return "SafeStoreApiTransport()"

    def get_page(self, url: str, params: Mapping[str, Any], limits: TransportLimits) -> StorePage:
        parts = split_url(url)  # a fixed-text StoreApiSourceError, never the parser's message
        if f"{parts.scheme}://{parts.netloc}".lower() not in {
            o.lower() for o in limits.allowed_origins
        }:
            raise StoreApiHttpError(0)
        full = f"{url}?{urlencode(sorted(params.items()))}"
        try:
            response = self._get(
                full,
                timeout=self._timeout,
                deadline=self._deadline,
                max_bytes=limits.max_bytes,
                allowed_schemes=("https",),
                max_redirects=0,
                headers=self._headers,
            )
        except safe_http.ResponseTooLarge:
            raise StoreApiResponseError("The answer is larger than allowed.") from None
        except safe_http.SafeHttpError:
            raise StoreApiHttpError(0) from None
        if not 200 <= response.status < 300:
            raise StoreApiHttpError(response.status)
        try:
            items = json.loads(response.body)
        except (ValueError, RecursionError):
            raise StoreApiResponseError("The answer is not JSON.") from None
        return StorePage(items, _total_pages(response, items, params))


def _total_pages(response: safe_http.SafeResponse, items: Any, params: Mapping[str, Any]) -> int:
    declared = response.headers.get(TOTAL_PAGES_HEADER)
    if declared is not None:
        if not declared.isascii() or not declared.isdigit() or len(declared) > 9:
            raise StoreApiResponseError("The page count header is not a number.")
        return int(declared)
    # No header: a full page may have a successor, a short one is the last.
    page = int(params.get("page", 1))
    full = isinstance(items, list) and len(items) >= int(params.get("per_page", 1))
    return page + 1 if full else page
