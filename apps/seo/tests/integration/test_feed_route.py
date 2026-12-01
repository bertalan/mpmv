"""SEO.3: the public feed route, its cache and the gross sale price. Needs human review
(owner): prices."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from defusedxml import ElementTree
from django.core.cache import cache
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Product
from apps.core.i18n import primary_language
from apps.core.site_url import site_root_url
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.seo import feed, feed_views
from apps.seo.tests.integration.test_google_feed import _product, vendor  # noqa: F401
from apps.tax.tests.factories import TaxRateFactory

pytestmark = pytest.mark.django_db
D = Decimal
NS = {"g": "http://base.google.com/ns/1.0"}
SINCE = utc(2020, 1, 1)
LANG = primary_language()  # `it` under MPMV_LANGUAGES=it,de


@pytest.fixture(autouse=True)
def _platform(monkeypatch: pytest.MonkeyPatch) -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=SINCE, country="IT")
    TaxRateFactory.create(
        country="IT", category="standard", rate=D("22"), valid_from=SINCE, valid_to=None
    )
    cache.clear()
    monkeypatch.setattr(feed, "SALE_APPLIED_AT_CHECKOUT", True)


def _get(language: str = LANG, **extra: Any) -> Any:
    return Client().get(reverse("google_feed", kwargs={"language": language}), **extra)


def _items(response: Any) -> list[Any]:
    return list(ElementTree.fromstring(response.content).iterfind("channel/item"))


def test_the_feed_is_xml_public_and_not_indexed(vendor: Any) -> None:  # noqa: F811
    _product(vendor, (LANG,), price_net=D("10.00"))
    response = _get()
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/xml")
    assert "noindex" in response["X-Robots-Tag"]
    assert len(_items(response)) == 1


def test_an_unknown_language_is_a_404() -> None:
    assert _get("xx").status_code == 404


def test_every_url_comes_from_site_base_url_never_the_request_host(vendor: Any) -> None:  # noqa: F811
    _product(vendor, (LANG,), price_net=D("10.00"))
    response = _get(HTTP_HOST="testserver")
    assert b"testserver" not in response.content
    assert site_root_url().encode() in response.content


def test_the_route_is_rate_limited_per_address(
    vendor: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(feed_views, "RATE_LIMIT", 2)
    assert [_get().status_code for _ in range(3)] == [200, 200, 429]
    assert _get().get("Retry-After")


def test_a_second_request_is_served_from_the_cache(vendor: Any) -> None:  # noqa: F811
    _product(vendor, (LANG,), price_net=D("10.00"))
    first = _get().content
    Product.objects.update(price_net=D("20.00"))  # no save(): nothing bumps the fingerprint
    assert _get().content == first


def test_a_product_change_purges_the_cache(vendor: Any) -> None:  # noqa: F811
    item = _product(vendor, (LANG,), price_net=D("10.00"))
    assert _items(_get())[0].findtext("g:price", namespaces=NS) == "12.20 EUR"
    item.price_net = D("20.00")
    item.save()
    assert _items(_get())[0].findtext("g:price", namespaces=NS) == "24.40 EUR"


def test_the_ttl_stops_at_the_next_sale_boundary(vendor: Any) -> None:  # noqa: F811
    now = timezone.now()
    _product(
        vendor,
        (LANG,),
        price_net=D("10.00"),
        sale_price_net=D("8.00"),
        sale_from=now - dt.timedelta(hours=1),
        sale_to=now + dt.timedelta(seconds=90),
    )
    assert 0 < feed.cache_seconds(now) <= 91
    Product.objects.update(sale_price_net=None, sale_from=None, sale_to=None)
    assert feed.cache_seconds(now) == feed.CACHE_SECONDS


def test_the_sale_is_gross_and_below_the_regular_price(vendor: Any) -> None:  # noqa: F811
    now = timezone.now()
    _product(
        vendor,
        (LANG,),
        price_net=D("10.00"),
        sale_price_net=D("8.00"),
        sale_from=now - dt.timedelta(hours=1),
        sale_to=now + dt.timedelta(days=1),
    )
    (found,) = _items(_get())
    assert found.findtext("g:price", namespaces=NS) == "12.20 EUR"
    assert found.findtext("g:sale_price", namespaces=NS) == "9.76 EUR"  # 8.00 + 22%
    assert found.findtext("g:sale_price_effective_date", namespaces=NS)


def test_no_sale_is_published_while_the_checkout_ignores_it(
    vendor: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(feed, "SALE_APPLIED_AT_CHECKOUT", False)
    _product(vendor, (LANG,), price_net=D("10.00"), sale_price_net=D("8.00"))
    (found,) = _items(_get())
    assert found.find("g:sale_price", NS) is None


def test_a_variant_with_its_own_price_never_gets_the_product_sale(vendor: Any) -> None:  # noqa: F811
    from apps.catalog.tests.factories import VariantFactory

    item = _product(
        vendor, (LANG,), price_net=D("10.00"), kind="variable", sale_price_net=D("8.00")
    )
    VariantFactory.create(product=item, price_net_override=D("9.00"))
    (found,) = _items(_get())
    assert found.find("g:sale_price", NS) is None
