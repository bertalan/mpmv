"""ING.17 2/2: identity findings become blocking review items in the import run."""

from typing import Any

import pytest
from django.utils import timezone

from apps.catalog.tests.factories import ProductFactory
from apps.core.audit import AuditContext
from apps.ingest import reports, sync
from apps.ingest.models import ImportRun, ReviewItem, SourceItem
from apps.ingest.tests.factories import (
    ImportRunFactory,
    SourceItemFactory,
    SourceStateFactory,
    SourceStateVersionFactory,
    SupplierSourceFactory,
)

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="job:ingest", source="job")
LINES = ("alpha", "beta")


def titled(source: Any, old: str, new: str, **item: Any) -> SourceItem:
    product = ProductFactory.create(vendor=source.vendor)
    row = SourceItemFactory.create(source=source, product=product, **item)
    for version, title in ((1, old), (2, new)):
        SourceStateVersionFactory.create(item=row, version=version, state={"title": title})
    SourceStateFactory.create(item=row, version=2, state={"kind": "simple", "title": new})
    return row


def run_for(source: Any, **kw: Any) -> ImportRun:
    return ImportRunFactory.create(source=source, **{"dry_run": False, **kw})


def identity_items() -> Any:
    return ReviewItem.objects.filter(kind=ReviewItem.Kind.IDENTITY_CHANGE)


def test_a_changed_line_word_opens_one_blocking_item() -> None:
    source = SupplierSourceFactory.create(write_enabled=True)
    row = titled(source, "Alpha lamp", "Beta lamp")
    titled(source, "Alpha desk", "Alpha desk")  # same line: nothing
    result = sync.sync_identity(run_for(source), ctx=CTX, lines=LINES)
    assert result.reviews == 1
    review = identity_items().get()
    assert review.item_id == row.pk
    assert review.blocking
    assert review.payload["reason"] == "product_line"
    assert review.payload["new_lines"] == ["beta"]


def test_without_a_vocabulary_titles_are_not_checked(settings: Any) -> None:
    settings.INGEST_PRODUCT_LINES = ()
    source = SupplierSourceFactory.create(write_enabled=True)
    titled(source, "Alpha lamp", "Beta lamp")
    assert sync.sync_identity(run_for(source), ctx=CTX).reviews == 0
    settings.INGEST_PRODUCT_LINES = LINES
    assert sync.sync_identity(run_for(source), ctx=CTX).reviews == 1


def test_a_copied_page_opens_items_for_both_products() -> None:
    source = SupplierSourceFactory.create(write_enabled=True)
    first = SourceItemFactory.create(
        source=source,
        product=ProductFactory.create(vendor=source.vendor),
        source_url="https://x.example/p/1",
    )
    second = SourceItemFactory.create(
        source=source,
        product=ProductFactory.create(vendor=source.vendor),
        source_url="https://x.example/p/1/",
    )
    result = sync.sync_identity(run_for(source), ctx=CTX, lines=())
    assert result.reviews == 2
    assert {r.item_id for r in identity_items()} == {first.pk, second.pk}
    assert {r.payload["reason"] for r in identity_items()} == {"shared_page"}


def test_a_rerun_does_not_duplicate_even_after_a_decision() -> None:
    source = SupplierSourceFactory.create(write_enabled=True)
    titled(source, "Alpha lamp", "Beta lamp")
    sync.sync_identity(run_for(source), ctx=CTX, lines=LINES)
    assert sync.sync_identity(run_for(source), ctx=CTX, lines=LINES).reviews == 0
    assert identity_items().count() == 1
    identity_items().update(decision="rejected", resolved_at=timezone.now())
    assert sync.sync_identity(run_for(source), ctx=CTX, lines=LINES).reviews == 0
    assert identity_items().count() == 1


def test_a_dry_run_writes_nothing() -> None:
    source = SupplierSourceFactory.create(write_enabled=True)
    titled(source, "Alpha lamp", "Beta lamp")
    result = sync.sync_identity(run_for(source), ctx=CTX, lines=LINES, dry_run=True)
    assert result.reviews == 1
    assert not identity_items().exists()
    flagged = run_for(source, dry_run=True)
    assert sync.sync_identity(flagged, ctx=CTX, lines=LINES).reviews == 1
    assert not identity_items().exists()


def test_the_price_run_opens_them_and_the_daily_report_lists_them(settings: Any) -> None:
    settings.INGEST_PRODUCT_LINES = LINES
    source = SupplierSourceFactory.create(write_enabled=True)
    titled(source, "Alpha lamp", "Beta lamp")
    run = sync.run_sync(source, ImportRun.Kind.PRICE, ctx=CTX, now=timezone.now())
    assert run is not None
    # the blocking item stops the run from succeeding (spec 08): it ends failed, with a reason
    assert run.status == "failed"
    assert identity_items().count() == 1
    report = reports.gather_daily_report(timezone.localdate())
    assert report.opened_by_kind["identity_change"] == 1
    assert [a.kind for a in report.anomalies] == ["identity_change"]
