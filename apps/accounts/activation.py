"""Account activation and service messages (CORE.19, spec 02 "Account activation").

Migrated and imported accounts have no usable password. A batch collects them; the batch sends
one message each, at most `settings.ACTIVATION_RATE_PER_HOUR` an hour over every batch:

- an account that reaches a management area (vendor members and other MFA-bound accounts) gets a
  CORE.15 password-set link, and a reminder after `reminder_after_days` while it has not set one;
- every other account (a migrated customer, D-16 amended, L-11) gets one informative service
  email with no link and no promotional content. Its link comes only on demand, from the
  self-service path (a later slice).

Mail goes through the ARC.16 outbox, links are built on `SITE_BASE_URL`, nothing is sent from a
batch the platform owner has not approved (a batch of at most `ACTIVATION_SUPPORT_LIMIT`
recipients is approved when prepared, once Support has passed an MFA step-up). Every mutating
function accepts `dry_run` and returns a `ChangeSet`; the audit entries name accounts by public
id, never by address.
"""

import datetime as dt
from collections.abc import Iterable
from typing import Any

from django.conf import settings
from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.core.audit import AuditContext, record
from apps.core.changeset import ChangeSet
from apps.core.services import enqueue_email, is_platform_owner, run_mutation

from .models import ActivationBatch, ActivationRecipient, User
from .services import (
    ActionPurpose,
    mfa_required,
    register_action_purpose,
    send_action_link_email,
)

BATCH_PREPARED = "accounts.activation.prepared"
BATCH_APPROVED = "accounts.activation.approved"
MESSAGE_SENT = "accounts.activation.sent"
BATCH_MODEL = "accounts.activationbatch"
RECIPIENT_MODEL = "accounts.activationrecipient"

SECTION = "platform.activation"
PURPOSE = "accounts.activation"
LINK_VERSION = "1"  # the object has no version of its own; setting a password revokes the link
LINK_TEMPLATE = "accounts.activation_link"
NOTICE_TEMPLATE = "accounts.service_notice"
# Service messages only: no template key outside this list can be sent from a batch, and no
# newsletter or promotion type exists (spec 02).
TEMPLATES = (LINK_TEMPLATE, NOTICE_TEMPLATE)
THROTTLE_WINDOW = dt.timedelta(hours=1)
SUPPORT_WINDOW = dt.timedelta(hours=24)
LABEL_MAX = 120
_LOCK_KEY = 0x434F5245_19  # advisory lock: one sender at a time keeps the hourly count exact


class ActivationRefused(Exception):
    """The request breaks a rule (a step-up is missing, the batch is not approved, ...)."""


def _eligible(user: User) -> bool:
    """An active, non-privileged account still without a usable password."""
    return (
        user.is_active
        and not user.is_staff
        and not user.is_superuser
        and not user.has_usable_password()
    )


def _version_of(object_key: str) -> str | None:
    user = User.objects.filter(public_id=object_key).first()
    return LINK_VERSION if user is not None and _eligible(user) else None


def register_activation_purpose() -> None:
    register_action_purpose(
        ActionPurpose(
            name=PURPOSE,
            version_of=_version_of,
            url_of=lambda object_key: "/account/password/set/",  # the page: a later slice
        )
    )


def _check_section(actor: User) -> None:
    if not import_string(settings.PLATFORM_SECTION_CHECK)(actor, SECTION, write=True):
        raise PermissionDenied("not allowed to send account activation messages")


def kind_for(user: User) -> str:
    """`link` for an account that reaches a management area, else `notice` (no link)."""
    if mfa_required(user):
        return ActivationRecipient.Kind.LINK
    return ActivationRecipient.Kind.NOTICE


def select_users(
    *,
    never_logged_in: bool = False,
    only: Iterable[User] | None = None,
) -> list[User]:
    """The accounts a batch may take: eligible ones, optionally never signed in, oldest first."""
    users = User.objects.filter(
        is_active=True,
        is_staff=False,
        is_superuser=False,
        password__startswith=UNUSABLE_PASSWORD_PREFIX,
    )
    if never_logged_in:
        users = users.filter(last_login__isnull=True)
    if only is not None:
        users = users.filter(pk__in=[u.pk for u in only])
    return [u for u in users.order_by("date_joined", "id") if _eligible(u)]


def _recent_support_recipients(actor: User, now: dt.datetime) -> int:
    return ActivationRecipient.objects.filter(
        batch__created_by=actor,
        batch__status=ActivationBatch.Status.APPROVED,
        batch__approved_by__isnull=True,  # approved on preparation, not by the owner
        created_at__gt=now - SUPPORT_WINDOW,
    ).count()


