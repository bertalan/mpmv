"""Refunds of a vendor order, through and outside the platform (PAY.4, D-05, D-41, L-10).

Who may start one, and how:

- `refund_through_platform`: a member of the vendor confirms a refund in its own area (by LINE,
  by QUANTITY or by AMOUNT). The platform refunds the buyer through the provider and takes the
  vendor's share back with ONE reverse transfer of exactly that vendor's transfer. Never another
  vendor's, and none when the transfer was never created (see below).
- `refund_by_platform`: platform staff refund on the platform's own initiative, only for its own
  error (the refund fee is then excluded, with a required reason, L-10) or a vendor default, and
  only while the operator setting (ARC.7) lists the case.
- `mark_refunded_outside`: the vendor refunded the buyer itself. NOTHING moves: no ledger line, no
  provider call, no state change. The mark carries the declared refund date and method and is
  audited; the platform is not liable for that refund, the DAC7 consideration the platform reports
  is unchanged (CMP.5 clause (i)), and the operator setting may forbid the mark. A buyer complaint
  that it was not refunded goes to `refund_by_platform` (vendor default).
- A payment that succeeded twice is a different case, `apps.payments.duplicates`.

Ledger lines of one refund event (signed from the vendor's side): `refund` -gross; `commission_
reversal` and `payment_fee_reversal` (the collection cost) + pro rata on the refunded share, only
when the operator reverses fees on a vendor-side refund (platform-initiated refunds always do);
`refund_fee` - (VEN.33: provider cost from the balance transaction + the surcharge, ceil to the
euro, charged to the VENDOR only, 0 on a platform error); `transfer_reversal` + the amount the
provider took back from the vendor's transfer (the refunded gross minus the reversals, never more
than the transfer still holds). The refund fee is not reversed from the account: it stays a
debit on the vendor's balance, settled against later transfers (the platform service line of the
CMP.2 statement).

A refund BEFORE the pending transfer needs no reverse transfer: `settlement.transferable_net`
reduces the transfer by the refund lines, or drops it when nothing is left.

Safety: the Order and then the vendor order row are locked for the whole event (the lock order of
the order transitions); the provider call carries a key built from the caller's `request_id`, so
a repeat after a lost answer replays the same refund and the ledger keys make the lines
idempotent. The provider is called inside the transaction on purpose (like the transfer): a
failure raises `RefundFailed` and nothing is written. Once the provider has refunded, the Refund
and its lines are always kept: a failed reversal leaves `reversal_pending`, a failed state update
leaves `states_pending`, and the sweep or a replay of the request finishes them.
"""

import datetime as dt
import hashlib
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import Q, QuerySet, Sum
from django.utils import timezone

from apps.core.alerts import raise_alert
from apps.core.audit import VENDOR_FIELD, AuditContext
from apps.core.changeset import ChangeSet
from apps.core.models import PLATFORM_ERROR, PLATFORM_REFUND_CASES, AuditLog
from apps.core.money import round_line
from apps.core.opschecks import Alert
from apps.core.services import audit_changes, business_tz, current_operator, holds_permission
from apps.orders import amendment_engine as am
from apps.orders import amendments as orders_amendments
from apps.orders import services as orders_services
from apps.orders.models import (
    Order,
    OrderAmendment,
    OrderLine,
    VendorOrder,
    VendorOrderVersion,
)
from apps.payments import registry
from apps.payments import settlement as payments_settlement
from apps.payments.engine import (
    ProviderError,
    RefundRequest,
    ReversalRecord,
    TransferReversal,
    TransferReversalFailed,
)
from apps.payments.models import Payment
from apps.vendors import engine as vendor_engine
from apps.vendors.commission import RefundEvent, compute_commission, refund_lines
from apps.vendors.refund_fee import (
    CustomerRequestedAmendment,
    CustomerRequestedCancellation,
    FeeExclusion,
    PlatformErrorExclusion,
    RefundFeeRule,
)
from apps.vendors.services import has_vendor_permission

from . import engine, refund_engine, services, settlement
from .models import EntryExternalRef, FeeExclusionReason, LedgerEntry, Refund, RefundChannel
from .refund_engine import InvalidRefundRequest, LineFigures, RefundSelection

logger = logging.getLogger(__name__)

REFUND_MODEL = "ledger.refund"
REFUND_RECORDED = "ledger.refund_recorded"
REFUND_MARKED_OUTSIDE = "ledger.refund_marked_outside"
REFUND_FEE_EXCLUDED = "ledger.refund_fee_excluded"
REFUND_REVERSAL_PENDING = "ledger.refund_reversal_pending"
REFUND_REVERSAL_DONE = "ledger.refund_reversal_done"
REFUND_STATES_PENDING = "ledger.refund_states_pending"
REFUND_REVERSAL_RETRY_FAILED = "ledger.refund_reversal_retry_failed"
REFUND_REVERSAL_LINK_REFUSED = "ledger.refund_reversal_link_refused"
REFUND_REVERSAL_STALE = "ledger.refund_reversal_stale"
REFUND_REVERSAL_RESOLVED = "ledger.refund_reversal_resolved"
REFUND_REVERSAL_CONFIRMED = "ledger.refund_reversal_confirmed"
REFUND_REVERSAL_REFS_DIFFER = "ledger.refund_reversal_refs_differ"
ZERO = Decimal("0.00")
MOVED = (RefundChannel.THROUGH_PLATFORM, RefundChannel.PLATFORM_INITIATED)
_REQUEST_ID = re.compile(r"[A-Za-z0-9_.-]{8,64}")
METHOD_MAX = 64
REASON_MAX = 2000
SNAPSHOT_SURCHARGE_KEY = "refund_fee_surcharge"
# ORD.20 (joint opinion 2026-11-16; art. 61 c. 4 Codice del consumo): an amendment refund is due
# within 14 days of the event, never later, and staff are alerted 4 days before that.
REFUND_DUE_DAYS = 14
REFUND_ALERT_DAYS_BEFORE = 4
CAUSE_AMENDMENT = "amendment"
CAUSE_CANCEL_REST = "cancel_rest"
CAUSE_CANCEL_PACKAGE = "cancel_package"  # the shop or staff cancel it (ORD.20)
SUCCEEDED = "succeeded"
FAILED_STATUSES = frozenset({"failed", "canceled"})
REFUND_PENDING_SUBMISSION = "ledger.refund_pending_submission"
REFUND_SUBMISSION_FAILED = "ledger.refund_submission_failed"
REFUND_FAILED_AT_PROVIDER = "ledger.refund_failed_at_provider"
# Stripe keeps an idempotency key about 24 hours. A pending refund older than this is not
# retried automatically: a retry under an expired key could refund twice, so staff reconcile it
# with the provider first (alerted once).
RETRY_WINDOW = dt.timedelta(hours=20)


class RefundRefused(ValueError):
    """The refund is not allowed (state, operator setting, amount, cause); nothing was written."""


class RefundFailed(Exception):
    """The provider refused or failed the refund; nothing was written, the same request can be
    sent again."""


class StaffRequired(PermissionDenied):
    """Only active platform staff start a platform-initiated refund."""


@dataclass
class RefundChangeSet(ChangeSet):
    """The ChangeSet of a refund call plus the `Refund` row it wrote (None on a dry run, on a
    replay, or when the call was refused before writing)."""

    refund: Refund | None = None


def _check_request_id(request_id: str) -> None:
    if not _REQUEST_ID.fullmatch(request_id):
        raise RefundRefused("the request id must be 8 to 64 letters, digits, '.', '_' or '-'")


def _lock(vendor_order: VendorOrder) -> VendorOrder:
    """Lock the Order, then the VendorOrder: the order of `transition_vendor_order` and
    `apply_refund_to_states`, so a refund and a fulfilment step never deadlock."""
    Order.objects.select_for_update().filter(pk=vendor_order.order_id).first()
    return (
        VendorOrder.objects.select_for_update(of=("self",))
        .select_related("order", "vendor")
        .get(pk=vendor_order.pk)
    )


def _check_paid(sub: VendorOrder) -> None:
    if sub.order.state not in orders_services.PAID_OR_LATER:
        raise RefundRefused(f"the order is {sub.order.state}: only a paid order is refunded")


def _line_figures(sub: VendorOrder) -> dict[int, LineFigures]:
    """Each order line as the customer has it now: its quantity and gross in the package's
    current version (ORD.20). After an amendment lowered a price or a quantity, a refund by line
    reads the amended line, never the line as placed; a line an amendment removed has nothing
    left (quantity 0). Without amendments that is the placed line (v1)."""
    lines = list(OrderLine.objects.filter(vendor_order=sub))
    version = (
        VendorOrderVersion.objects.filter(pk=sub.current_version_id).first()
        if sub.current_version_id
        else None
    )
    if version is None or version.number == 1:
        return {
            line.pk: LineFigures(
                line.pk, line.quantity, round_line(line.net_total + line.tax_amount)
            )
            for line in lines
        }
    current = {line.line_key: line for line in am.VersionSnapshot.from_json(version.snapshot).lines}
    figures: dict[int, LineFigures] = {}
    for line in lines:
        found = current.get(str(line.public_id))
        figures[line.pk] = (
            LineFigures(line.pk, found.quantity, round_line(found.net + found.tax))
            if found is not None
            else LineFigures(line.pk, 0, ZERO)
        )
    return figures


def _already(sub: VendorOrder, channels: tuple[str, ...] = MOVED) -> dict[int, int]:
    """Units already refunded per line, by the refunds other than amendments: the units an
    amendment took out are already out of the current version's quantity."""
    return refund_engine.refunded_quantities(
        request
        for request in _group(sub, channels).values_list("request", flat=True)
        if request.get("mode") != CAUSE_AMENDMENT
    )


def _group(sub: VendorOrder, channels: tuple[str, ...]) -> "QuerySet[Refund]":
    """The package's refunds of these channels, without those the provider reports as failed or
    canceled: no money moved, so they count for nothing (no caps, no units, no fees)."""
    return Refund.objects.filter(vendor_order=sub, channel__in=channels).exclude(
        provider_status__in=FAILED_STATUSES
    )


def _sum(rows: "QuerySet[Any]", field: str) -> Decimal:
    return round_line(rows.aggregate(total=Sum(field))["total"] or ZERO)


def _gross_of(sub: VendorOrder, selection: RefundSelection, channels: tuple[str, ...]) -> Decimal:
    return refund_engine.refunded_gross_of(selection, _line_figures(sub), _already(sub, channels))


