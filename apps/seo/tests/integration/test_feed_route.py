"""SEO.3: the public feed route, its cache and the gross sale price. Needs human review
(owner): prices."""

import datetime as dt
import time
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
    blocked = _get()
    assert blocked.get("Retry-After")
    assert "noindex" in blocked["X-Robots-Tag"]
    # a second address has its own counter
    assert _get(REMOTE_ADDR="198.51.100.7").status_code == 200


def test_the_limit_is_the_shared_core_counter_not_the_cache(
    vendor: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apps.core.models import Throttle

    monkeypatch.setattr(feed_views, "RATE_LIMIT", 1)
    _get()
    cache.clear()  # another worker has another cache: the count must survive
    assert _get().status_code == 429
    assert Throttle.objects.filter(key__startswith="seo-feed:ip:").exists()


def test_the_feed_is_cacheable_for_a_short_time(vendor: Any) -> None:  # noqa: F811
    response = _get()
    assert response["Cache-Control"] == "public, max-age=300"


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


def _price(language: str = LANG) -> list[str]:
    return [str(i.findtext("g:price", namespaces=NS)) for i in _items(_get(language))]


def test_a_variant_change_purges_the_cache(vendor: Any) -> None:  # noqa: F811
    from apps.catalog.tests.factories import VariantFactory

    item = _product(vendor, (LANG,), price_net=D("10.00"), kind="variable")
    variant = VariantFactory.create(product=item, price_net_override=D("9.00"))
    assert _price() == ["10.98 EUR"]
    variant.price_net_override = D("20.00")
    variant.save()
    assert _price() == ["24.40 EUR"]


def test_a_vendor_status_change_through_the_service_purges_the_cache(
    vendor: Any,  # noqa: F811
    django_capture_on_commit_callbacks: Any,
) -> None:
    from apps.core.audit import AuditContext
    from apps.vendors.models import Vendor
    from apps.vendors.services import change_status

    _product(vendor, (LANG,), price_net=D("10.00"))
    assert len(_price()) == 1
    ctx = AuditContext(actor_label="system:test", source="system")
    with django_capture_on_commit_callbacks(execute=True):
        change_status(vendor, Vendor.Status.SUSPENDED, ctx=ctx)
    assert _price() == []


def test_publishing_a_translation_adds_the_product_to_that_languages_feed(
    vendor: Any,  # noqa: F811
) -> None:
    from apps.catalog.tests.factories import ProductTranslationFactory

    other = next(code for code in ("it", "de") if code != primary_language())
    item = _product(vendor, (primary_language(),), price_net=D("10.00"))
    assert _price(other) == []
    ProductTranslationFactory.create(
        product=item, language=other, slug=f"t-{item.pk}", status="published"
    )
    assert len(_price(other)) == 1


def test_a_new_cover_image_purges_the_cache(vendor: Any) -> None:  # noqa: F811
    from apps.catalog.tests.factories import ProductImageFactory

    item = _product(vendor, (LANG,), price_net=D("10.00"))
    before = _get().content
    ProductImageFactory.create(product=item, position=9)
    assert _get().content != before


def test_a_burst_of_misses_builds_the_feed_once(
    vendor: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _product(vendor, (LANG,), price_net=D("10.00"))
    calls = []
    real = feed.feed_report

    def counting(language: str) -> Any:
        calls.append(language)
        return real(language)

    monkeypatch.setattr(feed, "feed_report", counting)
    key = feed.feed_cache_key(LANG)
    first = feed.cached_feed_xml(LANG)
    assert feed.cached_feed_xml(LANG) == first
    assert calls == [LANG]
    # a builder holds the lock and has not stored the copy yet: the request waits, then builds
    cache.delete(key)
    cache.add(key + ":lock", "another-builder", 60)
    monkeypatch.setattr(feed, "BUILD_WAIT_SECONDS", 0.1)
    assert feed.cached_feed_xml(LANG) == first
    assert calls == [LANG, LANG]


def _sale_product(vendor: Any, **sale: Any) -> None:  # noqa: F811
    _product(vendor, (LANG,), price_net=D("10.00"), sale_price_net=D("8.00"), **sale)


def test_the_ttl_is_the_default_without_a_sale_or_after_its_end(vendor: Any) -> None:  # noqa: F811
    now = timezone.now()
    assert feed.cache_seconds(now) == feed.CACHE_SECONDS
    _sale_product(
        vendor, sale_from=now - dt.timedelta(days=2), sale_to=now - dt.timedelta(seconds=5)
    )
    assert feed.cache_seconds(now) == feed.CACHE_SECONDS  # past: no wait


def test_the_ttl_stops_at_a_future_sale_start(vendor: Any) -> None:  # noqa: F811
    now = timezone.now()
    _sale_product(
        vendor, sale_from=now + dt.timedelta(seconds=40), sale_to=now + dt.timedelta(days=2)
    )
    assert feed.cache_seconds(now) == 41


def test_with_both_edges_the_nearest_one_wins(vendor: Any) -> None:  # noqa: F811
    now = timezone.now()
    _sale_product(
        vendor, sale_from=now + dt.timedelta(seconds=30), sale_to=now + dt.timedelta(seconds=500)
    )
    assert feed.cache_seconds(now) == 31  # the start comes before the end
    _sale_product(
        vendor, sale_from=now - dt.timedelta(hours=1), sale_to=now + dt.timedelta(seconds=20)
    )
    assert feed.cache_seconds(now) == 21  # another sale ends sooner


def test_the_ttl_is_still_bounded_with_the_flag_as_it_ships(
    vendor: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(feed, "SALE_APPLIED_AT_CHECKOUT", False)
    now = timezone.now()
    _sale_product(
        vendor, sale_from=now - dt.timedelta(hours=1), sale_to=now + dt.timedelta(seconds=90)
    )
    assert 0 < feed.cache_seconds(now) <= 91


def test_a_dated_active_sale_is_held_back_while_the_flag_is_false(
    vendor: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(feed, "SALE_APPLIED_AT_CHECKOUT", False)
    now = timezone.now()
    _sale_product(vendor, sale_from=now - dt.timedelta(hours=1), sale_to=now + dt.timedelta(days=1))
    (found,) = _items(_get())
    assert found.find("g:sale_price", NS) is None
    assert found.find("g:sale_price_effective_date", NS) is None
    assert found.findtext("g:price", namespaces=NS) == "12.20 EUR"


def test_skipped_countries_are_reported_for_staff_and_logged_on_a_rebuild(
    vendor: Any,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    from apps.shipping.tests.factories import (
        ShippingMethodFactory,
        ShippingZoneFactory,
        SpecialAreaFactory,
        WeightBandFactory,
    )

    _product(vendor, (LANG,), price_net=D("10.00"))
    method = ShippingMethodFactory.create(
        vendor=vendor, zone=ShippingZoneFactory.create(countries=["IT"])
    )
    WeightBandFactory.create(method=method, cost_net=D("9.90"))
    SpecialAreaFactory.create(postcode_patterns=[], states=["NU"])  # province-only: skips IT
    with caplog.at_level("WARNING", logger="apps.seo.feed"):
        assert _get().status_code == 200
    assert feed.feed_skipped_countries(LANG) == {"IT": 1}
    assert any("country IT" in r.getMessage() for r in caplog.records)


def test_a_failing_build_releases_the_lock_and_the_next_call_builds(
    vendor: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _product(vendor, (LANG,), price_net=D("10.00"))
    real = feed.feed_report
    attempts = []

    def failing_once(language: str) -> Any:
        attempts.append(language)
        if len(attempts) == 1:
            raise RuntimeError("the build failed")
        return real(language)

    monkeypatch.setattr(feed, "feed_report", failing_once)
    with pytest.raises(RuntimeError):
        feed.cached_feed_xml(LANG)
    lock = feed.feed_cache_key(LANG) + ":lock"
    assert cache.add(lock, "probe", 60)  # the lock is free
    cache.delete(lock)
    assert "<item>" in feed.cached_feed_xml(LANG)
    assert len(attempts) == 2


def test_a_builder_never_releases_a_lock_that_another_builder_holds_now(
    vendor: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _product(vendor, (LANG,), price_net=D("10.00"))
    real = feed.feed_report
    lock = feed.feed_cache_key(LANG) + ":lock"

    def slow(language: str) -> Any:
        cache.set(lock, "the-next-builder", 60)  # this build outlived its own lock
        return real(language)

    monkeypatch.setattr(feed, "feed_report", slow)
    feed.cached_feed_xml(LANG)
    assert cache.get(lock) == "the-next-builder"


def test_a_waiting_request_returns_the_copy_the_builder_stores(
    vendor: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _product(vendor, (LANG,), price_net=D("10.00"))
    key = feed.feed_cache_key(LANG)
    cache.add(key + ":lock", "the-builder", 60)
    calls = []
    monkeypatch.setattr(feed, "feed_report", lambda language: calls.append(language))
    stored = {"n": 0}

    def builder_finishes(_seconds: float) -> None:
        stored["n"] += 1
        cache.set(key, "<built-by-the-other-builder/>", 60)

    monkeypatch.setattr(time, "sleep", builder_finishes)
    assert feed.cached_feed_xml(LANG) == "<built-by-the-other-builder/>"
    assert calls == []  # the waiter never built
    assert stored["n"] == 1


def test_the_proxy_age_stops_at_the_next_sale_boundary(vendor: Any) -> None:  # noqa: F811
    now = timezone.now()
    _product(
        vendor,
        (LANG,),
        price_net=D("10.00"),
        sale_price_net=D("8.00"),
        sale_from=now - dt.timedelta(hours=1),
        sale_to=now + dt.timedelta(seconds=90),
    )
    age = int(_get()["Cache-Control"].rsplit("max-age=", 1)[1])
    assert 0 < age <= 91
    Product.objects.update(sale_price_net=None, sale_from=None, sale_to=None)
    assert _get()["Cache-Control"] == "public, max-age=300"


def test_a_stock_change_through_the_catalog_service_purges_the_cache(
    vendor: Any,  # noqa: F811
) -> None:
    from apps.catalog.services import SkuRow, update_by_sku
    from apps.core.audit import AuditContext

    item = _product(vendor, (LANG,), price_net=D("10.00"), stock_status="in_stock", stock_qty=5)
    assert _items(_get())[0].findtext("g:availability", namespaces=NS) == "in_stock"
    ctx = AuditContext(actor_id=1, actor_label="staff:catalog", source="admin", ip="127.0.0.1")
    update_by_sku(
        vendor, [SkuRow(item.sku, {"stock_qty": 0, "stock_status": "out_of_stock"})], ctx=ctx
    )
    assert _items(_get())[0].findtext("g:availability", namespaces=NS) == "out_of_stock"


def test_the_report_command_prints_the_skipped_countries_and_unpriced_products(
    vendor: Any,  # noqa: F811
) -> None:
    from io import StringIO

    from django.core.management import call_command

    from apps.shipping.tests.factories import (
        ShippingMethodFactory,
        ShippingZoneFactory,
        SpecialAreaFactory,
        WeightBandFactory,
    )

    _product(vendor, (LANG,), price_net=D("10.00"))
    _product(vendor, (LANG,), price_net=D("10.00"), fiscal_category="reduced")  # no rate
    method = ShippingMethodFactory.create(
        vendor=vendor, zone=ShippingZoneFactory.create(countries=["IT"])
    )
    WeightBandFactory.create(method=method, cost_net=D("9.90"))
    SpecialAreaFactory.create(postcode_patterns=[], states=["NU"])
    out = StringIO()
    call_command("merchant_feed_report", stdout=out)
    text = out.getvalue()
    assert f"{LANG}: 2 candidates" in text
    assert "products without a price: 1" in text
    assert "shipping skipped: IT: 1" in text
