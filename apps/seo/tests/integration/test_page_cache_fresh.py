"""SEO.6 2b: a cached page is really gone after a change (a shown price is never stale).

The other purge tests spy on a listener. These fill the real page cache with a page that shows a
value read from the database, change the value, and ask again: the next request must be a miss
that shows the new value. Also: the purge waits for the commit, a failing listener never breaks
the write, and a sale boundary caps the page lifetime.
"""

import datetime as dt
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any

import pytest
from django.core.cache import caches
from django.http import HttpRequest, HttpResponse

from apps.catalog.models import Product
from apps.catalog.services import next_sale_boundary, set_product_price
from apps.catalog.tests.factories import ProductFactory
from apps.core import public_cache
from apps.core.audit import AuditContext
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.seo import page_cache
from apps.seo import page_cache_engine as engine
from apps.seo.tests.integration.test_page_cache import make_middleware, page_request
from apps.tax.models import TaxRate
from apps.tax.tests.factories import TaxRateFactory, VendorTaxProfileFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="user:staff@example.com", source="admin")
Commit = Callable[..., Any]


@pytest.fixture(autouse=True)
def real_cache(settings: Any) -> Iterator[None]:
    settings.PAGE_CACHE_ENABLED = True
    caches["pagecache"].clear()
    yield
    caches["pagecache"].clear()


def serve(shown: Callable[[], object]) -> Callable[[HttpRequest], HttpResponse]:
    """A cached public page that shows a value read from the database at render time."""
    middleware = make_middleware(
        lambda request: HttpResponse(
            f"<html><body>{shown()}</body></html>", content_type="text/html; charset=utf-8"
        )
    )
    return lambda request: middleware(request)


def ask(view: Callable[[HttpRequest], HttpResponse]) -> tuple[str, str]:
    response = view(page_request())
    return str(response.get("X-Page-Cache")), response.content.decode()


def assert_fresh_after(
    shown: Callable[[], object], change: Callable[[], object], commit: Commit
) -> None:
    view = serve(shown)
    assert ask(view)[0] == "MISS"
    before = ask(view)
    assert before[0] == "HIT"
    with commit(execute=True):
        change()
    status, body = ask(view)
    assert status == "MISS"
    assert body != before[1]
    assert str(shown()) in body


def test_a_cached_price_is_gone_after_a_price_change(
    django_capture_on_commit_callbacks: Commit,
) -> None:
    product = ProductFactory.create(price_net=Decimal("10.00"))
    assert_fresh_after(
        lambda: Product.objects.get(pk=product.pk).price_net,
        lambda: set_product_price(product, price_net=Decimal("12.50"), ctx=CTX),
        django_capture_on_commit_callbacks,
    )


def test_a_cached_rate_is_gone_after_a_new_tax_rate(
    django_capture_on_commit_callbacks: Commit,
) -> None:
    """Rates are never edited in place: a change is a new row."""
    TaxRateFactory.create()

    def rates() -> list[Decimal]:
        return list(TaxRate.objects.order_by("valid_from").values_list("rate", flat=True))

    assert_fresh_after(
        rates,
        lambda: TaxRateFactory.create(rate=Decimal("10.0000")),
        django_capture_on_commit_callbacks,
    )


def test_a_cached_vendor_name_is_gone_after_a_vendor_change(
    django_capture_on_commit_callbacks: Commit,
) -> None:
    vendor = VendorFactory.create()

    def change() -> None:
        vendor.display_name = "A new storefront name"
        vendor.save()

    assert_fresh_after(
        lambda: Vendor.objects.get(pk=vendor.pk).display_name,
        change,
        django_capture_on_commit_callbacks,
    )


def test_the_purge_waits_for_the_commit(django_capture_on_commit_callbacks: Commit) -> None:
    product = ProductFactory.create(price_net=Decimal("10.00"))
    view = serve(lambda: Product.objects.get(pk=product.pk).price_net)
    ask(view)
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        set_product_price(product, price_net=Decimal("11.00"), ctx=CTX)
        assert ask(view)[0] == "HIT"  # still inside the transaction: nothing dropped yet
    assert callbacks
    # The listener queues the purge as a new on_commit callback: run those too.
    with django_capture_on_commit_callbacks(execute=True):
        for callback in callbacks:
            callback()
    assert ask(view)[0] == "MISS"