def _stored(
    sub: VendorOrder, selection: RefundSelection, channels: tuple[str, ...]
) -> RefundSelection:
    return refund_engine.normalised_lines(selection, _line_figures(sub), _already(sub, channels))


def _fee_rule(snapshot: dict[str, object], placed_at: dt.datetime) -> RefundFeeRule:
    """The surcharge frozen on the order's rule at placement. An order placed before it was frozen
    gets the operator version in force when the order was created, never the live value."""
    if SNAPSHOT_SURCHARGE_KEY in snapshot:
        return RefundFeeRule.from_snapshot(
            {SNAPSHOT_SURCHARGE_KEY: str(snapshot[SNAPSHOT_SURCHARGE_KEY])}
        )
    return RefundFeeRule(surcharge=round_line(current_operator(placed_at).refund_fee_surcharge))


def _snapshot_of(sub: VendorOrder) -> dict[str, object]:
    snapshot: dict[str, object] = dict(sub.commission_snapshot or {})
    if not snapshot:
        raise vendor_engine.NoCommissionRule("the vendor order has no commission snapshot")
    snapshot.setdefault("promo_label", "")
    return snapshot


def _replay(sub: VendorOrder, key: str, channel: str, selection: RefundSelection) -> bool:
    """True when this request id was already carried out for the same request (a repeat); a
    request id reused for another request is refused."""
    existing = Refund.objects.filter(idempotency_key=key).first()
    if existing is None:
        return False
    if (
        existing.vendor_order_id != sub.pk
        or existing.channel != channel
        or not selection.same_request_as(existing.request)
    ):
        raise RefundRefused("this request id was used for another refund")
    return True


def _created(refund: Refund, extra: dict[str, object] | None = None) -> dict[str, object]:
    return {
        VENDOR_FIELD: str(refund.vendor.public_id),
        "vendor_order": str(refund.vendor_order.public_id),
        "order": refund.vendor_order.order.number,
        "channel": refund.channel,
        "cause": refund.cause,
        "request": refund.request,
        "refunded_gross": refund.refunded_gross,
        "commission_reversal": refund.commission_reversal,
        "payment_fee_reversal": refund.payment_fee_reversal,
        "refund_fee": refund.refund_fee,
        "provider_cost": refund.provider_cost,
        "transfer_reversed": refund.transfer_reversed,
        "provider_refund_ref": refund.provider_refund_ref,
        "platform_error": refund.platform_error,
        "platform_error_reason": refund.platform_error_reason,
        "declared_date": refund.declared_date,
        "declared_method": refund.declared_method,
        "reason": refund.reason,
        "amendment": str(refund.amendment.public_id) if refund.amendment else "",
        "fee_exclusion_reason": refund.fee_exclusion_reason,
        "due_by": refund.due_by,
        "provider_status": refund.provider_status,
        **(extra or {}),
    }


def _payment_of(order: Order) -> Payment:
    payment = Payment.objects.filter(
        order_ref=order.number, provider_ref=order.payment_intent_ref, duplicate=False
    ).first()
    if payment is None or not order.payment_intent_ref:
        raise RefundRefused("the order has no confirmed payment to refund")
    return payment


def refund_through_platform(
    vendor_order: VendorOrder,
    selection: RefundSelection,
    *,
    request_id: str,
    actor: object,
    ctx: AuditContext,
    reason: str = "",
    dry_run: bool = False,
) -> RefundChangeSet:
    """A member of the vendor refunds the buyer through the platform (D-41 channel 1).

    The actor needs the `orders` action on the vendor (`PermissionDenied` otherwise, checked
    first). Whether the commission and collection cost go back is the operator's setting
    (`reverse_fees_on_vendor_refund`, default yes, D-05). Raises `RefundRefused` for a state, a
    request or an amount that cannot be refunded, `RefundFailed` when the provider fails,
    `InvalidRefundRequest` for a wrong selection; nothing is written in any of those cases."""
    if not has_vendor_permission(actor, vendor_order.vendor, "orders"):  # type: ignore[arg-type]
        raise PermissionDenied("Only a member of the vendor can refund its orders.")
    return _refund_money(
        vendor_order,
        selection,
        channel=RefundChannel.THROUGH_PLATFORM,
        cause="",
        request_id=request_id,
        ctx=ctx,
        reason=reason,
        exclusion_reason="",
        dry_run=dry_run,
    )


def refund_by_platform(
    vendor_order: VendorOrder,
    selection: RefundSelection,
    *,
    cause: str,
    request_id: str,
    actor: object,
    ctx: AuditContext,
    platform_error_reason: str = "",
    reason: str = "",
    dry_run: bool = False,
) -> RefundChangeSet:
    """Platform staff refund the buyer on the platform's own initiative (D-41 (1)).

    Only for `platform_error` (a non-blank `platform_error_reason` is required, it excludes the
    refund fee and is audited, L-10) or `vendor_default` (the fee is charged as usual, e.g. a
    buyer complaint that an outside refund never came). The case must be listed in the
    operator's `platform_refund_cases`. Fees are always given back pro rata. `StaffRequired`
    unless the actor is an active staff user."""
    if not (getattr(actor, "is_active", False) and getattr(actor, "is_staff", False)):
        raise StaffRequired("Only platform staff refund on the platform's own initiative.")
    if cause not in PLATFORM_REFUND_CASES:
        raise RefundRefused(f"unknown platform refund case {cause!r}")
    if cause not in current_operator().platform_refund_cases:
        raise RefundRefused(f"the operator does not allow platform refunds for {cause}")
    exclusion_reason = platform_error_reason.strip()
    if cause == PLATFORM_ERROR:
        PlatformErrorExclusion(reason=exclusion_reason, set_by=ctx.actor_label)  # raises if blank
    elif exclusion_reason:
        raise RefundRefused("only a platform error can exclude the refund fee")
    return _refund_money(
        vendor_order,
        selection,
        channel=RefundChannel.PLATFORM_INITIATED,
        cause=cause,
        request_id=request_id,
        ctx=ctx,
        reason=reason,
        exclusion_reason=exclusion_reason,
        dry_run=dry_run,
    )


@dataclass(frozen=True)
class _Plan:
    """One refund event to carry out on a locked vendor order: what it refunds and how it is
    recorded. `exclusion` drops the refund fee (a platform error, or an amendment the customer
    asked for); `due_by` is set for the refunds of an amendment and of a cancel of the rest."""

    gross: Decimal
    request: dict[str, object]
    channel: str
    cause: str
    key: str
    reason: str
    exclusion: FeeExclusion | None = None
    amendment: OrderAmendment | None = None
    due_by: dt.datetime | None = None
    # ORD.20 (owner decision on #564): an amendment gives back the commission of its recompute,
    # not the pro rata of the refunded gross.
    commission_back: Decimal | None = None


def _refund_money(
    vendor_order: VendorOrder,
    selection: RefundSelection,
    *,
    channel: str,
    cause: str,
    request_id: str,
    ctx: AuditContext,
    reason: str,
    exclusion_reason: str,
    dry_run: bool,
) -> RefundChangeSet:
    _check_request_id(request_id)
    if len(reason) > REASON_MAX:
        raise RefundRefused("the reason is too long")
    key = f"refund:{vendor_order.public_id}:{request_id}"
    with transaction.atomic():
        sub = _lock(vendor_order)
        _check_paid(sub)
        replayed = _replay(sub, key, channel, selection)
    if replayed:
        # outside the lock's transaction: a retried reversal commits each step on its own (PAY.8)
        _finish_pending(key)
        return RefundChangeSet()
    with transaction.atomic():
        sub = _lock(vendor_order)
        _check_paid(sub)
        if _replay(sub, key, channel, selection):  # carried out since the check just above
            return RefundChangeSet()
        if sub.state in {"cancelled", "refunded"}:
            raise RefundRefused(f"the vendor order is {sub.state}: nothing is left to refund")
        plan = _Plan(
            gross=_gross_of(sub, selection, MOVED),
            request=_stored(sub, selection, MOVED).snapshot(),
            channel=channel,
            cause=cause,
            key=key,
            reason=reason,
            exclusion=(
                PlatformErrorExclusion(reason=exclusion_reason, set_by=ctx.actor_label)
                if exclusion_reason
                else None
            ),
        )
        return _carry_out(sub, plan, ctx=ctx, dry_run=dry_run)


def _carry_out(
    sub: VendorOrder,
    plan: _Plan,
    *,
    ctx: AuditContext,
    dry_run: bool,
    now: dt.datetime | None = None,
    defer: bool = False,
) -> RefundChangeSet:
    """Refund `plan` on the locked vendor order `sub`: the provider refund and the reverse
    transfer in one call, then the `Refund` row, its ledger lines, the audit entries and the
    order states. A dry run returns the estimate and writes nothing. Every refund other than an
    amendment's own supersedes the package's open amendment (spec 07, Concurrency).

    `defer` (ORD.20, an amendment or a cancel of the rest): the `Refund` row is only recorded
    here, `submission_pending`, in the transaction of the change; `submit_pending_refund` calls
    the provider once that transaction committed, so a refund the provider made is never lost to
    a rollback, and the sweep retries one the provider did not take (same idempotency key)."""
    result = RefundChangeSet()
    operator = current_operator()
    gross = plan.gross
    refunded_before = _sum(_group(sub, MOVED), "refunded_gross")
    if gross > round_line(sub.gross_total - refunded_before):
        raise RefundRefused("the refund exceeds what is left of the vendor order")
    _payment_of(sub.order)
    snapshot = _snapshot_of(sub)
    rule = _fee_rule(snapshot, sub.order.created_at)
    reverse = (
        plan.channel == RefundChannel.PLATFORM_INITIATED or operator.reverse_fees_on_vendor_refund
    )
    exclusion = plan.exclusion
    planned = _figures(sub, snapshot, gross, ZERO, rule, exclusion, reverse, plan.commission_back)
    transfer = _transfer_of(sub)
    reversal_amount = _reversal_amount(planned, gross, transfer)
    platform_error = isinstance(exclusion, PlatformErrorExclusion)
    refund = Refund(
        vendor=sub.vendor,
        vendor_order=sub,
        channel=plan.channel,
        cause=plan.cause,
        idempotency_key=plan.key,
        request=plan.request,
        refunded_gross=gross,
        platform_error=platform_error,
        platform_error_reason=exclusion.reason if platform_error and exclusion else "",
        reason=plan.reason,
        created_by=ctx.actor_label[:128],
        amendment=plan.amendment,
        fee_exclusion_reason=(
            FeeExclusionReason.CUSTOMER_REQUESTED_AMENDMENT
            if isinstance(exclusion, CustomerRequestedAmendment)
            else FeeExclusionReason.CUSTOMER_REQUESTED_CANCELLATION
            if isinstance(exclusion, CustomerRequestedCancellation)
            else FeeExclusionReason.NONE
        ),
        due_by=plan.due_by,
    )
    refund.commission_reversal = planned.commission_reversal
    refund.payment_fee_reversal = planned.payment_fee_reversal
    refund.refund_fee = planned.refund_fee
    refund.transfer_reversed = reversal_amount
    result.create(
        REFUND_MODEL,
        str(refund.public_id),
        _created(refund, {"estimate": True} if dry_run else None),
    )
    if dry_run:
        return result
    if plan.amendment is None:
        orders_amendments.supersede_open_amendment(sub, cause="refund", ctx=ctx)
    if defer:
        refund.submission_pending = True
        refund.save()
        recorded = ChangeSet()
        recorded.create(REFUND_MODEL, str(refund.public_id), _created(refund))
        audit_changes(recorded, ctx=ctx, action=REFUND_PENDING_SUBMISSION)
        result.changes = recorded.changes
        result.refund = refund
        return result
    try:
        changes = _send(sub, refund, ctx=ctx, now=now, exclusion=exclusion, rule=rule)
    except (ProviderError, registry.UnknownProvider) as error:
        raise RefundFailed(str(error)) from error
    result.changes = changes.changes
    result.refund = refund
    return result