def prepare_batch(
    users: Iterable[User],
    *,
    actor: User,
    ctx: AuditContext,
    label: str = "",
    step_up_verified: bool = False,
    reminder_after_days: int = 7,
    now: dt.datetime | None = None,
    dry_run: bool = False,
) -> tuple[ActivationBatch, ChangeSet]:
    """Create a batch of the eligible accounts in `users`; the rest are left out.

    Needs the `platform.activation` write section. Within `ACTIVATION_SUPPORT_LIMIT` recipients
    (counting what the same actor prepared in the last 24 hours, so a big batch cannot be cut
    in small ones) the batch is approved at once, and then the actor must have passed an MFA
    step-up (`step_up_verified`). A bigger batch waits for `approve_batch`. The returned batch is
    unsaved on a dry run.
    """
    _check_section(actor)
    now = now or timezone.now()
    eligible = {u.pk: u for u in users if _eligible(u)}.values()
    if not eligible:
        raise ActivationRefused("no eligible account in the selection")
    small = (
        len(eligible) + _recent_support_recipients(actor, now) <= settings.ACTIVATION_SUPPORT_LIMIT
    )
    if small and not step_up_verified:
        raise ActivationRefused("an MFA step-up is needed to send to up to 20 accounts")
    batch = ActivationBatch(
        label=label[:LABEL_MAX],
        status=ActivationBatch.Status.APPROVED
        if small
        else ActivationBatch.Status.PENDING_APPROVAL,
        reminder_after_days=reminder_after_days,
        created_by=actor,
    )
    rows = [ActivationRecipient(batch=batch, user=u, kind=kind_for(u)) for u in eligible]
    changes = ChangeSet()
    changes.create(
        BATCH_MODEL,
        str(batch.public_id),
        {
            "status": batch.status,
            "recipients": len(rows),
            "links": sum(r.kind == ActivationRecipient.Kind.LINK for r in rows),
            "notices": sum(r.kind == ActivationRecipient.Kind.NOTICE for r in rows),
        },
    )

    def apply() -> None:
        batch.save()
        ActivationRecipient.objects.bulk_create(rows)

    run_mutation(changes, apply, ctx=ctx, action=BATCH_PREPARED, dry_run=dry_run)
    return batch, changes


def approve_batch(
    batch: ActivationBatch,
    *,
    approver: User,
    ctx: AuditContext,
    step_up_verified: bool = False,
    now: dt.datetime | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """The platform owner approves a batch waiting for it, after an MFA step-up.

    The preview, the test send and the recipient count are what the owner decides on (the
    Manager page, a later slice, shows them); this service checks who may approve.
    """
    if not is_platform_owner(approver):
        raise PermissionDenied("only the platform owner approves a batch")
    if not step_up_verified:
        raise ActivationRefused("an MFA step-up is needed to approve a batch")
    if batch.status != ActivationBatch.Status.PENDING_APPROVAL:
        raise ActivationRefused("the batch is not waiting for approval")
    now = now or timezone.now()
    changes = ChangeSet()
    changes.update(
        BATCH_MODEL,
        str(batch.public_id),
        {"status": batch.status},
        {"status": ActivationBatch.Status.APPROVED},
    )

    def apply() -> None:
        batch.status = ActivationBatch.Status.APPROVED
        batch.approved_by = approver
        batch.approved_at = now
        batch.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])

    return run_mutation(changes, apply, ctx=ctx, action=BATCH_APPROVED, dry_run=dry_run)


def sent_in_window(now: dt.datetime) -> int:
    """Messages (first sends and reminders, every batch) queued in the last hour."""
    since = now - THROTTLE_WINDOW
    return (
        ActivationRecipient.objects.filter(sent_at__gt=since).count()
        + ActivationRecipient.objects.filter(reminder_sent_at__gt=since).count()
    )


def _due(batch_qs: Any, now: dt.datetime) -> list[tuple[ActivationRecipient, bool]]:
    """Recipients to message now: first sends, then reminders, oldest first."""
    first = list(
        ActivationRecipient.objects.filter(
            batch__in=batch_qs, status=ActivationRecipient.Status.PENDING
        )
        .select_related("user", "batch")
        .order_by("created_at", "id")
    )
    reminders = [
        r
        for r in ActivationRecipient.objects.filter(
            batch__in=batch_qs,
            kind=ActivationRecipient.Kind.LINK,
            status=ActivationRecipient.Status.SENT,
            reminder_sent_at__isnull=True,
        )
        .select_related("user", "batch")
        .order_by("sent_at", "id")
        if r.sent_at and r.sent_at <= now - dt.timedelta(days=r.batch.reminder_after_days)
    ]
    return [(r, False) for r in first] + [(r, True) for r in reminders]


