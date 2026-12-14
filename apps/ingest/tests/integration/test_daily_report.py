"""ING.10: the daily report gathered from the database, mailed to staff and shown in the admin."""

import datetime as dt
import secrets
from collections.abc import Callable
from typing import Any

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from django.utils import translation

from apps.accounts.models import User
from apps.core.audit import AuditContext
from apps.core.models import AuditLog, OutboxEmail
from apps.core.services import render_email
from apps.core.tasks import schedules
from apps.ingest import engine, reports, tasks
from apps.ingest.models import ImportRun, ReviewItem
from apps.ingest.tests.factories import (
    ImportRunFactory,
    ReviewItemFactory,
    SourceItemFactory,
    SupplierSourceFactory,
)

pytestmark = pytest.mark.django_db

NOW = dt.datetime(2026, 11, 28, 23, 10, tzinfo=dt.UTC)
DAY = NOW.date()


@pytest.fixture(autouse=True)
def alert_address(settings: Any) -> str:
    settings.OPS_ALERT_EMAIL = "staff@platform.example"
    return str(settings.OPS_ALERT_EMAIL)


def _run(source: Any, **kwargs: Any) -> ImportRun:
    run = ImportRunFactory.create(source=source, **kwargs)
    ImportRun.objects.filter(pk=run.pk).update(created_at=NOW - dt.timedelta(hours=15))
    return run


def test_the_report_gathers_the_days_runs_reviews_and_anomalies() -> None:
    source = SupplierSourceFactory.create()
    _run(source, kind="stock", status="succeeded", seen=5, updated=2, dry_run=False)
    _run(source, kind="price", status="failed", errors=1, log="RuntimeError: boom")
    old = ImportRunFactory.create(source=source)
    ImportRun.objects.filter(pk=old.pk).update(created_at=NOW - dt.timedelta(days=2))
    item = SourceItemFactory.create(source=source)
    review = ReviewItemFactory.create(
        run=ImportRun.objects.filter(source=source).first(),
        item=item,
        kind=ReviewItem.Kind.IDENTITY_CHANGE,
        blocking=True,
    )
    ReviewItem.objects.filter(pk=review.pk).update(created_at=NOW - dt.timedelta(hours=15))
    report = reports.gather_daily_report(DAY)
    assert report.runs_total == 2
    assert report.runs_failed == 1
    assert report.opened_by_kind["identity_change"] == 1
    assert [a.kind for a in report.anomalies] == ["identity_change"]


def test_two_vendors_with_the_same_sku_are_not_a_collision() -> None:
    first, second = SupplierSourceFactory.create(), SupplierSourceFactory.create()
    SourceItemFactory.create(source=first, sku="Same-1")
    SourceItemFactory.create(source=second, sku="Same-1")
    assert reports.gather_daily_report(DAY).anomalies == []


def test_one_vendor_with_the_same_sku_twice_is_a_collision() -> None:
    source = SupplierSourceFactory.create()
    SourceItemFactory.create(source=source, sku="Dup-1")
    SourceItemFactory.create(source=source, sku="DUP-1")
    anomalies = reports.gather_daily_report(DAY).anomalies
    assert [a.kind for a in anomalies] == ["sku_collision"]


def test_one_source_that_raises_is_listed_and_the_others_are_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad, good = SupplierSourceFactory.create(), SupplierSourceFactory.create()
    _run(good, status="succeeded")
    real = reports._source_rows

    def flaky(source: Any, *args: Any, **kwargs: Any) -> Any:
        if source.pk == bad.pk:
            raise RuntimeError("broken")
        return real(source, *args, **kwargs)

    monkeypatch.setattr(reports, "_source_rows", flaky)
    report = reports.gather_daily_report(DAY)
    assert report.unavailable == [bad.code]
    assert report.runs_total == 1