def test_a_failing_listener_does_not_break_the_save(
    monkeypatch: pytest.MonkeyPatch, django_capture_on_commit_callbacks: Commit
) -> None:
    def broken(reason: str) -> None:
        raise RuntimeError("cache down")

    monkeypatch.setattr(public_cache, "_listeners", [broken])
    product = ProductFactory.create(price_net=Decimal("10.00"))
    with django_capture_on_commit_callbacks(execute=True):
        set_product_price(product, price_net=Decimal("11.00"), ctx=CTX)
    assert Product.objects.get(pk=product.pk).price_net == Decimal("11.00")


# --- sale windows: a price flips at a clock time with no write


def test_the_page_lifetime_stops_at_the_next_sale_boundary() -> None:
    now = utc(2027, 3, 1)
    assert engine.cap_to_boundary(300, now + dt.timedelta(seconds=45), now) == 45
    assert engine.cap_to_boundary(300, now + dt.timedelta(seconds=0, milliseconds=200), now) == 0
    assert engine.cap_to_boundary(300, now + dt.timedelta(seconds=45, milliseconds=900), now) == 45
    assert engine.cap_to_boundary(30, now + dt.timedelta(hours=1), now) == 30
    assert engine.cap_to_boundary(300, None, now) == 300
    assert engine.cap_to_boundary(300, now - dt.timedelta(seconds=5), now) == 300


def test_the_next_sale_boundary_is_the_nearest_start_or_end() -> None:
    now = utc(2027, 3, 1)
    assert next_sale_boundary(now) is None
    running = ProductFactory.create(price_net=Decimal("10.00"))
    set_product_price(
        running,
        price_net=Decimal("10.00"),
        sale_price_net=Decimal("8.00"),
        sale_from=now - dt.timedelta(days=1),
        sale_to=now + dt.timedelta(hours=5),
        ctx=CTX,
    )
    later = ProductFactory.create(price_net=Decimal("10.00"))
    set_product_price(
        later,
        price_net=Decimal("10.00"),
        sale_price_net=Decimal("8.00"),
        sale_from=now + dt.timedelta(hours=2),
        sale_to=now + dt.timedelta(days=2),
        ctx=CTX,
    )
    assert next_sale_boundary(now) == now + dt.timedelta(hours=2)
    assert next_sale_boundary(now + dt.timedelta(hours=3)) == now + dt.timedelta(hours=5)
    assert next_sale_boundary(now + dt.timedelta(days=3)) is None


def test_a_stored_page_expires_before_a_sale_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    now = dt.datetime.now(dt.UTC)
    product = ProductFactory.create(price_net=Decimal("10.00"))
    set_product_price(
        product,
        price_net=Decimal("10.00"),
        sale_price_net=Decimal("8.00"),
        sale_from=now - dt.timedelta(hours=1),
        sale_to=now + dt.timedelta(seconds=90),
        ctx=CTX,
    )
    lifetimes: list[int] = []
    real = page_cache.store

    def spy(request: HttpRequest, response: HttpResponse, **kwargs: Any) -> None:
        lifetimes.append(kwargs["timeout"])
        real(request, response, **kwargs)

    monkeypatch.setattr(page_cache, "store", spy)
    ask(serve(lambda: "price"))
    assert 80 <= lifetimes[0] <= 90


def test_a_stored_page_expires_before_a_tax_rate_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    now = dt.datetime.now(dt.UTC)
    TaxRateFactory.create(valid_from=now + dt.timedelta(seconds=90), valid_to=None)
    lifetimes: list[int] = []
    real = page_cache.store

    def spy(request: HttpRequest, response: HttpResponse, **kwargs: Any) -> None:
        lifetimes.append(kwargs["timeout"])
        real(request, response, **kwargs)

    monkeypatch.setattr(page_cache, "store", spy)
    ask(serve(lambda: "gross price"))
    assert 80 <= lifetimes[0] <= 90


