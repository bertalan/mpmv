"""FIT.4 5/n: the CSV jobs on the real queue: a dead worker must not wedge other shops."""

import datetime as dt
import uuid
from typing import Any

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.tests.factories import ProductFactory
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.core.tasks import enqueue, get_job, run_worker
from apps.fitment import csv_engine, csv_import, tasks
from apps.fitment.csv_export import level_codes
from apps.fitment.models import FitmentImport, FitmentScheme, StagedFitment
from apps.manager.fitment_shop_views import FitmentImportView
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory

pytestmark = pytest.mark.django_db(transaction=True)

QUEUE_TABLES = (
    "procrastinate_jobs, procrastinate_periodic_defers, procrastinate_events, procrastinate_workers"
)


def _sql(query: str, *params: int) -> None:
    with connection.cursor() as cursor:
        cursor.execute(query, params or None)


@pytest.fixture(autouse=True)
def empty_queue() -> Any:
    _sql(f"TRUNCATE {QUEUE_TABLES} RESTART IDENTITY CASCADE")
    if not FitmentScheme.objects.exists():  # a transactional test starts from flushed tables
        FitmentScheme.objects.create()
    yield
    _sql(f"TRUNCATE {QUEUE_TABLES} RESTART IDENTITY CASCADE")


def _shop() -> tuple[Vendor, User, AuditContext]:
    vendor = VendorFactory.create(status=Vendor.Status.ACTIVE)
    user = VendorMemberFactory.create(vendor=vendor, role="owner").user
    ctx = AuditContext(actor_label="test", source=AuditLog.Source.VENDOR, actor_id=user.pk)
    return vendor, user, ctx


def _receive(vendor: Vendor, ctx: AuditContext) -> uuid.UUID:
    """Store a one-row file (the product fits everything) as the upload does."""
    ProductFactory.create(vendor=vendor, sku="P-1")
    header = csv_engine.header_for(level_codes())
    row = ["P-1", "universal", *[""] * (len(header) - 3), "0"]
    content = f"{';'.join(header)}\n{';'.join(row)}\n".encode()
    batch = csv_import.receive_csv(vendor, content, "replace", ctx=ctx, dry_run=False).batch
    assert batch is not None
    return batch


def _queue(job: Any, vendor: Vendor, batch: uuid.UUID, ctx: AuditContext) -> int:
    """Queue a job exactly as the page does."""
    FitmentImportView()._enqueue(job, vendor, batch, ctx)
    with connection.cursor() as cursor:
        cursor.execute("SELECT max(id) FROM procrastinate_jobs")
        return int(cursor.fetchone()[0])


def _drain() -> None:
    run_worker(wait=False, scheduler=False)


@pytest.mark.parametrize("job", [tasks.check_csv_import, tasks.apply_csv_batch])
def test_a_job_left_doing_by_a_dead_worker_blocks_no_other_shop(job: Any) -> None:
    first, _, first_ctx = _shop()
    dead = _queue(job, first, uuid.uuid4(), first_ctx)
    _sql("UPDATE procrastinate_jobs SET status = 'doing' WHERE id = %s", dead)
    other, _, ctx = _shop()
    batch = _receive(other, ctx)
    if job is tasks.apply_csv_batch:
        csv_import.check_import(other, batch, ctx=ctx, dry_run=False)
    waiting = _queue(job, other, batch, ctx)
    _drain()
    assert get_job(waiting).status == "succeeded"


def test_a_stalled_check_is_marked_failed_and_audited() -> None:
    vendor, _, ctx = _shop()
    stalled = _receive(vendor, ctx)
    other, _, other_ctx = _shop()
    fresh = _receive(other, other_ctx)
    late = _queue(tasks.check_csv_import, vendor, stalled, ctx)
    old = timezone.now() - csv_import.STALLED_AFTER - dt.timedelta(minutes=1)
    FitmentImport.objects.filter(batch=stalled).update(updated_at=old)
    _sql("UPDATE procrastinate_jobs SET status = 'doing' WHERE id = %s", late)
    sweep = enqueue(tasks.fail_stalled_csv_imports, timestamp=0)
    assert sweep is not None
    _drain()
    record = FitmentImport.objects.get(batch=stalled)
    assert record.status == "failed"
    assert not record.content
    assert FitmentImport.objects.get(batch=fresh).status == "queued"
    assert AuditLog.objects.filter(action=csv_import.CSV_CHECK_FAILED).count() == 1
    _sql("UPDATE procrastinate_jobs SET status = 'todo' WHERE id = %s", late)
    _drain()  # the late job finds the import closed and stages nothing
    assert get_job(late).status == "succeeded"
    assert not StagedFitment.objects.filter(batch=stalled).exists()


def test_a_failed_report_leaves_no_staged_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    vendor, _, ctx = _shop()
    batch = _receive(vendor, ctx)

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("no report")

    monkeypatch.setattr(csv_import, "apply_staged", broken)
    job = _queue(tasks.check_csv_import, vendor, batch, ctx)
    _drain()
    assert get_job(job).status == "failed"
    assert FitmentImport.objects.get(batch=batch).status == "failed"
    assert not StagedFitment.objects.filter(batch=batch).exists()


def test_the_upload_reads_only_a_bounded_header(monkeypatch: pytest.MonkeyPatch) -> None:
    vendor, _, ctx = _shop()
    read: list[str] = []
    real = csv_engine.parse_csv

    def spy(text: str, *args: Any, **kwargs: Any) -> Any:
        read.append(text)
        return real(text, *args, **kwargs)

    monkeypatch.setattr(csv_engine, "parse_csv", spy)
    header = ";".join(csv_engine.header_for(level_codes())).encode()
    csv_import.receive_csv(vendor, header + b"\r" + b"x;y\r" * 100_000, "replace", ctx=ctx)
    assert read == [header.decode()]
    csv_import.receive_csv(vendor, b"x" * 1_000_000, "replace", ctx=ctx)
    assert len(read[-1]) <= csv_import.HEADER_BYTES


def test_a_later_run_does_not_load_the_stored_file() -> None:
    vendor, _, ctx = _shop()
    batch = _receive(vendor, ctx)
    csv_import.check_import(vendor, batch, ctx=ctx, dry_run=False)
    with CaptureQueriesContext(connection) as queries:
        csv_import.check_import(vendor, batch, ctx=ctx, dry_run=False)
    selects = [q["sql"] for q in queries if "fitment_fitmentimport" in q["sql"]]
    assert selects
    assert not any('"content"' in sql and "FOR UPDATE" not in sql for sql in selects)
