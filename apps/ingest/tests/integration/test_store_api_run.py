"""ING.3 3/n: a Store API source fetches through the SSRF-guarded transport inside its import
run. Only `safe_get` (the external provider) is faked, through the transport's own interface."""

import json
import secrets
from typing import Any

import pytest
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.catalog.models import Product
from apps.catalog.tests.factories import ProductFactory
from apps.core import safe_http
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.ingest import fetch, services, sync
from apps.ingest.adapters.store_api_transport import SafeStoreApiTransport
from apps.ingest.models import ImportRun, ReviewItem, SourceItem, SourceState, SupplierSource
from apps.ingest.tests.factories import SourceItemFactory, SupplierSourceFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="job:ingest", source="job")
ORIGIN = "https://shop.example.test"
SECRET = secrets.token_urlsafe()  # random per run; compared only against itself


class FakeGet:
    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.urls: list[str] = []

    def __call__(self, url: str, **kw: Any) -> safe_http.SafeResponse:
        self.urls.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        assert isinstance(answer, safe_http.SafeResponse)
        return answer


def _answer(items: list[dict[str, Any]]) -> safe_http.SafeResponse:
    headers = safe_http.Headers({"X-WP-TotalPages": "1"})
    return safe_http.SafeResponse(200, headers, json.dumps(items).encode(), ORIGIN)


def _item(pid: int, sku: str, *, in_stock: bool) -> dict[str, Any]:
    return {
        "id": pid,
        "sku": sku,
        "name": f"Product {pid}",
        "prices": {"price": "1230", "currency_minor_unit": 2},
        "permalink": f"{ORIGIN}/p/{pid}",
        "is_in_stock": in_stock,
    }


def _setup(
    monkeypatch: pytest.MonkeyPatch, get: FakeGet, *, write: bool, base_url: str = ""
) -> tuple[SupplierSource, SourceItem, Product]:
    source = SupplierSourceFactory.create(
        adapter_code="store_api",
        write_enabled=write,
        is_active=True,
        config={"store_api": {"base_url": base_url or f"{ORIGIN}/wp-json/wc/store/v1"}},
    )
    prod = ProductFactory.create(vendor=source.vendor, stock_qty=5)
    item = SourceItemFactory.create(source=source, product=prod, sku="SUP-1")
    monkeypatch.setattr(fetch, "build_transport", lambda _s: SafeStoreApiTransport(get=get))
    return source, item, prod


def _catalog() -> list[dict[str, Any]]:
    return [_item(7, "SUP-1", in_stock=False), _item(8, "NOT-HERE", in_stock=True)]


def _run(source: SupplierSource, kind: str = ImportRun.Kind.STOCK) -> ImportRun:
    run = sync.run_sync(source, kind, ctx=CTX, now=timezone.now())
    assert run is not None
    return run


def test_a_real_run_fetches_records_the_state_and_applies_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get = FakeGet(_answer(_catalog()))
    source, item, prod = _setup(monkeypatch, get, write=True)
    run = _run(source)
    assert run.status == ImportRun.Status.SUCCEEDED
    assert run.dry_run is False
    assert get.urls == [f"{ORIGIN}/wp-json/wc/store/v1/products?page=1&per_page=100"]
    state = SourceState.objects.get(item=item)
    assert (state.stock_status, state.stock_quantity, state.native_id) == (0, 0, 7)
    assert "price" not in state.state  # Store API prices are not recorded in this slice
    prod.refresh_from_db()
    assert prod.stock_qty == 0
    assert "fetched: 2, state changes: 1, unmatched: 1, errors: 0" in run.log
    assert not SourceItem.objects.filter(sku="NOT-HERE").exists()  # matching is not this step


def test_the_dry_run_makes_the_same_requests_and_report_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_get = FakeGet(_answer(_catalog()))
    real_source, _, _ = _setup(monkeypatch, real_get, write=True)
    real = _run(real_source)

    dry_get = FakeGet(_answer(_catalog()))
    dry_source, dry_item, dry_prod = _setup(monkeypatch, dry_get, write=False)
    dry = _run(dry_source)

    assert dry.status == ImportRun.Status.SUCCEEDED
    assert dry.dry_run is True
    assert dry_get.urls == real_get.urls
    assert (dry.seen, dry.unchanged, dry.skipped, dry.errors) == (
        real.seen,
        real.unchanged,
        real.skipped,
        real.errors,
    )
    assert real.log.splitlines()[1:] == dry.log.splitlines()[1:]  # line 0 names the mode
    assert dry.updated == 0
    assert not SourceState.objects.filter(item=dry_item).exists()
    # Like a file source, a dry run leaves no sync summary audit behind.
    assert not AuditLog.objects.filter(action=sync.SYNC_RUN, target_key=str(dry.public_id)).exists()
    dry_prod.refresh_from_db()
    assert dry_prod.stock_qty == 5