def test_a_stored_page_expires_before_a_tax_profile_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    now = dt.datetime.now(dt.UTC)
    VendorTaxProfileFactory.create(
        valid_from=now - dt.timedelta(days=1), valid_to=now + dt.timedelta(seconds=60)
    )
    lifetimes: list[int] = []
    real = page_cache.store

    def spy(request: HttpRequest, response: HttpResponse, **kwargs: Any) -> None:
        lifetimes.append(kwargs["timeout"])
        real(request, response, **kwargs)

    monkeypatch.setattr(page_cache, "store", spy)
    ask(serve(lambda: "gross price"))
    assert 50 <= lifetimes[0] <= 60


def test_a_page_rendered_across_a_boundary_is_not_stored(monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.seo import middleware

    start = dt.datetime.now(dt.UTC)
    TaxRateFactory.create(valid_from=start + dt.timedelta(seconds=30), valid_to=None)
    readings = iter([start, start + dt.timedelta(seconds=100)] * 2)  # a render takes "100 s"
    monkeypatch.setattr(middleware, "_now", lambda: next(readings))
    assert ask(serve(lambda: "old gross price"))[0] == "MISS"
    assert ask(serve(lambda: "old gross price"))[0] == "MISS"  # nothing was kept


@pytest.mark.usefixtures("consumer_prices")
def test_a_stored_page_expires_before_the_operator_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The operator's country decides the anonymous price: its start date is a boundary."""
    import time

    from django.utils import timezone, translation

    from apps.core.models import PlatformOperator
    from apps.seo import middleware
    from apps.tax.prices import consumer_price

    now = timezone.now()
    edge = now + dt.timedelta(seconds=120)
    PlatformOperator.objects.update(valid_to=edge)  # the IT operator (consumer_prices) ends
    PlatformOperatorFactory.create(country="DE", valid_from=edge, valid_to=None)
    vendor = VendorFactory.create()
    lifetimes: list[int] = []
    real = page_cache.store

    def spy(request: HttpRequest, response: HttpResponse, **kwargs: Any) -> None:
        lifetimes.append(kwargs["timeout"])
        real(request, response, **kwargs)

    monkeypatch.setattr(page_cache, "store", spy)

    clock = [now]  # the price is read as of this moment (the page cache moves with it)

    def gross(request: HttpRequest) -> Decimal:
        with translation.override("en"):  # no language implies a country: the operator decides
            return consumer_price(
                Decimal("100.00"), "standard", vendor=vendor, request=request, at=clock[0]
            ).gross

    def view(request: HttpRequest) -> HttpResponse:
        return HttpResponse(
            f"<html><body>{gross(request)}</body></html>", content_type="text/html; charset=utf-8"
        )

    monkeypatch.setattr(middleware, "_now", lambda: now)  # a frozen clock: an exact lifetime
    middleware_ = make_middleware(view)
    first = middleware_(page_request())
    assert first["X-Page-Cache"] == "MISS"
    assert "122.00" in first.content.decode()
    assert lifetimes == [120]
    assert middleware_(page_request())["X-Page-Cache"] == "HIT"
    later = dt.timedelta(seconds=125)  # past the boundary
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 125)
    monkeypatch.setattr(timezone, "now", lambda: now + later)
    monkeypatch.setattr(middleware, "_now", lambda: now + later)
    clock[0] = now + later
    after = middleware_(page_request())
    assert after["X-Page-Cache"] == "MISS"
    assert "119.00" in after.content.decode()


def test_a_failing_boundary_provider_gives_a_miss_not_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(now: dt.datetime) -> dt.datetime | None:
        raise ValueError("naive and aware datetimes")

    monkeypatch.setattr(public_cache, "_boundaries", [broken])
    view = serve(lambda: "page")
    assert ask(view)[0] == "MISS"
    assert ask(view)[0] == "MISS"  # not stored


@pytest.mark.parametrize(
    "bad", [dt.datetime(2099, 1, 1), dt.date(2099, 1, 1)], ids=["naive-datetime", "date"]
)
def test_a_boundary_of_the_wrong_type_gives_a_miss_not_an_error(
    monkeypatch: pytest.MonkeyPatch, bad: object
) -> None:
    """A provider may return anything: only an aware datetime counts, the rest never gives a 500."""
    monkeypatch.setattr(public_cache, "_boundaries", [lambda now: bad])
    view = serve(lambda: "page")
    assert ask(view)[0] == "MISS"
    assert ask(view)[0] == "MISS"  # not stored
