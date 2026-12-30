"""The Merchant API client interface (SEO.24, spec 10) and its HTTP adapter.

Everything in `seo` talks to Google's Merchant API through `MerchantClient`; tests replace it
with `apps.seo.tests.merchant_fake.FakeMerchantClient` (through `get_merchant_client`, never a
patch on internals) and never call the network. `HttpMerchantClient` is the one place that
speaks HTTP (standard library, no Google SDK, redirects refused by `apps.core.outbound`).

Credentials come from the environment (`MPMV_MERCHANT_ACCOUNT_ID`, `MPMV_MERCHANT_ACCESS_TOKEN`,
read by the settings), never from the repository. The adapter takes a bearer token as given: a
short-lived token is the deployment's business until the service-account exchange is added
(ops step of SEO.29). The endpoints and payload shapes follow the Merchant API v1 reference and
are checked against the real account at the STAGE validation (SEO.29).
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Protocol

from django.conf import settings
from django.utils.module_loading import import_string

from apps.core.outbound import open_url

from .feed_engine import FeedItem

API_BASE = "https://merchantapi.googleapis.com"
TIMEOUT_SECONDS = 20
PAGE_SIZE = 250
MAX_PAGES = 400  # 100,000 products; a longer listing is a loop, not a catalogue
DATA_SOURCE_NAME = re.compile(r"accounts/\d+/dataSources/\d+")


class MerchantError(Exception):
    """The Merchant API refused or failed a call. The message never carries a token or a body."""


class MerchantNotConfigured(MerchantError):
    """No account id or access token in the environment."""


class MerchantClient(Protocol):
    """What `seo` needs from the Merchant API, one primary data source per (country, language)."""

    def create_data_source(self, *, display_name: str, country: str, language: str) -> str:
        """Create a primary API data source for the feed label `country` and the content
        language `language`; returns its remote name (the id every other call takes)."""
        ...

    def delete_data_source(self, data_source_id: str) -> None:
        """Delete the data source. Deleting one that is already gone is not an error."""
        ...

    def insert_product(self, data_source_id: str, item: FeedItem) -> None:
        """Insert or replace the item under its feed label and content language."""
        ...

    def delete_product(
        self, data_source_id: str, item_id: str, *, country: str, language: str
    ) -> None:
        """Delete one item. Deleting one that is already gone is not an error."""
        ...

    def list_item_ids(self, data_source_id: str) -> list[str]:
        """The offer ids of the items the data source holds."""
        ...


def _micros(price: str) -> dict[str, str]:
    amount, _, currency = price.partition(" ")
    return {"amountMicros": str(int(Decimal(amount) * 1_000_000)), "currencyCode": currency}


def product_payload(item: FeedItem) -> dict[str, Any]:
    """The `productInputs.insert` body of an item: pure, so it is tested without a network."""
    attributes: dict[str, Any] = {
        "title": item.title,
        "description": item.description,
        "link": item.link,
        "imageLink": item.image_link,
        "availability": item.availability.upper().replace(" ", "_"),
        "price": _micros(item.price),
        "brand": item.brand,
        "identifierExists": item.identifier_exists,
        "shipping": [
            {
                "price": {
                    "amountMicros": str(int(s.price * 1_000_000)),
                    "currencyCode": s.currency,
                },
                "country": s.country,
                "service": s.service,
                **({"postalCode": s.postal_codes[0]} if len(s.postal_codes) == 1 else {}),
            }
            for s in item.shipping
        ],
    }
    optional: dict[str, Any] = {
        "gtins": [item.gtin] if item.gtin else [],
        "mpn": item.mpn,
        "itemGroupId": item.item_group_id,
        "additionalImageLinks": list(item.additional_images),
        "googleProductCategory": str(item.google_category_id or ""),
        "externalSellerId": item.external_seller_id,
    }
    attributes.update({key: value for key, value in optional.items() if value})
    return {
        "offerId": item.id,
        "contentLanguage": item.content_language,
        "feedLabel": item.feed_label,
        "productAttributes": attributes,
    }


class HttpMerchantClient:
    """The Merchant API over HTTPS with a bearer token from the settings."""

    def __init__(self, account_id: str = "", access_token: str = "") -> None:
        self.account_id = account_id or settings.MERCHANT_ACCOUNT_ID
        self._token = access_token or settings.MERCHANT_ACCESS_TOKEN

    def _call(
        self, method: str, path: str, *, query: Mapping[str, str] | None = None, body: Any = None
    ) -> dict[str, Any]:
        if not self.account_id or not self._token:
            raise MerchantNotConfigured("The Merchant API account is not configured.")
        url = f"{API_BASE}/{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(  # noqa: S310 (the fixed https API base)
            url,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with open_url(request, timeout=TIMEOUT_SECONDS) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and method == "DELETE":
                return {}
            raise MerchantError(
                f"Merchant API {exc.code} on {method} {path.split('/')[0]}"
            ) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise MerchantError(
                f"Merchant API unreachable on {method} {path.split('/')[0]}"
            ) from None
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            raise MerchantError("Merchant API answered with invalid JSON") from None

    def _account(self) -> str:
        return f"accounts/{urllib.parse.quote(self.account_id, safe='')}"

    def create_data_source(self, *, display_name: str, country: str, language: str) -> str:
        answer = self._call(
            "POST",
            f"datasources/v1/{self._account()}/dataSources",
            body={
                "displayName": display_name,
                "primaryProductDataSource": {
                    "feedLabel": country,
                    "contentLanguage": language,
                    "countries": [country],
                },
            },
        )
        name = answer.get("name")
        if not isinstance(name, str) or not name:
            raise MerchantError("Merchant API created no data source name")
        return name

    def delete_data_source(self, data_source_id: str) -> None:
        if not DATA_SOURCE_NAME.fullmatch(data_source_id):
            raise MerchantError("Merchant data source name is malformed")
        self._call("DELETE", f"datasources/v1/{urllib.parse.quote(data_source_id, safe='/')}")

    def insert_product(self, data_source_id: str, item: FeedItem) -> None:
        self._call(
            "POST",
            f"products/v1/{self._account()}/productInputs:insert",
            query={"dataSource": data_source_id},
            body=product_payload(item),
        )

    def delete_product(
        self, data_source_id: str, item_id: str, *, country: str, language: str
    ) -> None:
        name = urllib.parse.quote(f"{language}~{country}~{item_id}", safe="")
        self._call(
            "DELETE",
            f"products/v1/{self._account()}/productInputs/{name}",
            query={"dataSource": data_source_id},
        )

    def list_item_ids(self, data_source_id: str) -> list[str]:
        """Products are listed per account, so the data source is matched on each product."""
        ids: list[str] = []
        token = ""
        seen: set[str] = set()
        for _page in range(MAX_PAGES):
            query = {"pageSize": str(PAGE_SIZE), **({"pageToken": token} if token else {})}
            answer = self._call("GET", f"products/v1/{self._account()}/products", query=query)
            for product in answer.get("products", []):
                if product.get("dataSource") == data_source_id and product.get("offerId"):
                    ids.append(str(product["offerId"]))
            token = str(answer.get("nextPageToken") or "")
            if not token:
                return ids
            if token in seen:
                raise MerchantError("Merchant API repeated a page token")
            seen.add(token)
        raise MerchantError("Merchant API listing exceeded the page cap (pages)")


def get_merchant_client() -> MerchantClient:
    """The client services use: `settings.MERCHANT_CLIENT_FACTORY`, a dotted path to a
    callable. Tests point it at a fake; production at `HttpMerchantClient`."""
    factory = import_string(settings.MERCHANT_CLIENT_FACTORY)
    client: MerchantClient = factory()
    return client
