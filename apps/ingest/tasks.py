"""Background jobs of the ingest app (ADR-0004, docs/dev/background-jobs.md)."""

import datetime as dt
import logging
from typing import Any

from django.utils import timezone

from apps.core.alerts import raise_alert
from apps.core.audit import AuditContext
from apps.core.models import AuditLog, ImageLicence
from apps.core.opschecks import Alert
from apps.core.services import business_tz
from apps.core.tasks import NO_RETRY, PermanentJobError, locked, periodic, retry_policy, task

from . import engine, image_job, reports, services, sync
from .models import ImportRun, SupplierSource

logger = logging.getLogger(__name__)


def _run_all(kind: str) -> tuple[int, int]:
    """Sync every active source, one at a time; returns (sources run, sources that failed).
    `run_sync` already closes its run as failed and never raises; the guard here is the second
    line, so that nothing one source does can stop the sources after it."""
    ctx = AuditContext(actor_label=f"system:ingest-{kind}", source=AuditLog.Source.TASK)
    now = timezone.now()
    sources = SupplierSource.objects.filter(is_active=True).select_related("vendor").order_by("pk")
    count = failed = 0
    for source in sources:
        count += 1
        try:
            run = sync.run_sync(source, kind, ctx=ctx, now=now)
        except Exception:
            logger.exception("ingest.%s_sync: source %s raised", kind, source.code)
            failed += 1
            continue
        if run is None or run.status != ImportRun.Status.SUCCEEDED:
            failed += 1
    return count, failed


def _report(job: str, kind: str) -> None:
    count, failed = _run_all(kind)
    logger.info("ingest.%s ran %d source(s), %d failed", job, count, failed)


@periodic("30 8 * * *")
@locked()
@task("ingest.stock_sync", retry=NO_RETRY)
def stock_sync(timestamp: int) -> None:  # `timestamp` is required by the scheduler
    """Every morning, after the scrape: apply each active source's supplier stock (ING.8).

    Spec 08 puts the scrape at about 06:20 UTC and this sync at 07:30 UTC. The schedule is read in
    Rome time, so 08:30 is 07:30 UTC in winter and 06:30 UTC in summer: after the scrape either way.
    There is no `ingest.scrape` job yet; when it exists this should follow its completion.

    A source writes only with its per-source write flag, otherwise the run is a dry run. A 404
    sets stock to 0, stale data opens a review item and is never applied. Never raises: a source
    that fails ends its own run as failed and the next source goes on."""
    _report("stock_sync", ImportRun.Kind.STOCK)


@periodic("0 9 * * *")
@locked()
@task("ingest.price_sync", retry=NO_RETRY)
def price_sync(timestamp: int) -> None:  # `timestamp` is required by the scheduler
    """Every morning, half an hour after the stock sync: apply each active source's supplier prices
    as net prices (ING.8).

    A change above 15 percent, a sale and stale data open a review item and write nothing; a
    source writes only with its per-source write flag, otherwise the run is a dry run."""
    _report("price_sync", ImportRun.Kind.PRICE)


@task("ingest.images", pass_context=True)
def images(
    context: Any = None,
    *,
    run_id: int,
    batch: list[dict[str, Any]],
    licence_code: str | None = None,
) -> None:
    """Import the photos of a batch of products for one queued `images` run (ING.6).

    `batch` is a list of `{"product_id", "images": [{"ref", "title"}], "full"}`; a `full` entry
    also retires the product's source photos that are no longer offered. Photo bytes come from the
    fetcher that server code picks (`image_job.get_fetcher`, never a job argument); it goes through
    the SSRF-guarded client. A finished run is left as it is (a redelivered job does
    nothing); a run left half done by a failed attempt resumes after its last finished product.
    A batch that cannot be decoded, a run that is not an images run and a missing fetcher fail
    the run and the job at once (`PermanentJobError`); any other failure is retried by the
    default policy. When the last retry fails too, the run is closed `failed` (an audit row from
    the status change) and one alert is raised, so it never stays `running` for good."""
    ctx = AuditContext(actor_label="system:ingest-images", source=AuditLog.Source.TASK)
    run = ImportRun.objects.select_related("source__vendor").filter(pk=run_id).first()
    if run is None or run.kind != ImportRun.Kind.IMAGES:
        raise PermanentJobError(f"run {run_id} is not an images run")
    if engine.is_terminal_run(run.status):
        logger.info("ingest.images: run %s is already %s, nothing to do", run_id, run.status)
        return
    try:
        if run.status == ImportRun.Status.QUEUED:
            services.transition_run(run, engine.RUNNING, ctx=ctx)
        entries = image_job.decode_batch(batch)
        licence = ImageLicence.objects.filter(code=licence_code).first() if licence_code else None
        totals = image_job.import_batch(
            run,
            entries,
            fetcher=image_job.get_fetcher(),
            licence=licence,
            ctx=ctx,
        )
        run.refresh_from_db()
        services.transition_run(
            run, engine.SUCCEEDED, ctx=ctx, counters=totals.counters, log=totals.log(run.dry_run)
        )
    except (image_job.UndecodableBatch, image_job.FetcherUnavailable) as error:
        run.refresh_from_db()
        services.transition_run(
            run,
            engine.FAILED,
            ctx=ctx,
            counters={"errors": run.errors + 1},
            log=f"{image_job.progress_log(run)}\n{error}".strip(),
        )
        raise PermanentJobError(str(error)) from error
    except Exception as error:
        attempts = int(context.job.attempts) if context is not None else 0
        if retry_policy(images).delay_after(attempts) is None:  # no retry left
            _fail_for_good(run, error, ctx)
        raise