def _send(
    sub: VendorOrder,
    refund: Refund,
    *,
    ctx: AuditContext,
    now: dt.datetime | None,
    exclusion: FeeExclusion | None,
    rule: RefundFeeRule,
) -> ChangeSet:
    """Call the provider for `refund` (refund and reverse transfer) and record the answer: the
    final figures with the real provider cost, the ledger lines, the audit entries and the order
    states. Raises `ProviderError` (nothing recorded) when the provider refused."""
    payment = _payment_of(sub.order)
    snapshot = _snapshot_of(sub)
    reverse = (
        refund.channel == RefundChannel.PLATFORM_INITIATED
        or current_operator().reverse_fees_on_vendor_refund
    )
    commission_back = refund.commission_reversal if refund.amendment_id else None
    gross = refund.refunded_gross
    exclude = refund.pk

    def lines_for(cost: Decimal) -> _Figures:
        return _figures(
            sub, snapshot, gross, cost, rule, exclusion, reverse, commission_back, exclude
        )

    transfer = _transfer_of(sub)
    reversal_amount = _reversal_amount(lines_for(ZERO), gross, transfer)
    try:
        answer = registry.get_provider(payment.provider).refund(
            RefundRequest(
                provider_ref=payment.provider_ref,
                amount=gross,
                currency=payment.currency,
                idempotency_key=refund.idempotency_key,
                reverse_vendor_shares=False,
                reversals=(
                    (TransferReversal(transfer.ref, reversal_amount, str(refund.public_id)),)
                    if transfer is not None and reversal_amount > 0
                    else ()
                ),
            )
        )
    except TransferReversalFailed as error:
        answer, pending = error.result, True  # the buyer IS refunded: record it, retry later
    else:
        pending = False
    if answer.status in FAILED_STATUSES:
        # The provider took the request but the money did not move: nothing is posted, the
        # order states stay, and staff refund the customer another way within the deadline.
        refund.provider_refund_ref = answer.refund_ref
        refund.provider_status = answer.status[:24]
        refund.submission_pending = False
        refund.save()
        failed = ChangeSet()
        failed.create(REFUND_MODEL, str(refund.public_id), _created(refund))
        audit_changes(failed, ctx=ctx, action=REFUND_FAILED_AT_PROVIDER)
        _alert_failed(refund)
        return failed
    final = lines_for(round_line(answer.provider_cost))
    refund.commission_reversal = final.commission_reversal
    refund.payment_fee_reversal = final.payment_fee_reversal
    refund.refund_fee = final.refund_fee
    refund.provider_cost = round_line(answer.provider_cost)
    refund.provider_refund_ref = answer.refund_ref
    refund.transfer_reversed = reversal_amount
    refund.reversal_pending = pending
    # PAY.8: the failed first reversal rode on this call: it opens the provider key's window
    refund.reversal_call_started_at = (now or timezone.now()) if pending else None
    refund.reversal_last_call_at = refund.reversal_call_started_at
    refund.submission_pending = False
    refund.provider_status = answer.status[:24]
    refund.succeeded_at = (now or timezone.now()) if answer.status == SUCCEEDED else None
    refund.save()
    _write_lines(sub, refund, answer.refund_ref, answer.reversal_refs, transfer, ctx)
    changes = ChangeSet()
    changes.create(REFUND_MODEL, str(refund.public_id), _created(refund))
    audit_changes(changes, ctx=ctx, action=REFUND_RECORDED)
    if pending:
        _flag_pending_reversal(refund, ctx)
    if exclusion is not None:
        flagged = ChangeSet()
        flagged.create(
            REFUND_MODEL,
            str(refund.public_id),
            {
                VENDOR_FIELD: str(sub.vendor.public_id),
                "reason": exclusion.reason,
                "set_by": exclusion.set_by,
                "amendment": str(refund.amendment.public_id) if refund.amendment else "",
                "fee_exclusion_reason": refund.fee_exclusion_reason,
                "platform_error": refund.platform_error,
            },
        )
        audit_changes(flagged, ctx=ctx, action=REFUND_FEE_EXCLUDED)
    _apply_states(refund, ctx)
    return changes


def _alert_failed(refund: Refund) -> None:
    raise_alert(
        Alert(
            f"refund-failed:{refund.public_id}",
            "The payment provider reports a refund as failed or cancelled: refund the customer "
            "another way within the 14-day deadline",
            {
                "refund": str(refund.public_id),
                "order": refund.vendor_order.order.number,
                "provider_status": refund.provider_status,
            },
        )
    )


def _exclusion_of(refund: Refund) -> FeeExclusion | None:
    if refund.fee_exclusion_reason == FeeExclusionReason.CUSTOMER_REQUESTED_CANCELLATION:
        return CustomerRequestedCancellation(
            vendor_order=str(refund.vendor_order.public_id), set_by="service:orders.amendments"
        )
    if refund.fee_exclusion_reason and refund.amendment is not None:
        return CustomerRequestedAmendment(
            amendment=str(refund.amendment.public_id), set_by="service:orders.amendments"
        )
    if refund.platform_error:
        return PlatformErrorExclusion(reason=refund.platform_error_reason, set_by=refund.created_by)
    return None


def submit_pending_refund(
    refund_id: str, *, ctx: AuditContext, now: dt.datetime | None = None
) -> bool:
    """Submit a recorded amendment or cancel-the-rest refund to the provider (ORD.20), after the
    change that recorded it committed. Idempotent (the provider key is the refund's). A provider
    failure keeps it `submission_pending`, audited and alerted once; the sweep retries it. True
    when it is submitted (now or before)."""
    found = (
        Refund.objects.filter(public_id=refund_id, submission_pending=True)
        .values_list("vendor_order_id", flat=True)
        .first()
    )
    if found is None:
        return True
    with transaction.atomic():
        sub = _lock(VendorOrder.objects.select_related("order").get(pk=found))
        refund = (
            Refund.objects.select_for_update(of=("self",))
            .select_related("vendor", "vendor_order__order", "amendment")
            .get(public_id=refund_id)
        )
        if not refund.submission_pending:
            return True
        if refund.created_at < (now or timezone.now()) - RETRY_WINDOW:
            if refund.provider_status != "needs_reconciliation":
                refund.provider_status = "needs_reconciliation"
                refund.save(update_fields=["provider_status"])
                _flag_submission(
                    refund,
                    ctx,
                    "older than the provider's idempotency window: check the provider for a "
                    "refund already made on this payment before submitting it again",
                    escalated=True,
                )
            return False
        rule = _fee_rule(_snapshot_of(sub), sub.order.created_at)
        try:
            with transaction.atomic():
                _send(sub, refund, ctx=ctx, now=None, exclusion=_exclusion_of(refund), rule=rule)
        except (ProviderError, registry.UnknownProvider, RefundRefused) as error:
            refund.refresh_from_db()
            if not refund.provider_status:
                refund.provider_status = "not_submitted"
                refund.save(update_fields=["provider_status"])
                _flag_submission(refund, ctx, str(error)[:200])
            return False
    return True


def _flag_submission(
    refund: Refund, ctx: AuditContext, error: str, *, escalated: bool = False
) -> None:
    """Audit and alert (once per refund and kind) a refund that did not reach the provider."""
    flagged = ChangeSet()
    flagged.create(
        REFUND_MODEL,
        str(refund.public_id),
        {VENDOR_FIELD: str(refund.vendor.public_id), "error": error, "escalated": escalated},
    )
    audit_changes(flagged, ctx=ctx, action=REFUND_SUBMISSION_FAILED)
    raise_alert(
        Alert(
            f"refund-{'reconcile' if escalated else 'submission'}:{refund.public_id}",
            "A refund needs staff: check the payment provider before it is submitted again"
            if escalated
            else "A refund could not be submitted to the payment provider; it is retried",
            {"refund": str(refund.public_id), "order": refund.vendor_order.order.number},
        )
    )


def submit_pending_refunds(*, now: dt.datetime | None = None) -> int:
    """The sweep: submit each refund still waiting for the provider; returns how many went. Each
    refund is on its own: an unexpected error on one is logged, audited and alerted, and the
    sweep goes on with the next."""
    ids = list(Refund.objects.filter(submission_pending=True).values_list("public_id", flat=True))
    ctx = AuditContext(actor_label="system:refund-submission", source=AuditLog.Source.SYSTEM)
    done = 0
    for public_id in ids:
        try:
            done += submit_pending_refund(str(public_id), ctx=ctx, now=now)
        except Exception as error:
            logger.exception("refund %s could not be submitted", public_id)
            refund = (
                Refund.objects.select_related("vendor", "vendor_order__order")
                .filter(public_id=public_id)
                .first()
            )
            if refund is not None:
                _flag_submission(refund, ctx, f"{type(error).__name__}: {error}"[:200])
    return done


# --- ORD.20: the refunds of order amendments --------------------------------------------------


