"""Background jobs of the fitment app (ADR-0004, docs/dev/background-jobs.md)."""

import logging
import uuid

from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.core.tasks import NO_RETRY, locked, periodic, task
from apps.vendors.models import Vendor

from . import csv_import, garage_cleanup

logger = logging.getLogger(__name__)


@periodic("20 4 * * *")
@locked()
@task("fitment.cleanup_inactive_garage_profiles", retry=NO_RETRY)
def cleanup_inactive_garage_profiles(timestamp: int) -> None:
    """Every night: email the customers whose garage profiles near 24 months without use, and
    delete the profiles whose limit and 30-day notice period have both passed (spec 17 §17.4.5)."""
    ctx = AuditContext(actor_label="system:garage-cleanup", source=AuditLog.Source.TASK)
    changes = garage_cleanup.run_inactivity_cleanup(ctx=ctx)
    logger.info("fitment.cleanup_inactive_garage_profiles made %d change(s)", len(changes.changes))


def _vendor_context(
    vendor_public_id: str, actor_id: int, actor_label: str
) -> tuple[Vendor, AuditContext]:
    vendor = Vendor.objects.get(public_id=vendor_public_id)
    ctx = AuditContext(actor_label=actor_label, source=AuditLog.Source.VENDOR, actor_id=actor_id)
    return vendor, ctx


@periodic("*/10 * * * *")
@task("fitment.fail_stalled_csv_imports", retry=NO_RETRY)
def fail_stalled_csv_imports(timestamp: int) -> None:
    """Mark failed the CSV checks a killed worker left unfinished (FIT.4), so shops can retry.

    No run lock either, for the same reason: the next tick must run."""
    ctx = AuditContext(actor_label="system:csv-import-sweep", source=AuditLog.Source.TASK)
    changes = csv_import.fail_stalled_imports(ctx=ctx, dry_run=False)
    logger.info("fitment.fail_stalled_csv_imports closed %d check(s)", len(changes.changes))


@task("fitment.check_csv_import", retry=NO_RETRY)
def check_csv_import(vendor_public_id: str, batch: str, actor_id: int, actor_label: str) -> None:
    """Stage an uploaded fitment CSV and write its dry-run report (FIT.4).

    No run lock: a killed worker leaves its job `doing`, and a lock would then hold back every
    shop's check for good. The queueing lock is per batch, given by the caller.
    """
    vendor, ctx = _vendor_context(vendor_public_id, actor_id, actor_label)
    try:
        csv_import.check_import(vendor, uuid.UUID(batch), ctx=ctx, dry_run=False)
    except Exception:
        csv_import.fail_import(vendor, uuid.UUID(batch), ctx=ctx, dry_run=False)
        raise


@task("fitment.apply_csv_batch", retry=NO_RETRY)
def apply_csv_batch(vendor_public_id: str, batch: str, actor_id: int, actor_label: str) -> None:
    """Apply a staged fitment CSV in the background (FIT.4): a large file does not hold a request.

    The actor is checked again at run time, so a member removed in the meantime writes nothing.
    The outcome is on the staged rows (`csv_import.batch_summary`) and in the audit trail.
    """
    vendor, ctx = _vendor_context(vendor_public_id, actor_id, actor_label)
    report = csv_import.apply_staged(vendor, uuid.UUID(batch), ctx=ctx, dry_run=False)
    logger.info(
        "fitment.apply_csv_batch applied %d product(s), skipped %d",
        report.applied,
        len(report.skipped),
    )