def _fail_for_good(run: ImportRun, error: Exception, ctx: AuditContext) -> None:
    """The last retry failed: close the run as failed and alert once (never raises)."""
    try:
        run.refresh_from_db()
        message = (
            f"{image_job.progress_log(run)}\nfailed after the last retry: {type(error).__name__}"
        )
        if (
            run.status == ImportRun.Status.QUEUED
        ):  # queued -> failed is not allowed: go through running
            try:
                services.transition_run(run, engine.RUNNING, ctx=ctx)
            except Exception:  # e.g. writes switched off: the run can only be cancelled
                services.transition_run(run, engine.CANCELLED, ctx=ctx, log=message.strip())
                run.refresh_from_db()
        if not engine.is_terminal_run(run.status):
            services.transition_run(
                run,
                engine.FAILED,
                ctx=ctx,
                counters={"errors": run.errors + 1},
                log=message.strip(),
            )
    except Exception:  # the original error must reach the queue
        logger.exception("ingest.images: run %s could not be closed as failed", run.pk)
    raise_alert(
        Alert(
            key="ingest.images.failed",
            summary="An image import run failed after its last retry.",
            details={"run": str(run.public_id), "error": type(error).__name__},
        ),
        exc=error,
        dedup=str(run.pk),
    )


@periodic("10 0 * * *")
@locked()
@task("ingest.daily_report", retry=NO_RETRY)
def daily_report(timestamp: int, dry_run: bool = False) -> None:  # `timestamp`: scheduled time
    """Every night: email staff the report of the previous business day, whole (ING.10).

    It runs just after business midnight (Rome time, which follows the daylight saving changes)
    and covers the day that just ended from its first to its last minute, a 23 or 25 hour day on
    a time change. Never raises; a second run for the same day sends nothing. With `dry_run` the
    report is built and the email rendered, and nothing is stored or sent."""
    local = dt.datetime.fromtimestamp(timestamp, tz=business_tz())
    day = local.date() - dt.timedelta(days=1)
    ctx = AuditContext(actor_label="system:ingest-daily-report", source=AuditLog.Source.TASK)
    try:
        sent = not reports.send_daily_report(day, ctx=ctx, dry_run=dry_run).is_empty
    except Exception:
        logger.exception("ingest.daily_report for %s failed", day)
        return
    logger.info(
        "ingest.daily_report for %s: dry_run=%s sent=%s", day, dry_run, sent and not dry_run
    )


@periodic("*/15 * * * *")
@locked()
@task("ingest.publish_ready_drafts", retry=NO_RETRY)
def publish_ready_drafts(timestamp: int) -> None:  # `timestamp` is required by the scheduler
    """Every 15 minutes: publish the ready drafts of the sources that allow writes (ING.7).

    Never raises: a draft that fails is logged and moved to `needs_review` by the service, the
    others go on, and a failure of the selection itself is logged and retried on the next tick
    (retries: none)."""
    ctx = AuditContext(actor_label="system:ingest-publish", source=AuditLog.Source.TASK)
    try:
        report = services.publish_ready_drafts(ctx=ctx, dry_run=False)
    except Exception:
        logger.exception("ingest.publish_ready_drafts: the run failed")
        return
    for sku, reason in report.skipped.items():
        logger.warning("ingest.publish_ready_drafts: draft %s not published: %s", sku, reason)
    logger.info(
        "ingest.publish_ready_drafts: %d published, %d skipped, %d failed",
        len(report.published),
        len(report.skipped),
        len(report.failed),
    )