def _units_by_line(sub: VendorOrder, units: dict[str, int]) -> list[tuple[int, int]]:
    """`units` keyed by version line key (the v1 `OrderLine.public_id`) as (line pk, units);
    lines added by a later version have no order line and are left out."""
    ids = {
        str(public_id): pk
        for public_id, pk in OrderLine.objects.filter(
            vendor_order=sub, public_id__in=list(units)
        ).values_list("public_id", "pk")
    }
    return sorted((ids[key], qty) for key, qty in units.items() if key in ids)


def _removed_units(amendment: OrderAmendment) -> dict[str, int]:
    """The units the amendment takes out of each line (a removed line, a lower quantity)."""
    before = am.VersionSnapshot.from_json(amendment.from_version.snapshot)
    after = am.VersionSnapshot.from_json(amendment.preview["after_snapshot"])
    left = {line.line_key: line.quantity for line in after.lines}
    removed: dict[str, int] = {}
    for line in before.lines:
        gone = line.quantity - left.get(line.line_key, 0)
        if gone > 0:
            removed[str(line.line_key)] = gone
    return removed


def _touched_keys(amendment: OrderAmendment) -> set[str]:
    """The lines whose quantity, price or discount the amendment changes, or which it removes."""
    before = am.VersionSnapshot.from_json(amendment.from_version.snapshot)
    after = {
        line.line_key: line
        for line in am.VersionSnapshot.from_json(amendment.preview["after_snapshot"]).lines
    }
    touched: set[str] = set()
    for line in before.lines:
        new = after.get(line.line_key)
        if new is None or (new.quantity, new.unit_price_net, new.discount_net) != (
            line.quantity,
            line.unit_price_net,
            line.discount_net,
        ):
            touched.add(str(line.line_key))
    return touched


def _check_not_refunded(sub: VendorOrder, amendment: OrderAmendment) -> None:
    """Refuse an amendment that changes a line a refund already gave back in part or in full:
    the version would not know of that refund, so the customer could be refunded twice."""
    already = _already(sub)
    for line_id, _ in _units_by_line(sub, dict.fromkeys(_touched_keys(amendment), 1)):
        if already.get(line_id, 0) > 0:
            raise orders_amendments.AmendmentRefused(
                "This change touches a line that was already refunded, so it could refund the "
                "customer twice: discard the draft and refund the rest of that line instead."
            )


def _outcome(result: RefundChangeSet) -> "orders_amendments.RefundOutcome":
    created: Mapping[str, Any] = (result.changes[0].after or {}) if result.changes else {}
    refund = result.refund
    return orders_amendments.RefundOutcome(
        refund_id=str(refund.public_id) if refund else "",  # "" on a dry run: nothing recorded
        provider_ref=refund.provider_refund_ref if refund else "",
        amount=Decimal(str(created.get("refunded_gross", ZERO))),
        refund_fee=Decimal(str(created.get("refund_fee", ZERO))),
        fee_exclusion_reason=str(created.get("fee_exclusion_reason", "")),
        platform_error=bool(created.get("platform_error", False)),
        due_by=created.get("due_by"),
        changes=list(result.changes),
    )


def _provider_failed(error: RefundFailed) -> "orders_amendments.AmendmentRefused":
    return orders_amendments.AmendmentRefused(
        "The refund could not be submitted to the payment provider, so nothing was changed: "
        f"try again in a few minutes ({error})."
    )


def _customer_asked(amendment: OrderAmendment) -> bool:
    """Whether the amendment is one the customer asked for: a recorded customer request (channel,
    date, the customer's words) on an address change marked as asked by the customer. Read from
    the amendment only. The vendor's own record of the request is enough (owner, 2026-11-16; it is
    audited and staff can review it)."""
    words = str((amendment.customer_request or {}).get("text") or "").strip()
    # Every change must be that address change: mixed with a removal or a price change, the
    # refund is the vendor's change too and keeps the fee (second review of #564).
    return (
        bool(words)
        and bool(amendment.changes)
        and all(
            str(change.get("kind")) == am.ChangeAddress.kind
            and bool(change.get("requested_by_customer"))
            for change in amendment.changes
        )
    )


def refund_amendment(
    amendment: OrderAmendment,
    *,
    amount: Decimal,
    commission_back: Decimal,
    ctx: AuditContext,
    now: dt.datetime,
    dry_run: bool = False,
) -> "orders_amendments.RefundOutcome":
    """The PAY.4 refund event of an applied amendment's decrease (ORD.20, spec 07 §Money).

    Called by `apps.orders.amendments.apply_amendment` (setting `ORDER_AMENDMENT_REFUND_HOOK`) in
    the transaction that writes the new version, so the version and the refund are written
    together or not at all. Same event as a PAY.4 refund of the same amount (the collection
    cost pro rata, cumulatively; one refund fee per event; the vendor's share taken back from its
    transfer), except the commission: it is `commission_back`, the recompute's delta under the
    frozen rule (owner decision on #564). Submitted to the provider in this step, `due_by` = the
    event plus 14 days. An amendment the customer asked for refunds without the refund fee
    (exclusion `customer_requested_amendment`, set here from the amendment, never by hand,
    audited). The units the amendment takes out are stored with the request, so a later refund
    of the same line cannot give them back twice."""
    sub = _lock(amendment.vendor_order)
    _check_paid(sub)
    lines = _units_by_line(sub, _removed_units(amendment))
    _check_not_refunded(sub, amendment)
    asked = _customer_asked(amendment)
    plan = _Plan(
        gross=round_line(amount),
        request={
            "mode": CAUSE_AMENDMENT,
            "amendment": str(amendment.public_id),
            "amount": str(round_line(amount)),
            "lines": [{"line": line_id, "qty": qty} for line_id, qty in lines],
        },
        channel=RefundChannel.THROUGH_PLATFORM,
        cause=CAUSE_AMENDMENT,
        key=f"refund:{sub.public_id}:amendment:{amendment.public_id}",
        reason=f"Order amendment {amendment.public_id}",
        exclusion=(
            CustomerRequestedAmendment(
                amendment=str(amendment.public_id), set_by="service:orders.amendments"
            )
            if asked
            else None
        ),
        amendment=amendment,
        due_by=now + dt.timedelta(days=REFUND_DUE_DAYS),
        commission_back=round_line(commission_back),
    )
    try:
        return _outcome(_carry_out(sub, plan, ctx=ctx, dry_run=dry_run, now=now, defer=True))
    except RefundFailed as error:
        raise _provider_failed(error) from error
    except RefundRefused as error:
        raise orders_amendments.AmendmentRefused(
            f"The refund of this change cannot be made: {error}."
        ) from error


def refund_rest_of_package(
    vendor_order: VendorOrder,
    *,
    ctx: AuditContext,
    now: dt.datetime,
    dry_run: bool = False,
) -> "orders_amendments.RefundOutcome":
    """The customer cancels the rest of the package after a partial unavailability (ORD.20):
    a full refund of what is left under PAY.4, refund fee charged to the vendor (D-05), due
    within 14 days. Called by `apps.orders.amendments.cancel_rest_of_package` (setting
    `ORDER_CANCEL_REST_REFUND_HOOK`); the package becomes cancelled or refunded."""
    return _refund_what_is_left(
        vendor_order,
        cause=CAUSE_CANCEL_REST,
        key="cancel-rest",
        reason="The customer cancelled the rest of the package after an item was unavailable",
        ctx=ctx,
        now=now,
        dry_run=dry_run,
    )


def refund_cancelled_package(
    vendor_order: VendorOrder,
    *,
    reason: str,
    cancel_cause: str,
    note: str,
    by_staff: bool,
    ctx: AuditContext,
    now: dt.datetime,
    dry_run: bool = False,
) -> "orders_amendments.RefundOutcome":
    """The shop or platform staff cancel the package with a full refund (ORD.20, spec 07 Roles:
    "Cancel the package (full refund)"): what is left is refunded under PAY.4, due within 14
    days. Called by `apps.orders.amendments.cancel_package` (setting
    `ORDER_CANCEL_PACKAGE_REFUND_HOOK`).

    Who pays the refund fee follows `cancel_cause` (owner decision 2026-11-16): the vendor's
    fault keeps it (D-05); a customer's request drops it with the exclusion
    `customer_requested_cancellation`; a platform error drops it through the L-10 platform-error
    flag, with `note` as its reason. Both exclusions are set here from the cause, never by hand,
    and audited as `ledger.refund_fee_excluded`. A staff cancellation is a platform-initiated
    refund (D-41 channel); the shop's is a refund through the platform."""
    exclusion: FeeExclusion | None = None
    if cancel_cause == orders_amendments.CANCEL_CUSTOMER_REQUEST:
        exclusion = CustomerRequestedCancellation(
            vendor_order=str(vendor_order.public_id), set_by="service:orders.amendments"
        )
    elif cancel_cause == orders_amendments.CANCEL_PLATFORM_ERROR:
        exclusion = PlatformErrorExclusion(reason=note, set_by=ctx.actor_label)
    elif cancel_cause != orders_amendments.CANCEL_VENDOR_FAULT:
        raise orders_amendments.AmendmentRefused(f"{cancel_cause!r} is not a cancellation cause.")
    return _refund_what_is_left(
        vendor_order,
        cause=CAUSE_CANCEL_PACKAGE,
        key="cancel-package",
        reason=reason,
        ctx=ctx,
        now=now,
        dry_run=dry_run,
        exclusion=exclusion,
        channel=RefundChannel.PLATFORM_INITIATED if by_staff else RefundChannel.THROUGH_PLATFORM,
    )


def _refund_what_is_left(
    vendor_order: VendorOrder,
    *,
    cause: str,
    key: str,
    reason: str,
    ctx: AuditContext,
    now: dt.datetime,
    dry_run: bool,
    exclusion: FeeExclusion | None = None,
    channel: str = RefundChannel.THROUGH_PLATFORM,
) -> "orders_amendments.RefundOutcome":
    sub = _lock(vendor_order)
    _check_paid(sub)
    left = round_line(sub.gross_total - _sum(_group(sub, MOVED), "refunded_gross"))
    if left <= 0:
        raise orders_amendments.AmendmentRefused("Nothing is left to refund on this package.")
    already = _already(sub)
    units = [
        (line_id, figures.quantity - already.get(line_id, 0))
        for line_id, figures in sorted(_line_figures(sub).items())
        if figures.quantity - already.get(line_id, 0) > 0
    ]
    plan = _Plan(
        gross=left,
        request={
            "mode": cause,
            "amount": str(left),
            "lines": [{"line": line_id, "qty": qty} for line_id, qty in units],
        },
        channel=channel,
        cause=cause,
        key=f"refund:{sub.public_id}:{key}",
        reason=reason,
        exclusion=exclusion,
        due_by=now + dt.timedelta(days=REFUND_DUE_DAYS),
    )
    try:
        return _outcome(_carry_out(sub, plan, ctx=ctx, dry_run=dry_run, now=now, defer=True))
    except RefundFailed as error:
        raise _provider_failed(error) from error
    except RefundRefused as error:
        raise orders_amendments.AmendmentRefused(
            f"The rest of the package cannot be refunded: {error}."
        ) from error