def send_due(
    *,
    ctx: AuditContext,
    now: dt.datetime | None = None,
    limit: int | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Queue the messages of every approved batch that are due, within the hourly rate.

    The rate (`limit`, default `settings.ACTIVATION_RATE_PER_HOUR`) counts what was queued in the
    last hour by every batch, so calling this often sends no faster. A recipient who set a
    password, or whose account was deactivated or made staff since, is skipped (no message). The
    reminder goes only to a link recipient who has not set a password. A dry run reports the
    messages and writes nothing.
    """
    now = now or timezone.now()
    rate = settings.ACTIVATION_RATE_PER_HOUR if limit is None else limit
    changes = ChangeSet()
    with transaction.atomic():
        if not dry_run:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_LOCK_KEY])
        room = rate - sent_in_window(now)
        approved = ActivationBatch.objects.filter(status=ActivationBatch.Status.APPROVED)
        for recipient, reminder in _due(approved, now):
            user = recipient.user
            if not _eligible(user):
                if not reminder:  # a reminder to a completed account is just not sent
                    _skip(recipient, ctx=ctx, changes=changes, dry_run=dry_run)
                continue
            if room <= 0:
                break
            if _queue(recipient, reminder, ctx=ctx, now=now, changes=changes, dry_run=dry_run):
                room -= 1
    return changes


def _skip(
    recipient: ActivationRecipient, *, ctx: AuditContext, changes: ChangeSet, dry_run: bool
) -> None:
    skipped = ChangeSet()
    skipped.update(
        RECIPIENT_MODEL,
        str(recipient.public_id),
        {"status": recipient.status},
        {"status": ActivationRecipient.Status.SKIPPED},
    )
    changes.changes.extend(skipped.changes)
    if not dry_run:
        recipient.status = ActivationRecipient.Status.SKIPPED
        recipient.save(update_fields=["status", "updated_at"])
        record(
            ctx,
            MESSAGE_SENT,
            RECIPIENT_MODEL,
            str(recipient.public_id),
            None,
            {"status": "skipped"},
        )


def _queue(
    recipient: ActivationRecipient,
    reminder: bool,
    *,
    ctx: AuditContext,
    now: dt.datetime,
    changes: ChangeSet,
    dry_run: bool,
) -> bool:
    user = recipient.user
    round_ = "reminder" if reminder else "first"
    key = f"activation:{recipient.public_id}:{round_}"
    try:
        with transaction.atomic():
            if recipient.kind == ActivationRecipient.Kind.LINK:
                mail_changes = send_action_link_email(
                    purpose=PURPOSE,
                    object_key=str(user.public_id),
                    version=LINK_VERSION,
                    template_key=LINK_TEMPLATE,
                    context={
                        "reminder": reminder,
                        "expires_hours": settings.ACTION_LINK_MAX_AGE // 3600,
                    },
                    ctx=ctx,
                    recipient=user,
                    idempotency_key=key,
                    dry_run=dry_run,
                )
            else:
                mail_changes = enqueue_email(
                    recipient=user.email,
                    template_key=NOTICE_TEMPLATE,
                    language=user.preferred_language,
                    context={},
                    idempotency_key=key,
                    dry_run=dry_run,
                )
            changes.changes.extend(mail_changes.changes)
            changes.update(
                RECIPIENT_MODEL,
                str(recipient.public_id),
                {"status": recipient.status, "reminded": recipient.reminder_sent_at is not None},
                {"status": ActivationRecipient.Status.SENT, "reminded": reminder},
            )
            if not dry_run:
                recipient.status = ActivationRecipient.Status.SENT
                if reminder:
                    recipient.reminder_sent_at = now
                else:
                    recipient.sent_at = now
                recipient.save(
                    update_fields=["status", "sent_at", "reminder_sent_at", "updated_at"]
                )
                record(
                    ctx,
                    MESSAGE_SENT,
                    RECIPIENT_MODEL,
                    str(recipient.public_id),
                    None,
                    {
                        "kind": recipient.kind,
                        "round": round_,
                        "batch": str(recipient.batch.public_id),
                    },
                )
    except ValueError:  # an address the outbox refuses: skip it, the batch goes on
        if not dry_run:
            recipient.status = ActivationRecipient.Status.SKIPPED
            recipient.save(update_fields=["status", "updated_at"])
        return False
    return True
