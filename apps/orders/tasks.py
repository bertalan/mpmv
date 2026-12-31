"""Background jobs of the orders app (ADR-0004, docs/dev/background-jobs.md)."""

import logging

from django.utils import timezone

from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.core.tasks import NO_RETRY, locked, periodic, task

from . import amendments, payment_reminder, quotes

logger = logging.getLogger(__name__)


@periodic("*/5 * * * *")
@locked()
@task("orders.discard_idle_amendment_drafts", retry=NO_RETRY)
def discard_idle_amendment_drafts(timestamp: int) -> None:
    """Every 5 minutes: discard the amendment drafts idle for an hour (ORD.20, spec 07
    Concurrency), so a forgotten draft never blocks its package. Idempotent."""
    done = amendments.discard_idle_drafts()
    logger.info("orders.discard_idle_amendment_drafts: %d discarded", done)


@periodic("*/5 * * * *")
@locked()
@task("orders.send_payment_incomplete_notices", retry=NO_RETRY)
def send_payment_incomplete_notices(timestamp: int) -> None:
    """Every 5 minutes, in the business time zone: queue the one payment-incomplete service
    message (PRM.11) for each `awaiting_payment` order inside its 15 to 60 minute window.
    Idempotent: the outbox key makes a rerun send nothing twice."""
    run = payment_reminder.send_due_reminders()
    logger.info(
        "orders.send_payment_incomplete_notices: %d queued, skipped %s", run.sent, run.skipped
    )


@periodic("7 * * * *")
@locked()
@task("orders.expire_quotes", retry=NO_RETRY)
def expire_quotes(timestamp: int) -> None:
    """Hourly: close the quote requests whose time is over and revoke their links (SHP.9, spec 06
    §Quotes). Idempotent."""
    ctx = AuditContext(actor_label="system:orders.expire_quotes", source=AuditLog.Source.SYSTEM)
    done = quotes.expire_quotes(timezone.now(), ctx=ctx)
    logger.info("orders.expire_quotes: %d changes", len(done.changes))