def alert_refunds_near_due(*, now: dt.datetime | None = None) -> int:
    """Alert staff about refunds with a 14-day `due_by` the provider has not confirmed (ORD.20):
    once 4 days before the deadline, and once more, escalated, when the deadline has passed;
    never again after that. Returns how many alerts went out."""
    moment = now or timezone.now()
    unconfirmed = Refund.objects.filter(
        due_by__isnull=False, succeeded_at__isnull=True
    ).select_related("vendor_order__order")
    count = 0
    near = unconfirmed.filter(
        due_alerted_at__isnull=True,
        due_by__gt=moment,
        due_by__lte=moment + dt.timedelta(days=REFUND_ALERT_DAYS_BEFORE),
    )
    for refund in near:
        _alert_due(refund, moment, overdue=False)
        Refund.objects.filter(pk=refund.pk).update(due_alerted_at=moment)
        count += 1
    for refund in unconfirmed.filter(overdue_alerted_at__isnull=True, due_by__lte=moment):
        _alert_due(refund, moment, overdue=True)
        Refund.objects.filter(pk=refund.pk).update(
            due_alerted_at=refund.due_alerted_at or moment, overdue_alerted_at=moment
        )
        count += 1
    return count


def _alert_due(refund: Refund, moment: dt.datetime, *, overdue: bool) -> None:
    raise_alert(
        Alert(
            f"refund-{'overdue' if overdue else 'due'}:{refund.public_id}",
            "OVERDUE: a refund is still not confirmed by the payment provider after its 14-day "
            "deadline; refund the customer now"
            if overdue
            else "A refund is not confirmed by the payment provider 4 days before its 14-day "
            "deadline",
            {
                "refund": str(refund.public_id),
                "order": refund.vendor_order.order.number,
                "due_by": refund.due_by.isoformat() if refund.due_by else "",
                "provider_status": refund.provider_status,
            },
        ),
        now=moment,
    )


def _apply_states(refund: Refund, ctx: AuditContext) -> bool:
    """Roll the order states forward for a recorded refund, in a savepoint. The buyer is already
    refunded at the provider, so a failure here (a deadlock, a state the machine refuses) must
    not roll back the Refund and its ledger lines: the refund is kept with `states_pending`,
    audited and alerted once, and the sweep or a replay of the same request finishes it. True
    when the states were applied."""
    sub = refund.vendor_order
    done = _sum(_group(sub, MOVED), "refunded_gross") >= sub.gross_total
    try:
        with transaction.atomic():
            orders_services.apply_refund_to_states(sub, fully_refunded=done, ctx=ctx)
    except Exception:
        if not refund.states_pending:
            refund.states_pending = True
            refund.save(update_fields=["states_pending"])
            flagged = ChangeSet()
            flagged.create(
                REFUND_MODEL,
                str(refund.public_id),
                {
                    VENDOR_FIELD: str(refund.vendor.public_id),
                    "provider_refund_ref": refund.provider_refund_ref,
                },
            )
            audit_changes(flagged, ctx=ctx, action=REFUND_STATES_PENDING)
            raise_alert(
                Alert(
                    f"refund-states:{refund.public_id}",
                    "A refund went through but the order states were not updated; it is retried",
                    {"refund": str(refund.public_id), "order": sub.order.number},
                )
            )
        return False
    if refund.states_pending:
        refund.states_pending = False
        refund.save(update_fields=["states_pending"])
    return True


def _flag_pending_reversal(refund: Refund, ctx: AuditContext) -> None:
    """Audit and alert staff: the buyer is refunded but the vendor's share is not yet taken back."""
    flagged = ChangeSet()
    flagged.create(
        REFUND_MODEL,
        str(refund.public_id),
        {
            VENDOR_FIELD: str(refund.vendor.public_id),
            "provider_refund_ref": refund.provider_refund_ref,
            "transfer_reversed": refund.transfer_reversed,
        },
    )
    audit_changes(flagged, ctx=ctx, action=REFUND_REVERSAL_PENDING)
    raise_alert(
        Alert(
            f"refund-reversal:{refund.public_id}",
            "A refund went through but the vendor's transfer reversal failed; it is retried",
            {"refund": str(refund.public_id), "order": refund.vendor_order.order.number},
        )
    )


def _transfer_ref(sub: VendorOrder) -> str:
    entry = LedgerEntry.objects.filter(idempotency_key=settlement.key(sub, engine.TRANSFER)).first()
    return entry.external_ref if entry is not None else ""


PENDING_WORK = Q(reversal_pending=True) | Q(reversal_record_pending=True) | Q(states_pending=True)


def _locked_refund(key: str) -> Refund:
    """Lock Order, then VendorOrder, then the Refund row (the refund path's one lock order)."""
    sub_id = Refund.objects.filter(idempotency_key=key).values_list("vendor_order_id", flat=True)
    _lock(VendorOrder.objects.select_related("order").get(pk=sub_id.get()))
    return (
        Refund.objects.select_for_update(of=("self",))
        .select_related("vendor", "vendor_order__order")
        .get(idempotency_key=key)
    )


def _finish_pending(key: str, *, now: dt.datetime | None = None) -> bool:
    """Finish what the refund with this key left pending after the provider refund: the
    transfer reversal, its ledger record, then the order states. The provider refund is never
    called again. Each step is its own short transaction, so call it outside any transaction:
    the fact that the provider reversed must be committed before anything else can fail. True
    when nothing is left pending."""
    if not Refund.objects.filter(idempotency_key=key).filter(PENDING_WORK).exists():
        return True
    ctx = AuditContext(actor_label="system:refund-reversal", source=AuditLog.Source.SYSTEM)
    reversed_ok = _retry_reversal(key, ctx, now=now) and _record_reversal(key, ctx)
    with transaction.atomic():
        refund = _locked_refund(key)
        states_ok = not refund.states_pending or _apply_states(refund, ctx)
    return reversed_ok and states_ok


def _retry_reversal(key: str, ctx: AuditContext, *, now: dt.datetime | None = None) -> bool:
    """Retry only the transfer reversal of this refund, under the same provider key
    `<key>:reverse:<transfer>`, so a reversal that reached the provider but whose answer was lost
    is replayed, never made twice. True when the provider has reversed (now or before).

    1. A short transaction marks the call in flight (`reversal_call_started_at`, kept from the
       first call that may have reversed) and commits it before the provider is called. Past
       `RETRY_WINDOW` from that first call the provider's key may have expired, so a new call
       could reverse a second time: the refund goes to staff (audited once, alerted) instead.
    2. The provider call, outside any transaction.
    3. A short transaction commits the provider's answer (`reversal_pending` cleared, the
       references, `reversal_record_pending`) before anything else is written. If the process
       dies before it, the next run replays under the same key inside the window."""
    moment = now or timezone.now()
    stale = False
    alert: Alert | None = None
    with transaction.atomic(durable=True):
        refund = _locked_refund(key)
        if not refund.reversal_pending:
            return True
        if _is_stale(refund, moment):
            stale = True
            alert = _flag_stale_reversal(refund, ctx, now=moment)
        else:
            if refund.reversal_call_started_at is None:
                refund.reversal_call_started_at = moment
            refund.reversal_last_call_at = moment  # PAY.9: staff wait for this call to settle
            refund.save(update_fields=["reversal_call_started_at", "reversal_last_call_at"])
    if stale:
        if alert is not None:  # after the commit: a failing alert never undoes the audit
            raise_alert(alert, now=moment)
        return False
    sub = refund.vendor_order
    transfer = _transfer_ref(sub)
    try:
        payment = _payment_of(sub.order)
        refs = registry.get_provider(payment.provider).reverse_transfers(
            idempotency_key=reversal_key(refund),
            currency=payment.currency,
            reversals=(
                (TransferReversal(transfer, refund.transfer_reversed, str(refund.public_id)),)
            )
            if transfer and refund.transfer_reversed > 0
            else (),
        )
    except (ProviderError, registry.UnknownProvider, RefundRefused):
        with transaction.atomic():
            _flag_pending_reversal(refund, ctx)  # the marker stays: the call may have reversed
        return False
    with transaction.atomic(durable=True):
        refund = _locked_refund(key)
        alert = _commit_confirmed_reversal(refund, list(refs), ctx)
    if alert is not None:  # after the commit: a failing alert never undoes the audit
        raise_alert(alert)
    return True


def _commit_confirmed_reversal(refund: Refund, refs: list[str], ctx: AuditContext) -> Alert | None:
    """Step 3, on the locked refund: keep the provider's confirmed reversal, audited as
    `ledger.refund_reversal_confirmed` in the same transaction, so the confirmation is recorded
    before the ledger record (step 4) is written. When a concurrent run (a request replay beside
    the sweep) committed first, the same references are a no-op; different ones are kept as they
    were, audited as `ledger.refund_reversal_refs_differ` and alerted: never dropped silently.
    Returns the alert to raise once the transaction has committed."""
    if not refund.reversal_pending:
        if [str(ref) for ref in refund.reversal_refs] != refs:
            differ = ChangeSet()
            differ.create(
                REFUND_MODEL,
                str(refund.public_id),
                {
                    VENDOR_FIELD: str(refund.vendor.public_id),
                    "committed_refs": list(refund.reversal_refs),
                    "answer_refs": refs,
                },
            )
            audit_changes(differ, ctx=ctx, action=REFUND_REVERSAL_REFS_DIFFER)
            return Alert(
                f"refund-reversal-refs:{refund.public_id}",
                "The provider answered a transfer reversal with other references than the "
                "ones already recorded; staff must check the provider",
                {"refund": str(refund.public_id), "order": refund.vendor_order.order.number},
            )
        return None
    refund.reversal_pending = False
    refund.reversal_call_started_at = None
    refund.reversal_refs = refs
    refund.reversal_record_pending = True
    refund.save(
        update_fields=[
            "reversal_pending",
            "reversal_call_started_at",
            "reversal_refs",
            "reversal_record_pending",
        ]
    )
    confirmed = ChangeSet()
    confirmed.create(
        REFUND_MODEL,
        str(refund.public_id),
        {VENDOR_FIELD: str(refund.vendor.public_id), "reversal_refs": refs},
    )
    audit_changes(confirmed, ctx=ctx, action=REFUND_REVERSAL_CONFIRMED)
    return None