def test_a_transport_failure_fails_the_run_without_the_url_in_the_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get = FakeGet(safe_http.SafeHttpError(f"{ORIGIN}/?token={SECRET}"))
    source, item, _prod = _setup(monkeypatch, get, write=True)
    run = _run(source)
    assert run.status == ImportRun.Status.FAILED
    assert SECRET not in run.log
    assert ORIGIN not in run.log
    assert not SourceState.objects.filter(item=item).exists()


def test_a_base_url_with_a_query_fails_the_run_before_any_request(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    get = FakeGet()
    source, _, _ = _setup(monkeypatch, get, write=True, base_url=f"{ORIGIN}/api?key={SECRET}")
    run = _run(source)
    assert run.status == ImportRun.Status.FAILED
    assert "StoreApiSourceError" in run.log
    assert SECRET not in run.log
    assert SECRET not in caplog.text
    assert get.urls == []


def test_a_file_source_never_builds_a_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_s: SupplierSource) -> SafeStoreApiTransport:
        raise AssertionError("file sources do not fetch")

    monkeypatch.setattr(fetch, "build_transport", refuse)
    source = SupplierSourceFactory.create(write_enabled=True, is_active=True)
    run = _run(source)
    assert run.status == ImportRun.Status.SUCCEEDED
    assert "fetched:" not in run.log


def test_a_price_run_on_a_store_api_source_fetches_and_writes_no_price(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get = FakeGet()  # any request would fail the run
    source, item, prod = _setup(monkeypatch, get, write=True)
    price_before = prod.price_net
    run = _run(source, ImportRun.Kind.PRICE)
    assert run.status == ImportRun.Status.SUCCEEDED
    assert get.urls == []
    assert "prices are not supported yet" in run.log
    assert (run.seen, run.updated) == (0, 0)
    assert not SourceState.objects.filter(item=item).exists()
    prod.refresh_from_db()
    assert prod.price_net == price_before


def test_back_in_stock_keeps_zero_and_opens_one_non_blocking_review(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get = FakeGet(
        _answer([_item(7, "SUP-1", in_stock=False)]),
        _answer([_item(7, "SUP-1", in_stock=True)]),
        _answer([_item(7, "SUP-1", in_stock=True)]),
    )
    source, item, prod = _setup(monkeypatch, get, write=True)
    assert _run(source).status == ImportRun.Status.SUCCEEDED
    prod.refresh_from_db()
    assert prod.stock_qty == 0

    second = _run(source)
    assert second.status == ImportRun.Status.SUCCEEDED
    prod.refresh_from_db()
    assert prod.stock_qty == 0  # no quantity is invented
    reviews = ReviewItem.objects.filter(item=item)
    assert reviews.count() == 1
    review = reviews.get()
    assert review.blocking is False
    assert review.decision in {ReviewItem.Decision.PENDING, ReviewItem.Decision.DEFERRED}
    assert review.payload["reason"] == fetch.BACK_IN_STOCK

    # Decide the review so it is no longer open: a regression that reports every in-stock run
    # would then open a second one instead of silently refreshing the open one.
    services.decide_review(
        review,
        ReviewItem.Decision.ACCEPTED,
        user=UserFactory.create(platform_staff=True),
        ctx=CTX,
    )
    audits_before = AuditLog.objects.filter(action__startswith="ingest.review.").count()

    assert _run(source).status == ImportRun.Status.SUCCEEDED  # still in stock: nothing new
    assert ReviewItem.objects.filter(item=item).count() == 1
    assert AuditLog.objects.filter(action__startswith="ingest.review.").count() == audits_before
    assert not AuditLog.objects.filter(action=sync.REVIEW_REFRESHED).exists()


def test_two_products_with_one_sku_are_an_error_and_neither_is_recorded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get = FakeGet(_answer([_item(7, "SUP-1", in_stock=False), _item(9, "sup-1", in_stock=False)]))
    source, item, prod = _setup(monkeypatch, get, write=True)
    run = _run(source)
    assert run.status == ImportRun.Status.SUCCEEDED
    assert "errors: 1" in run.log
    assert not SourceState.objects.filter(item=item).exists()
    prod.refresh_from_db()
    assert prod.stock_qty == 5


def test_two_items_with_one_sku_are_an_error_and_neither_is_recorded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get = FakeGet(_answer([_item(7, "SUP-1", in_stock=False)]))
    source, item, _prod = _setup(monkeypatch, get, write=True)
    other = SourceItemFactory.create(
        source=source, product=ProductFactory.create(vendor=source.vendor), sku="SUP-1"
    )
    run = _run(source)
    assert run.status == ImportRun.Status.SUCCEEDED
    assert "errors: 1" in run.log
    assert not SourceState.objects.filter(item__in=[item, other]).exists()
