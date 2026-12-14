"""The payment-incomplete service message (PRM.11), queued through the ARC.16 outbox.

One email per order, to the customer who submitted it, 15 to 60 minutes after a failed or
abandoned payment (`payment_reminder_engine`, decision L-1). It is a service message: no consent
is asked, and it holds no coupon, no promotion and no other product. A cart with no order is a
marketing matter (PRM.10) and never comes here. The idempotency key makes a second run, a retried
job or two workers send it once.
"""

import dataclasses
import datetime as dt
from typing import Any

from django.conf import settings
from django.db.models import Max
from django.urls import reverse
from django.utils import formats, timezone, translation

from apps.core.models import AuditLog, OutboxEmail
from apps.core.services import email_language

from . import payment_reminder_engine as rules
from .models import Order, PrivacyStatus, StockReservation
from .notifications import enqueue_email
from .services import payment_order_ref
from .tz import business_tz

PAYMENT_INCOMPLETE = "orders.payment_incomplete"
PAYMENT_FAILED_ACTION = "orders.payment_failed"
#: Orders older than this can never be inside the window (the window is a subset of it).
_LOOKBACK = dt.timedelta(hours=24)


def idempotency_key(order: Order) -> str:
    return f"order:{order.public_id}:payment-incomplete"


@dataclasses.dataclass(frozen=True)
class Run:
    """What one pass did: orders sent and the reason for every other order looked at."""

    sent: int
    skipped: dict[str, int]


def _candidate(order: Order) -> rules.Candidate:
    failed_at = (
        AuditLog.objects.filter(action=PAYMENT_FAILED_ACTION, target_key=payment_order_ref(order))
        .order_by("-created_at")
        .values_list("created_at", flat=True)
        .first()
    )
    deadline = StockReservation.objects.filter(order=order).aggregate(m=Max("expires_at"))["m"]
    return rules.Candidate(
        state=order.state,
        paid_at=order.paid_at,
        privacy_status=order.privacy_status,
        email=order.email,
        created_at=order.created_at,
        failed_at=failed_at,
        deadline=deadline,
        already_sent=OutboxEmail.objects.filter(idempotency_key=idempotency_key(order)).exists(),
    )


def retry_url(order: Order) -> str:
    """The order page in the customer's area, where the open payment is shown."""
    return str(settings.SITE_BASE_URL).rstrip("/") + reverse(
        "customer_order", args=[order.public_id]
    )


def _deadline_text(deadline: dt.datetime, language: str) -> str:
    with translation.override(email_language(language)):
        tz = business_tz(deadline)
        local = timezone.localtime(deadline, tz)
        return f"{formats.date_format(local, 'DATETIME_FORMAT')} ({local.tzname()})"


def _queue(order: Order, deadline: dt.datetime) -> None:
    context: dict[str, Any] = {
        "order_number": order.number,
        "customer_name": order.customer_name,
        "deadline": _deadline_text(deadline, order.language),
        "retry_url": retry_url(order),
    }
    enqueue_email(
        recipient=order.email,
        template_key=PAYMENT_INCOMPLETE,
        language=order.language,
        idempotency_key=idempotency_key(order),
        order_ref=order.public_id,
        context=context,
    )


def send_due_reminders(*, now: dt.datetime | None = None, dry_run: bool = False) -> Run:
    """Look at the `awaiting_payment` orders of the last 24 hours and queue the notice for each
    one the rules allow. With `dry_run` nothing is queued; `sent` counts what would go."""
    now = now or timezone.now()
    orders = Order.objects.filter(
        state="awaiting_payment",
        paid_at__isnull=True,
        privacy_status=PrivacyStatus.ACTIVE,
        created_at__gte=now - _LOOKBACK,
        created_at__lte=now - rules.MIN_DELAY,
    ).order_by("id")
    sent = 0
    skipped: dict[str, int] = {}
    for order in orders:
        candidate = _candidate(order)
        verdict = rules.decide(candidate, now)
        if verdict is not rules.Verdict.SEND:
            skipped[verdict.value] = skipped.get(verdict.value, 0) + 1
            continue
        if not dry_run and candidate.deadline is not None:  # SEND implies a deadline
            _queue(order, candidate.deadline)
        sent += 1
    return Run(sent=sent, skipped=skipped)