def _record_reversal(key: str, ctx: AuditContext, *, strict: bool = False) -> bool:
    """The ledger record of a reversal the provider confirmed: the reference link and the
    `ledger.refund_reversal_done` audit entry, in one transaction. It never calls the provider:
    if it fails, the sweep audits and alerts it and writes the record again on its next run.
    `strict` (a reference typed by staff, PAY.9): a link the ledger refuses raises
    `RefundRefused`, so the caller's transaction rolls back instead of finishing unlinked."""
    with transaction.atomic():
        refund = _locked_refund(key)
        if not refund.reversal_record_pending:
            return True
        refs = [str(ref) for ref in refund.reversal_refs]
        _link_reversal_ref(refund, refs, ctx, strict=strict)
        refund.reversal_record_pending = False
        refund.save(update_fields=["reversal_record_pending"])
        done = ChangeSet()
        done.create(
            REFUND_MODEL,
            str(refund.public_id),
            {VENDOR_FIELD: str(refund.vendor.public_id), "reversal_refs": refs},
        )
        audit_changes(done, ctx=ctx, action=REFUND_REVERSAL_DONE)
    return True


def _flag_stale_reversal(
    refund: Refund, ctx: AuditContext, *, now: dt.datetime | None = None
) -> Alert | None:
    """A reversal still pending past the provider's key window: never called again. Audited
    once per call that went stale (a staff re-arm starts a new one, PAY.9), alerted once per
    alert repeat window (`OPS_ALERT_REPEAT_HOURS`, as the other ops alerts;
    `reversal_stale_alerted_at`), not on every sweep; staff check the provider and resolve it
    (`resolve_stale_reversal`). Returns the alert for the caller to raise once its transaction
    has committed (None inside the window)."""
    started = refund.reversal_call_started_at
    entries = AuditLog.objects.filter(target_model=REFUND_MODEL, target_key=str(refund.public_id))
    last_rearm = (
        entries.filter(action=REFUND_REVERSAL_RESOLVED).order_by("-id").values("id").first()
    )
    flagged = entries.filter(action=REFUND_REVERSAL_STALE)
    if last_rearm is not None:
        flagged = flagged.filter(id__gt=last_rearm["id"])
    if not flagged.exists():
        stale = ChangeSet()
        stale.create(
            REFUND_MODEL,
            str(refund.public_id),
            {
                VENDOR_FIELD: str(refund.vendor.public_id),
                "reversal_call_started_at": started,
                "transfer_reversed": refund.transfer_reversed,
            },
        )
        audit_changes(stale, ctx=ctx, action=REFUND_REVERSAL_STALE)
    moment = now or timezone.now()
    last = refund.reversal_stale_alerted_at
    if last is not None and moment - last < _alert_window():
        return None
    refund.reversal_stale_alerted_at = moment
    refund.save(update_fields=["reversal_stale_alerted_at"])
    return Alert(
        f"refund-reversal-stale:{refund.public_id}",
        "A transfer reversal is still pending past the provider's key window; it is not "
        "retried: check the provider before anything else",
        {"refund": str(refund.public_id), "order": refund.vendor_order.order.number},
    )


def _alert_window() -> dt.timedelta:
    return dt.timedelta(hours=int(getattr(settings, "OPS_ALERT_REPEAT_HOURS", 6)))


def _is_stale(refund: Refund, moment: dt.datetime) -> bool:
    """A reversal still pending whose call that may have reversed is older than `RETRY_WINDOW`:
    the provider's key may have expired, so only staff decide what happens next."""
    started = refund.reversal_call_started_at
    return refund.reversal_pending and started is not None and moment - started > RETRY_WINDOW


def reversal_key(refund: Refund) -> str:
    """The provider key the reversal of `refund` is sent under: the refund's own key, or after
    the n-th staff re-arm of a stale reversal (PAY.9) `<key>:rearm-<n>`, never an expired one."""
    if refund.reversal_rearms == 0:
        return refund.idempotency_key
    return f"{refund.idempotency_key}:rearm-{refund.reversal_rearms}"


# --- PAY.9: staff resolve a stale transfer reversal ------------------------------------------

STALE_REVERSED = "reversed"  # the provider dashboard shows the reversal: record its reference
STALE_NOT_REVERSED = "not_reversed"  # it shows none: re-arm the retry under a new key
STALE_OUTCOMES = (STALE_REVERSED, STALE_NOT_REVERSED)
# CORE.18: refunds and reconciliation are the Finance and payments role's edit cell.
FINANCE_PERMISSION = "manager.platform_finance"


class FinanceRequired(PermissionDenied):
    """Only an active member of the Finance and payments role resolves a stale reversal."""


class StepUpRequired(PermissionDenied):
    """Resolving a stale reversal moves (or settles) money: it needs a fresh second factor."""


# D-32 (CORE.25): the session action of a resolution, critical and on the floor.
STALE_REVERSAL_ACTION = "stale_reversal_resolve"
# A provider call lasts at most the client timeout (20 s); a resolution waits this long after
# the latest call that may have reversed, so it never overlaps a call still in flight.
CALL_SETTLE_MARGIN = dt.timedelta(minutes=15)


class StepUp(StrEnum):
    """How the caller met the critical level of `STALE_REVERSAL_ACTION`. The service never
    sees the factor: each adapter states its route, and the audit entry records it."""

    # A Manager view gated by `requires_level(STALE_REVERSAL_ACTION)`: a fresh passkey with
    # user verification, each time (the Manager finance screen, PAY.10).
    PASSKEY = "passkey"
    # `manage.py resolve_stale_reversal`: shell access on the deployment, outside any browser
    # session, like `bootstrap_platform_owner` (the control is who may open a shell there).
    SERVER_SHELL = "server_shell"


def resolve_stale_reversal(
    refund: Refund,
    outcome: str,
    *,
    actor: AbstractBaseUser,
    step_up: StepUp | None,
    ctx: AuditContext,
    reason: str,
    provider_ref: str = "",
    dry_run: bool = False,
    now: dt.datetime | None = None,
) -> ChangeSet:
    """Staff, after checking the provider dashboard, settle a transfer reversal left in flight
    past the provider's key window (`ledger.refund_reversal_stale`) with one outcome:

    - `STALE_REVERSED` with the reversal's `provider_ref`: the refund finishes exactly as a
      retry the provider confirmed (the references committed, then the link and the
      `ledger.refund_reversal_done` entry); the provider is not called.
    - `STALE_NOT_REVERSED`: the retry is re-armed under a new provider key (`reversal_key`) and
      its call time cleared, so the next sweep calls the provider once.

    Audited as `ledger.refund_reversal_resolved`: the outcome, the reference or the old and new
    keys, the role, and the reason's length and SHA-256 only (it may name the buyer; the audit
    table is append-only). After it the sweep no longer flags or alerts the refund.

    Refused (`RefundRefused`, nothing written) unless the reversal is stale under the refund
    lock, so a second resolution is refused too; for a blank reason; and, for `STALE_REVERSED`,
    for a reference the ledger already holds or links elsewhere or a refund without an
    unreferenced reversal line to tie it to. `FinanceRequired` unless the actor is an active
    Finance and payments member (never `has_perm`: a superuser without the role is refused);
    `StepUpRequired` without a fresh second factor. The adapter states the step-up; the
    service never sees the factor."""
    if not holds_permission(actor, FINANCE_PERMISSION):
        raise FinanceRequired("Only the Finance and payments role resolves a stale reversal.")
    if step_up is None:
        raise StepUpRequired("Resolving a stale reversal needs a fresh second-factor check.")
    if ctx.actor_id != actor.pk:
        raise PermissionDenied("The audit context must be the acting staff member's own.")
    ref = provider_ref.strip()
    _check_outcome(outcome, ref)
    note = " ".join(reason.split())
    if not note or len(note) > REASON_MAX:
        raise RefundRefused(f"give the reason (what the dashboard shows), {REASON_MAX} max")
    moment = now or timezone.now()
    # The read-back is a network call: made before the locks, never under them. While the
    # refund is stale the sweep makes no call, so nothing can reverse between it and the lock;
    # a call made just before it went stale is caught by `CALL_SETTLE_MARGIN` below.
    checked = _check_at_provider(refund, outcome, ref)
    with transaction.atomic():
        locked = _locked_refund(refund.idempotency_key)
        if not _is_stale(locked, moment):
            raise RefundRefused("the transfer reversal of this refund is not stale")
        last_call = locked.reversal_last_call_at
        if last_call is not None and moment - last_call < CALL_SETTLE_MARGIN:
            raise RefundRefused(
                "a provider call for this reversal may still be in flight; try again in "
                f"{int(CALL_SETTLE_MARGIN.total_seconds() // 60)} minutes"
            )
        after: dict[str, object] = {
            VENDOR_FIELD: str(locked.vendor.public_id),
            "outcome": outcome,
            "role": "finance",
            "step_up": str(step_up),
            "provider_checked": checked,
            "reason_length": len(note),
            "reason_sha256": hashlib.sha256(note.encode()).hexdigest(),
            "reversal_call_started_at": locked.reversal_call_started_at,
            "transfer_reversed": locked.transfer_reversed,
        }
        if outcome == STALE_REVERSED:
            _refuse_ref_held(locked, ref)
            after["reversal_ref"] = ref
        else:
            after["old_key"] = reversal_key(locked)
            locked.reversal_rearms += 1
            after["new_key"] = reversal_key(locked)
        changes = ChangeSet()
        changes.create(REFUND_MODEL, str(locked.public_id), after)
        if dry_run:
            return changes
        if outcome == STALE_REVERSED:  # step 3 of the retry: the provider's answer, committed
            locked.reversal_pending = False
            locked.reversal_refs = [ref]
            locked.reversal_record_pending = True
        locked.reversal_call_started_at = None
        locked.reversal_stale_alerted_at = None  # a re-armed call that goes stale is alerted anew
        locked.save(
            update_fields=[
                "reversal_pending",
                "reversal_refs",
                "reversal_record_pending",
                "reversal_call_started_at",
                "reversal_rearms",
                "reversal_stale_alerted_at",
            ]
        )
        audit_changes(changes, ctx=ctx, action=REFUND_REVERSAL_RESOLVED)
        if outcome == STALE_REVERSED:  # step 4: the link and the done entry, as the sweep does
            # strict: a reference typed by staff that the ledger refuses (a race past the check
            # above) rolls the whole resolution back instead of finishing it unlinked
            _record_reversal(locked.idempotency_key, ctx, strict=True)
    return changes


