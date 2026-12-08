"""SEO.24: the item payload and the HTTP adapter, without a network. Only the opener is replaced
(`open_url`); tokens are generated, never literal."""

import json
import secrets
import urllib.error
import urllib.request
from decimal import Decimal
from typing import Any

import pytest

from apps.seo import merchant_client as mc
from apps.seo.feed_engine import FeedItem, FeedShipping


def _item(**kwargs: Any) -> FeedItem:
    values: dict[str, Any] = {
        "id": "mpmv-abc",
        "title": "Gasket",
        "description": "A gasket",
        "link": "https://shop.example/it/p/x",
        "image_link": "https://shop.example/m/x.jpg",
        "additional_images": (),
        "item_group_id": "",
        "attributes": (),
        "availability": "in_stock",
        "price": "122.00 EUR",
        "gtin": "",
        "mpn": "",
        "brand": "Acme",
        "google_category_id": None,
        "identifier_exists": False,
        "shipping": (FeedShipping("IT", "Standard", Decimal("11.90"), "EUR", Decimal("0.5")),),
        "external_seller_id": "v-1",
        "feed_label": "IT",
        "content_language": "it",
    }
    return FeedItem(**{**values, **kwargs})


def test_the_payload_carries_label_language_price_and_shipping_in_micros() -> None:
    body = mc.product_payload(_item())
    assert (body["offerId"], body["feedLabel"], body["contentLanguage"]) == ("mpmv-abc", "IT", "it")
    attrs = body["productAttributes"]
    assert attrs["price"] == {"amountMicros": "122000000", "currencyCode": "EUR"}
    assert attrs["availability"] == "IN_STOCK"
    assert attrs["shipping"][0]["price"]["amountMicros"] == "11900000"
    assert attrs["externalSellerId"] == "v-1"
    assert "gtins" not in attrs
    assert "itemGroupId" not in attrs


class _Answer:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def __enter__(self) -> "_Answer":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self.payload


def test_an_unconfigured_adapter_refuses_before_any_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mc, "open_url", lambda *a, **k: pytest.fail("no request"))
    with pytest.raises(mc.MerchantNotConfigured):
        mc.HttpMerchantClient("", "").list_item_ids("accounts/1/dataSources/2")


def test_a_data_source_is_created_with_the_token_and_the_pair_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = secrets.token_urlsafe(24)
    sent: list[urllib.request.Request] = []

    def fake_open(request: urllib.request.Request, *, timeout: float) -> _Answer:
        sent.append(request)
        return _Answer(b'{"name": "accounts/9/dataSources/5"}')

    monkeypatch.setattr(mc, "open_url", fake_open)
    client = mc.HttpMerchantClient("9", token)
    assert client.create_data_source(display_name="x", country="IT", language="it") == (
        "accounts/9/dataSources/5"
    )
    (request,) = sent
    assert (
        request.full_url
        == "https://merchantapi.googleapis.com/datasources/v1/accounts/9/dataSources"
    )
    assert request.get_header("Authorization") == f"Bearer {token}"
    assert json.loads(request.data)["primaryProductDataSource"]["feedLabel"] == "IT"  # type: ignore[arg-type]


def test_an_error_never_carries_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    token = secrets.token_urlsafe(24)

    def fail(request: urllib.request.Request, *, timeout: float) -> _Answer:
        raise urllib.error.HTTPError(request.full_url, 403, f"denied {token}", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr(mc, "open_url", fail)
    with pytest.raises(mc.MerchantError) as raised:
        mc.HttpMerchantClient("9", token).delete_product("ds", "o", country="IT", language="it")
    assert token not in str(raised.value)
    assert "403" in str(raised.value)


def test_deleting_what_is_gone_is_not_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def gone(request: urllib.request.Request, *, timeout: float) -> _Answer:
        raise urllib.error.HTTPError(request.full_url, 404, "gone", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr(mc, "open_url", gone)
    mc.HttpMerchantClient("9", secrets.token_urlsafe(8)).delete_data_source(
        "accounts/9/dataSources/5"
    )


def test_the_item_list_follows_pages_and_keeps_this_data_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pages = [
        {
            "products": [
                {"dataSource": "ds1", "offerId": "a"},
                {"dataSource": "ds2", "offerId": "b"},
            ],
            "nextPageToken": "t",
        },
        {"products": [{"dataSource": "ds1", "offerId": "c"}]},
    ]
    monkeypatch.setattr(
        mc, "open_url", lambda request, *, timeout: _Answer(json.dumps(pages.pop(0)).encode())
    )
    assert mc.HttpMerchantClient("9", secrets.token_urlsafe(8)).list_item_ids("ds1") == ["a", "c"]