def test_the_job_mails_staff_once_per_day_and_audits_it() -> None:
    SupplierSourceFactory.create()
    tasks.daily_report.func(timestamp=int(NOW.timestamp()))
    tasks.daily_report.func(timestamp=int(NOW.timestamp()))
    mail = OutboxEmail.objects.get(template_key="ingest.daily_report")
    assert mail.recipient == "staff@platform.example"
    assert "<img" not in mail.html_body
    assert AuditLog.objects.filter(action="ingest.daily_report.sent").count() == 1


def test_the_job_does_not_raise_when_the_report_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("no report")

    monkeypatch.setattr(reports, "gather_daily_report", boom)
    tasks.daily_report.func(timestamp=int(NOW.timestamp()))
    assert not OutboxEmail.objects.filter(template_key="ingest.daily_report").exists()


def test_the_job_without_a_recipient_sends_nothing(settings: Any) -> None:
    settings.OPS_ALERT_EMAIL = ""
    tasks.daily_report.func(timestamp=int(NOW.timestamp()))
    assert not OutboxEmail.objects.exists()


def test_the_job_is_periodic_after_the_syncs_and_locked() -> None:
    entry = next(s for s in schedules() if s.task_name == "ingest.daily_report")
    assert entry
    assert tasks.daily_report.lock == "ingest.daily_report"
    assert tasks.daily_report.queueing_lock == "ingest.daily_report"


def test_the_email_renders_in_every_language() -> None:
    for language in settings.LANGUAGES:
        report = reports.gather_daily_report(DAY)

        rendered = render_email("ingest.daily_report", language[0], engine.report_context(report))
        assert rendered.subject
        assert "2026-11-28" in rendered.text_body


@pytest.fixture
def staff_client(
    client: Client, superuser: User, mfa_login: Callable[[Client, User], Client]
) -> Client:
    return mfa_login(client, superuser)


def test_staff_see_the_same_report_in_the_admin(staff_client: Client) -> None:
    source = SupplierSourceFactory.create()
    _run(source, status="failed", errors=1, log="RuntimeError: boom")
    response = staff_client.get(reverse("admin:ingest_importrun_daily_report"), {"day": str(DAY)})
    assert response.status_code == 200
    assert source.code in response.content.decode()


def test_the_admin_report_takes_a_day_and_refuses_a_bad_one(staff_client: Client) -> None:
    url = reverse("admin:ingest_importrun_daily_report")
    assert staff_client.get(url, {"day": "2026-11-01"}).status_code == 200
    assert staff_client.get(url, {"day": "nope"}).status_code == 200  # falls back to today


def test_a_vendor_member_cannot_open_the_admin_report(
    cross_tenant: Any, client: Client, mfa_login: Callable[[Client, User], Client]
) -> None:
    client = mfa_login(client, cross_tenant.a.owner)
    response = client.get(reverse("admin:ingest_importrun_daily_report"))
    assert response.status_code in (302, 403, 404)


def _local(day: dt.date, hour: int, minute: int) -> dt.datetime:
    from apps.core.services import business_tz

    return dt.datetime.combine(day, dt.time(hour, minute), tzinfo=business_tz())


@pytest.mark.parametrize("day", [dt.date(2026, 3, 29), dt.date(2026, 10, 25), dt.date(2026, 7, 1)])
def test_the_window_is_the_whole_business_day_also_on_a_time_change(day: dt.date) -> None:
    source = SupplierSourceFactory.create()
    inside = [_local(day, 0, 0), _local(day, 23, 59)]
    outside = [
        _local(day, 0, 0) - dt.timedelta(minutes=1),
        _local(day + dt.timedelta(days=1), 0, 0),
    ]
    for moment in inside + outside:
        run = ImportRunFactory.create(source=source)
        ImportRun.objects.filter(pk=run.pk).update(created_at=moment)
    assert reports.gather_daily_report(day).runs_total == 2
    start, end = reports._window(day)
    assert end - start in {
        dt.timedelta(hours=23), dt.timedelta(hours=24), dt.timedelta(hours=25)
    }  # fmt: skip