def _check_at_provider(refund: Refund, outcome: str, ref: str) -> bool:
    """The provider read-back of the refund's transfer (PAY.9). True when it was checked.

    - `STALE_NOT_REVERSED` is refused when the provider cannot be read back (it lacks the
      optional `ReversalReader` capability, or the read fails), and when it shows a reversal of
      the refund's amount that the ledger does not hold: the lost answer of a call that did
      reverse. A re-arm then would reverse a second time.
    - `STALE_REVERSED` is refused when the read-back does not show `ref` on the transfer for the
      refund's amount; without a reader the reference is taken on the staff member's word (and
      audited as unchecked); a failed read is refused."""
    if outcome not in STALE_OUTCOMES:
        return False
    transfer = _transfer_ref(refund.vendor_order)
    try:
        payment = _payment_of(refund.vendor_order.order)
        provider = registry.get_provider(payment.provider)
    except (registry.UnknownProvider, RefundRefused) as error:
        raise RefundRefused("the payment provider of this refund is not available") from error
    reader = getattr(provider, "list_transfer_reversals", None)
    if not transfer or not callable(reader):
        if outcome == STALE_NOT_REVERSED:
            raise RefundRefused(
                "the provider cannot read back the reversals of this transfer, so a re-arm "
                "cannot be shown safe: record the reversal it shows, or reconcile by hand"
            )
        return False
    try:
        shown: Sequence[ReversalRecord] = reader(transfer_ref=transfer)
    except ProviderError as error:
        raise RefundRefused("could not read back the reversals from the provider") from error
    amount, currency, mine = (
        refund.transfer_reversed,
        payment.currency.upper(),
        str(refund.public_id),
    )

    def may_be_this_refunds(r: ReversalRecord) -> bool:
        """Blocking a re-arm: tagged with this refund (every call sends `metadata[refund]`), or
        an untagged one (made before the tag, or by hand on the dashboard) of the refund's
        amount and currency, whatever its date. No date bound here: the first call of a
        direct refund reaches the provider before the refund row exists, so its reversal can
        be older than `refund.created_at`."""
        if r.currency.upper() != currency:
            return False
        if r.refund_ref:
            return r.refund_ref == mine
        return bool(r.amount == amount)

    if outcome == STALE_REVERSED:
        match = next((r for r in shown if r.ref == ref), None)
        if match is None:
            raise RefundRefused("the provider does not show this reversal on the transfer")
        if match.refund_ref and match.refund_ref != mine:
            raise RefundRefused("the provider shows this reversal for another refund")
        if match.amount != amount or match.currency.upper() != currency:
            raise RefundRefused(
                f"the provider shows this reversal for another amount ({match.amount} "
                f"{match.currency}, the refund took back {amount} {currency})"
            )
        if not match.refund_ref:
            _check_untagged_claim(refund, match)
        return True
    recorded = _recorded_refs({r.ref for r in shown})
    if any(may_be_this_refunds(r) and r.ref not in recorded for r in shown):
        raise RefundRefused(
            "the provider shows a reversal for this refund that the ledger does not hold: "
            "record it as reversed instead of re-arming"
        )
    return True


# PAY.9: the migration shipped with the reversal tag. Its `applied` time, recorded by Django in
# each environment when the deploy ran it (before the new code serves), is the cutoff of the
# untagged fallback: a reversal made after it carries the tag.
TAG_MIGRATION = ("ledger", "0011_refund_reversal_rearms")
# How much older than its refund row a refund's own reversal can be: a direct refund calls the
# provider (the refund, then the reversal, each up to the client's 20 s timeout) before it saves
# the row, the provider's `created` is cut to whole seconds, and the two clocks may differ a
# little. Two minutes covers all of it with room; a deferred refund saves its row first.
CLAIM_MARGIN = dt.timedelta(minutes=2)


def _tag_cutoff() -> dt.datetime | None:
    """When the reversal tag was deployed here (None: unknown, so no untagged claim passes)."""
    app, name = TAG_MIGRATION
    found = MigrationRecorder.Migration.objects.filter(app=app, name=name)
    applied: dt.datetime | None = found.values_list("applied", flat=True).first()
    return applied


def _check_untagged_claim(refund: Refund, reversal: ReversalRecord) -> None:
    """Staff claim an untagged reversal for `refund`: only one made before the tag was deployed
    (`_tag_cutoff`; after it every call is tagged, so an untagged one is a hand-made dashboard
    reversal), no earlier than `CLAIM_MARGIN` before the refund row, and one that no other
    refund still pending on the same transfer, for the same amount and created no later than
    `CLAIM_MARGIN` after it, could own. Two stale refunds A and B of one amount would otherwise
    let staff give A's reversal to B, and A's re-arm would then reverse again."""
    cutoff = _tag_cutoff()
    if cutoff is None or reversal.created_at >= cutoff:
        raise RefundRefused(
            "this reversal carries no refund tag and was made after the tag was deployed: "
            "it cannot be tied to this refund; reconcile it by hand"
        )
    if reversal.created_at < refund.created_at - CLAIM_MARGIN:
        raise RefundRefused("the provider made this reversal before the refund was asked for")
    rivals = Refund.objects.filter(
        vendor_order=refund.vendor_order,
        reversal_pending=True,
        transfer_reversed=refund.transfer_reversed,
        created_at__lte=reversal.created_at + CLAIM_MARGIN,
    ).exclude(pk=refund.pk)
    if rivals.exists():
        raise RefundRefused(
            "this untagged reversal could belong to another pending refund of the same amount "
            "on this transfer; reconcile them by hand"
        )


def _recorded_refs(refs: set[str]) -> set[str]:
    """The ones of `refs` the ledger or a refund already holds (an entry's own reference, a
    link, or a confirmed answer still waiting for its record)."""
    entries = LedgerEntry.objects.filter(external_ref__in=refs)
    links = EntryExternalRef.objects.filter(external_ref__in=refs)
    held = set(entries.values_list("external_ref", flat=True))
    held |= set(links.values_list("external_ref", flat=True))
    held |= {ref for ref in refs if Refund.objects.filter(reversal_refs__contains=[ref]).exists()}
    return held


def _check_outcome(outcome: str, ref: str) -> None:
    if outcome not in STALE_OUTCOMES:
        raise RefundRefused(f"unknown outcome {outcome!r}; use one of {STALE_OUTCOMES}")
    if outcome == STALE_REVERSED and not 0 < len(ref) <= services.EXTERNAL_REF_MAX:
        raise RefundRefused("a reversal the provider made needs its reference (1-128 characters)")
    if outcome == STALE_NOT_REVERSED and ref:
        raise RefundRefused("a reversal the provider did not make has no reference")


def _refuse_ref_held(refund: Refund, ref: str) -> None:
    """The reference must be able to finish THIS refund: its reversal line exists, has no
    reference of its own and no link yet. One provider reversal answers one reversal line, so a
    reference already recorded is refused too, before anything is written: by the same rule the
    read-back uses (`_recorded_refs`: an entry's own reference, the transfer's included, a link,
    or another refund's confirmed answer still waiting for its record), so the two never
    disagree. The refund being resolved holds no reference of its own: it is stale, so its
    reversal is still pending and no answer was committed."""
    line = LedgerEntry.objects.filter(
        idempotency_key=_line_key(refund, engine.TRANSFER_REVERSAL)
    ).first()
    if line is None or line.external_ref or EntryExternalRef.objects.filter(entry=line).exists():
        raise RefundRefused("this refund has no reversal line waiting for a provider reference")
    if _recorded_refs({ref}):
        raise RefundRefused("this provider reference is already recorded in the ledger")


def _line_key(refund: Refund, kind: str) -> str:
    return f"refund:{refund.public_id}:{kind}"


def _link_reversal_ref(
    refund: Refund, refs: Sequence[str], ctx: AuditContext, *, strict: bool = False
) -> None:
    """PAY.8: the reversal line was posted without a reference when the first reversal failed;
    tie it to the reference the retry got (the first, as `_write_lines` stores it). The line is
    append-only, so it is linked, never edited.

    The provider has already reversed by now, so a link the ledger refuses (a reference linked
    elsewhere, one too long) must not undo the cleared flag: that would make the sweep call the
    provider again, past its key window, and risk a second reversal. The refusal rolls back only
    the link, is audited and alerted for staff, and the refund is done."""
    line = LedgerEntry.objects.filter(
        idempotency_key=_line_key(refund, engine.TRANSFER_REVERSAL)
    ).first()
    if not refs or line is None or line.external_ref:
        return
    try:
        with transaction.atomic():
            services.link_external_ref(line, refs[0], ctx=ctx)
    except (engine.IdempotencyConflict, engine.InvalidEntry) as error:
        if strict:
            raise RefundRefused(
                "this provider reference is already linked in the ledger"
            ) from error
        refused = ChangeSet()
        refused.create(
            REFUND_MODEL,
            str(refund.public_id),
            {
                VENDOR_FIELD: str(refund.vendor.public_id),
                "entry": str(line.public_id),
                "reversal_refs": list(refs),
                "error": type(error).__name__,
            },
        )
        audit_changes(refused, ctx=ctx, action=REFUND_REVERSAL_LINK_REFUSED)
        raise_alert(
            Alert(
                f"refund-reversal-link:{refund.public_id}",
                "A transfer reversal succeeded but the ledger refused its provider reference; "
                "staff must check the link (the provider is not called again)",
                {
                    "refund": str(refund.public_id),
                    "order": refund.vendor_order.order.number,
                    "error": type(error).__name__,
                },
            )
        )


def retry_pending_reversals() -> int:
    """The sweep: finish each refund left pending after the provider refund (its transfer
    reversal, the ledger record of a confirmed reversal, its order states); returns how many
    cleared. Each refund is on its own: an unexpected error on one rolls back the step it was
    in, is logged, audited and alerted, and the sweep goes on with the next. A reversal the
    provider confirmed stays committed whatever fails after it, so the next run only repairs
    the ledger record and never calls the provider again."""
    keys = list(Refund.objects.filter(PENDING_WORK).values_list("idempotency_key", flat=True))
    cleared = 0
    for key in keys:
        try:
            cleared += _finish_pending(key)
        except Exception as error:
            _flag_retry_failed(key, error)
    return cleared


def _flag_retry_failed(key: str, error: Exception, *, now: dt.datetime | None = None) -> None:
    """Audit and alert a refund the sweep could not finish. Only the error's type is kept: its
    message may quote provider data. The same error on the same refund is audited once per
    alert repeat window, not on every run of the sweep. A failing alert is logged, never raised:
    the sweep goes on with the next refund."""
    refund = (
        Refund.objects.select_related("vendor", "vendor_order__order")
        .filter(idempotency_key=key)
        .first()
    )
    if refund is None:
        logger.error("pending refund retry failed (%s); the refund is gone", type(error).__name__)
        return
    logger.error("pending refund %s retry failed (%s)", refund.public_id, type(error).__name__)
    window = _alert_window()
    already = AuditLog.objects.filter(
        action=REFUND_REVERSAL_RETRY_FAILED,
        target_model=REFUND_MODEL,
        target_key=str(refund.public_id),
        after__error=type(error).__name__,
        created_at__gte=(now or timezone.now()) - window,
    ).exists()
    if not already:
        ctx = AuditContext(actor_label="system:refund-reversal", source=AuditLog.Source.SYSTEM)
        flagged = ChangeSet()
        flagged.create(
            REFUND_MODEL,
            str(refund.public_id),
            {VENDOR_FIELD: str(refund.vendor.public_id), "error": type(error).__name__},
        )
        audit_changes(flagged, ctx=ctx, action=REFUND_REVERSAL_RETRY_FAILED)
    try:
        raise_alert(
            Alert(
                f"refund-retry-failed:{refund.public_id}",
                "The sweep could not finish a pending refund; it stays pending and is retried",
                {
                    "refund": str(refund.public_id),
                    "order": refund.vendor_order.order.number,
                    "error": type(error).__name__,
                },
            )
        )
    except Exception as alert_error:  # the alert channel is down: never stop the sweep here
        # the type only: the message may quote provider data
        logger.error(
            "alert for pending refund %s failed (%s)", refund.public_id, type(alert_error).__name__
        )


@dataclass(frozen=True)
class _Figures:
    commission_reversal: Decimal
    payment_fee_reversal: Decimal
    refund_fee: Decimal


@dataclass(frozen=True)
class _Transfer:
    ref: str
    remaining: Decimal


def _figures(
    sub: VendorOrder,
    snapshot: dict[str, object],
    gross: Decimal,
    provider_cost: Decimal,
    rule: RefundFeeRule,
    exclusion: FeeExclusion | None,
    reverse: bool,
    commission_back: Decimal | None = None,
    exclude: int | None = None,
) -> _Figures:
    """`refund_lines` for this event, the reversals capped so that all the events of the package
    together never give back more than the commission and collection cost it paid. An amendment
    passes `commission_back` (its recompute's commission delta) in place of the pro rata. The
    event that refunds the rest of the package gives back all that is left of both."""
    str_snapshot = {k: str(v) for k, v in snapshot.items()}
    moved = _group(sub, MOVED).exclude(pk=exclude) if exclude else _group(sub, MOVED)
    lines = refund_lines(
        str_snapshot,
        RefundEvent(gross, provider_cost, exclusion),
        goods_net=sub.goods_net,
        gross_paid=sub.gross_total,
        refund_fee_rule=rule,
        shipping_net=sub.shipping_net,
        refunded_before=_sum(moved, "refunded_gross"),  # cumulative: the last takes the rest
    )
    paid = compute_commission(
        str_snapshot,
        goods_net=sub.goods_net,
        gross_paid=sub.gross_total,
        shipping_net=sub.shipping_net,
    )
    commission_left = max(ZERO, paid.commission - _sum(moved, "commission_reversal"))
    fee_left = max(ZERO, paid.payment_fee - _sum(moved, "payment_fee_reversal"))
    # Lane-a decision on #564: an amendment's commission delta is a price correction, given
    # back whatever `reverse_fees_on_vendor_refund` says.
    amended = None if commission_back is None else min(commission_back, commission_left)
    if not reverse:
        return _Figures(amended if amended is not None else ZERO, ZERO, lines.refund_fee)
    if round_line(_sum(moved, "refunded_gross") + gross) >= sub.gross_total:
        return _Figures(commission_left, fee_left, lines.refund_fee)
    return _Figures(
        amended if amended is not None else min(lines.commission_reversal, commission_left),
        min(lines.payment_fee_reversal, fee_left),
        lines.refund_fee,
    )


def _transfer_of(sub: VendorOrder) -> _Transfer | None:
    """The vendor's transfer of this package and what the provider can still take back from it,
    or None when no transfer was made (it is pending, or never was due): then there is nothing to
    reverse and the pending transfer is reduced instead (`settlement.transferable_net`)."""
    entry = LedgerEntry.objects.filter(idempotency_key=settlement.key(sub, engine.TRANSFER)).first()
    if entry is None or not entry.external_ref:
        return None
    reversed_so_far = _sum(
        LedgerEntry.objects.filter(vendor_order=sub, kind=engine.TRANSFER_REVERSAL), "amount"
    )
    return _Transfer(entry.external_ref, round_line(-entry.amount - reversed_so_far))


def _reversal_amount(planned: _Figures, gross: Decimal, transfer: _Transfer | None) -> Decimal:
    """What the reverse transfer takes back: the vendor's share of the refunded gross (gross minus
    the reversed commission and collection cost), never more than the transfer still holds."""
    if transfer is None:
        return ZERO
    share = round_line(gross - planned.commission_reversal - planned.payment_fee_reversal)
    return max(ZERO, min(share, transfer.remaining))


def _write_lines(
    sub: VendorOrder,
    refund: Refund,
    refund_ref: str,
    reversal_refs: Sequence[str],
    transfer: _Transfer | None,
    ctx: AuditContext,
) -> None:
    rows: list[tuple[str, Decimal, str, str]] = [
        (engine.REFUND, -refund.refunded_gross, "refund to the buyer", refund_ref),
        (
            engine.COMMISSION_REVERSAL,
            refund.commission_reversal,
            "commission given back on the refunded share",
            "",
        ),
        (
            engine.PAYMENT_FEE_REVERSAL,
            refund.payment_fee_reversal,
            "collection cost given back on the refunded share",
            "",
        ),
        (
            engine.REFUND_FEE,
            -refund.refund_fee,
            "refund fee: provider cost plus surcharge, rounded up (charged to the vendor)",
            "",
        ),
        (
            engine.TRANSFER_REVERSAL,
            refund.transfer_reversed,
            "vendor share taken back from its transfer",
            reversal_refs[0] if reversal_refs else "",
        ),
    ]
    suffix = f" (amendment {refund.amendment.public_id})" if refund.amendment is not None else ""
    for kind, amount, memo, external in rows:
        if amount == 0:
            continue
        memo = f"{memo}{suffix}" if suffix else memo
        services.record_entry(
            sub.vendor,
            kind=kind,
            amount=amount,
            idempotency_key=_line_key(refund, kind),
            ctx=ctx,
            vendor_order=sub,
            source_ref=sub.order.number,
            external_ref=external,
            gateway_account=payments_settlement.ready_account_ref(sub)
            if kind == engine.TRANSFER_REVERSAL
            else "",
            memo=memo,
        )


def mark_refunded_outside(
    vendor_order: VendorOrder,
    selection: RefundSelection,
    *,
    request_id: str,
    actor: object,
    ctx: AuditContext,
    declared_date: dt.date,
    declared_method: str,
    reason: str = "",
    dry_run: bool = False,
) -> RefundChangeSet:
    """The vendor marks that it refunded the buyer OUTSIDE the platform (D-41 channel 2).

    Moves nothing: no ledger line, no provider call, no state change, no change of what the
    platform reports for DAC7. Requires the declared refund date (not in the future) and method;
    refused when the operator setting `vendors_may_refund_outside` is off. The platform is not
    liable for the refund; the audit entry says so. The `orders` action on the vendor is needed."""
    if not has_vendor_permission(actor, vendor_order.vendor, "orders"):  # type: ignore[arg-type]
        raise PermissionDenied("Only a member of the vendor can mark its refunds.")
    _check_request_id(request_id)
    method = declared_method.strip()
    if not method or len(method) > METHOD_MAX:
        raise RefundRefused("the refund method is required (at most 64 characters)")
    if declared_date > timezone.localdate(timezone=business_tz()):
        raise RefundRefused("the refund date cannot be in the future")
    if len(reason) > REASON_MAX:
        raise RefundRefused("the reason is too long")
    key = f"refund-outside:{vendor_order.public_id}:{request_id}"
    result = RefundChangeSet()
    with transaction.atomic():
        sub = _lock(vendor_order)
        _check_paid(sub)
        if not current_operator().vendors_may_refund_outside:
            raise RefundRefused("this platform does not allow refunds outside the platform")
        if _replay(sub, key, RefundChannel.OUTSIDE_PLATFORM, selection):
            return result
        outside = (RefundChannel.OUTSIDE_PLATFORM,)
        gross = _gross_of(sub, selection, outside)
        marked = _sum(_group(sub, outside), "refunded_gross")
        if gross > round_line(sub.gross_total - marked):
            raise RefundRefused("the mark exceeds what is left of the vendor order")
        refund = Refund(
            vendor=sub.vendor,
            vendor_order=sub,
            channel=RefundChannel.OUTSIDE_PLATFORM,
            idempotency_key=key,
            request=_stored(sub, selection, outside).snapshot(),
            refunded_gross=gross,
            declared_date=declared_date,
            declared_method=method,
            reason=reason,
            created_by=ctx.actor_label[:128],
        )
        result.create(
            REFUND_MODEL,
            str(refund.public_id),
            _created(
                refund,
                {
                    "platform_liable": False,
                    "ledger_movement": False,
                    "dac7_consideration_changed": False,
                },
            ),
        )
        if dry_run:
            return result
        refund.save()
        orders_amendments.supersede_open_amendment(sub, cause="refund", ctx=ctx)
        audit_changes(result, ctx=ctx, action=REFUND_MARKED_OUTSIDE)
        result.refund = refund
    return result


__all__ = [
    "FinanceRequired",
    "InvalidRefundRequest",
    "RefundChangeSet",
    "RefundFailed",
    "RefundRefused",
    "RefundSelection",
    "StaffRequired",
    "StepUpRequired",
    "alert_refunds_near_due",
    "mark_refunded_outside",
    "refund_amendment",
    "refund_by_platform",
    "refund_rest_of_package",
    "refund_through_platform",
    "resolve_stale_reversal",
    "retry_pending_reversals",
    "reversal_key",
    "submit_pending_refund",
    "submit_pending_refunds",
]