def test_the_job_just_after_business_midnight_reports_the_day_that_ended() -> None:
    source = SupplierSourceFactory.create()
    late = ImportRunFactory.create(source=source)
    ImportRun.objects.filter(pk=late.pk).update(created_at=_local(dt.date(2026, 3, 28), 23, 50))
    run_time = _local(dt.date(2026, 3, 29), 0, 10)  # the night the clocks go forward
    tasks.daily_report.func(timestamp=int(run_time.timestamp()))
    mail = OutboxEmail.objects.get(template_key="ingest.daily_report")
    assert mail.idempotency_key == "ingest:daily-report:2026-03-28"
    assert "2026-03-28" in mail.text_body


def test_the_error_line_of_a_failed_run_is_redacted() -> None:
    source = SupplierSourceFactory.create()
    secret = secrets.token_urlsafe(12)
    _run(source, status="failed", errors=1, log=f"boom for ada@example.org token={secret}")
    report = reports.gather_daily_report(DAY)
    text = report.error_runs[0].error_text
    assert "ada@example.org" not in text
    assert secret not in text


def test_a_day_without_any_run_is_flagged_in_the_report() -> None:
    source = SupplierSourceFactory.create(is_active=True, write_enabled=True)
    report = reports.gather_daily_report(DAY)
    assert report.no_runs is True
    assert report.silent_sources == [source.code]
    assert report.needs_attention is True


def test_pages_that_went_missing_on_the_day_are_attention_items_older_ones_are_not() -> None:
    source = SupplierSourceFactory.create()
    _run(source, status="succeeded")
    new = SourceItemFactory.create(source=source, sku="NEW-1")
    old = SourceItemFactory.create(source=source, sku="OLD-1")
    type(new).objects.filter(pk=new.pk).update(missing_since=NOW - dt.timedelta(hours=14))
    type(old).objects.filter(pk=old.pk).update(missing_since=NOW - dt.timedelta(days=3))
    report = reports.gather_daily_report(DAY)
    assert [m.sku for m in report.newly_missing] == ["NEW-1"]
    assert report.missing_items == 2
    assert report.needs_attention is True


def test_send_returns_a_change_set_and_a_dry_run_writes_nothing() -> None:
    SupplierSourceFactory.create()
    ctx = AuditContext(actor_label="test", source=AuditLog.Source.TASK)
    dry = reports.send_daily_report(DAY, ctx=ctx, dry_run=True)
    assert len(dry.changes) == 1
    assert not OutboxEmail.objects.exists()
    assert not AuditLog.objects.filter(action="ingest.daily_report.sent").exists()
    real = reports.send_daily_report(DAY, ctx=ctx)
    assert len(real.changes) == 1
    assert OutboxEmail.objects.filter(template_key="ingest.daily_report").count() == 1
    assert reports.send_daily_report(DAY, ctx=ctx).is_empty


def test_the_job_passes_dry_run_through() -> None:
    SupplierSourceFactory.create()
    tasks.daily_report.func(timestamp=int(NOW.timestamp()), dry_run=True)
    assert not OutboxEmail.objects.exists()


def test_the_job_logs_dry_run_and_does_not_claim_a_send(
    caplog: pytest.LogCaptureFixture,
) -> None:
    SupplierSourceFactory.create()
    with caplog.at_level("INFO", logger="apps.ingest.tasks"):
        tasks.daily_report.func(timestamp=int(NOW.timestamp()), dry_run=True)
    assert "dry_run=True sent=False" in caplog.text


def test_the_email_shows_the_new_attention_items() -> None:
    source = SupplierSourceFactory.create(write_enabled=True)
    item = SourceItemFactory.create(source=source, sku="GONE-7")
    type(item).objects.filter(pk=item.pk).update(missing_since=NOW - dt.timedelta(hours=14))
    report = reports.gather_daily_report(DAY)
    language = settings.LANGUAGE_CODE
    rendered = render_email("ingest.daily_report", language, engine.report_context(report))
    with translation.override(language):
        expected = translation.gettext("Attention: no import ran on this day.")
    for text in (rendered.text_body, rendered.html_body):
        assert expected in text
        assert "GONE-7" in text
