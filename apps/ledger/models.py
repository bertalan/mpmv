"""The append-only vendor ledger (VEN.4, spec 04)."""

import uuid
from typing import Any, ClassVar

from django.db import models
from django.utils import timezone

from apps.core.fields import MoneyField
from apps.core.models import PlatformOperator
from apps.orders.models import OrderAmendment, VendorOrder
from apps.vendors.models import Vendor
from apps.vendors.scoping import VendorScopedManager

from . import engine


class LedgerKind(models.TextChoices):
    SALE = engine.SALE, "Sale"
    SHIPPING = engine.SHIPPING, "Shipping"
    COMMISSION = engine.COMMISSION, "Commission"
    PAYMENT_FEE = engine.PAYMENT_FEE, "Payment fee"
    REFUND = engine.REFUND, "Refund"
    COMMISSION_REVERSAL = engine.COMMISSION_REVERSAL, "Commission reversal"
    PAYMENT_FEE_REVERSAL = engine.PAYMENT_FEE_REVERSAL, "Collection cost reversal"
    TRANSFER_REVERSAL = engine.TRANSFER_REVERSAL, "Transfer reversal"
    REFUND_FEE = engine.REFUND_FEE, "Refund fee"
    ADJUSTMENT = engine.ADJUSTMENT, "Adjustment"
    PAYOUT = engine.PAYOUT, "Payout"
    TRANSFER = engine.TRANSFER, "Transfer"
    PLAN_FEE = engine.PLAN_FEE, "Plan fee"
    BUNDLE_DISCOUNT_VENDOR_FUNDED = (
        engine.BUNDLE_DISCOUNT_VENDOR_FUNDED,
        "Bundle discount funded by the vendor",
    )
    BUNDLE_DISCOUNT_PLATFORM_FUNDED = (
        engine.BUNDLE_DISCOUNT_PLATFORM_FUNDED,
        "Bundle discount funded by the platform",
    )


class LedgerEntry(models.Model):
    """One signed movement of a vendor's balance: positive credits the vendor, negative debits it.

    Append-only: the database refuses UPDATE and DELETE (trigger, migration 0002) and `save` and
    `delete` refuse them too. A mistake is corrected by a new `adjustment` entry, never an edit.
    `balance_after` is the vendor's running balance including this entry; the database computes it
    on insert under a per-vendor lock, so it is right whatever wrote the row. Written by
    `services.record_entry`. The ledger is an operational record, not accounting (spec 04).
    """

    vendor_scope: ClassVar[str] = "vendor"
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="ledger_entries")
    vendor_order = models.ForeignKey(
        VendorOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="ledger_entries"
    )
    kind = models.CharField(max_length=32, choices=LedgerKind.choices)
    amount = MoneyField()
    currency = models.CharField(max_length=3, default=engine.CURRENCY)
    balance_after = MoneyField(editable=False, default=0)
    platform_entity = models.ForeignKey(
        PlatformOperator, on_delete=models.PROTECT, related_name="ledger_entries"
    )
    idempotency_key = models.CharField(max_length=128, unique=True)
    # Plain references, no foreign keys: the refund or order snapshot id the entry comes from,
    # and the provider's id (tr_, po_, re_) with the account that moved the money.
    source_ref = models.CharField(max_length=128, blank=True)
    external_ref = models.CharField(max_length=128, blank=True)
    gateway_account = models.CharField(max_length=128, blank=True)
    created_by = models.CharField(max_length=128, blank=True)  # the audit actor label
    memo = models.TextField(blank=True)

    objects = VendorScopedManager()

    class Meta:
        ordering = ["id"]
        verbose_name_plural = "ledger entries"
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(amount=0), name="ledger_entry_amount_not_zero"
            ),
        ]
        indexes = [models.Index(fields=["vendor", "id"], name="ledger_entry_vendor_idx")]

    def __str__(self) -> str:
        return f"{self.kind} {self.amount} {self.currency} ({self.vendor_id})"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise PermissionError("LedgerEntry is append-only")
        super().save(*args, **kwargs)
        self.refresh_from_db(fields=["balance_after"])  # set by the insert trigger

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise PermissionError("LedgerEntry is append-only")


class EntryExternalRef(models.Model):
    """The provider reference of a `transfer_reversal` entry learned after it was posted (PAY.8).

    A refund whose first transfer reversal failed posts the reversal line without a reference;
    the retry that succeeds later cannot edit that line (append-only), so it writes this link in
    its own transaction. Read the reference through `services.effective_external_ref`, never
    from the audit log. Append-only like the ledger: the database refuses UPDATE and DELETE and
    accepts a link only to a reversal entry without its own reference (migration 0008); `save`
    and `delete` refuse changes too. Written by `services.link_external_ref` and the backfill
    (migration 0009) only.
    """

    class Origin(models.TextChoices):
        RETRY = "retry", "Written by the successful retry"
        BACKFILL = "backfill", "Backfilled from the audit trail"

    vendor_scope: ClassVar[str] = "entry__vendor"
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    entry = models.OneToOneField(
        LedgerEntry, on_delete=models.PROTECT, related_name="late_external_ref"
    )
    external_ref = models.CharField(max_length=128)
    origin = models.CharField(max_length=16, choices=Origin.choices, default=Origin.RETRY)
    recorded_at = models.DateTimeField(default=timezone.now)

    objects = VendorScopedManager()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(external_ref=""), name="ledger_entry_external_ref_not_empty"
            ),
            # One provider reversal answers one refund's one reversal line, so a reference
            # links at most one entry; a second use is a conflict, never a second link.
            models.UniqueConstraint(
                fields=["external_ref"], name="ledger_entry_external_ref_unique"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.external_ref} ({self.entry_id})"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise PermissionError("EntryExternalRef is append-only")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise PermissionError("EntryExternalRef is append-only")


class RefundChannel(models.TextChoices):
    THROUGH_PLATFORM = "through_platform", "Seller refund through the platform"
    OUTSIDE_PLATFORM = "outside_platform", "Seller refund outside the platform (mark only)"
    PLATFORM_INITIATED = "platform_initiated", "Platform-initiated refund"


class FeeExclusionReason(models.TextChoices):
    """Why a refund event carries no refund fee besides a platform error (L-10, its own flag).
    Set by the amendment refund and package-cancellation services only, never from a form field
    or an API field."""

    NONE = "", "None"
    CUSTOMER_REQUESTED_AMENDMENT = (
        "customer_requested_amendment",
        "Amendment the customer asked for (no refund fee)",
    )
    CUSTOMER_REQUESTED_CANCELLATION = (
        "customer_requested_cancellation",
        "Package cancelled by staff because the customer asked (no refund fee)",
    )


class Refund(models.Model):
    """One refund event of a vendor order (PAY.4, D-05, D-41): the record the ledger lines and
    the provider refund of that event hang from.

    `through_platform` and `platform_initiated` rows moved money (provider refund, ledger lines);
    their amounts count against the vendor order's gross. `outside_platform` is only the vendor's
    mark with its declared date and method: it moves nothing, the platform is not liable for it
    and the DAC7 consideration is unchanged. Rows are never edited (but the `*_pending` flags
    clear); a mistake is a new event.
    Written by `apps.ledger.refunds` only; the idempotency key is the caller's request id.
    """

    vendor_scope: ClassVar[str] = "vendor"
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="refunds")
    vendor_order = models.ForeignKey(VendorOrder, on_delete=models.PROTECT, related_name="refunds")
    channel = models.CharField(max_length=24, choices=RefundChannel.choices)
    cause = models.CharField(max_length=32, blank=True)  # platform-initiated: the D-41 case
    idempotency_key = models.CharField(max_length=128, unique=True)
    # What was asked: {"mode": "line" | "quantity" | "amount", "lines": [{"line": id, "qty": n}]}
    request = models.JSONField(default=dict)
    refunded_gross = MoneyField()
    commission_reversal = MoneyField(default=0)
    payment_fee_reversal = MoneyField(default=0)
    refund_fee = MoneyField(default=0)
    provider_cost = MoneyField(default=0)
    transfer_reversed = MoneyField(default=0)
    provider_refund_ref = models.CharField(max_length=128, blank=True)
    # The provider refunded the buyer but taking the vendor's share back failed: the sweep retries
    # the reversal under the same key until it clears (changed after the insert, like the next).
    reversal_pending = models.BooleanField(default=False)
    # PAY.8: when a call that may have reversed under this refund's provider key was first made
    # and not yet confirmed (the failed first attempt, or a retry committed as "in flight" before
    # the provider call). The provider keeps a key about 24 hours: past `RETRY_WINDOW` the sweep
    # never calls again, it alerts staff, so a lost answer can never become a second reversal.
    reversal_call_started_at = models.DateTimeField(null=True, blank=True)
    # PAY.8: the provider confirmed the retried reversal (its references are kept here, committed
    # right after the call) but its ledger record (the done audit entry, the reference link) is
    # still to write: a ledger-side repair that never calls the provider again.
    reversal_refs = models.JSONField(default=list, blank=True)
    reversal_record_pending = models.BooleanField(default=False)
    # PAY.9: how many times staff re-armed a stale reversal the provider did not make; each
    # re-arm gives the retry a new provider key (`refunds.reversal_key`), never the expired one.
    reversal_rearms = models.PositiveSmallIntegerField(default=0)
    # PAY.9: the latest provider call that may have reversed (`reversal_call_started_at` keeps
    # the first): a staff resolution waits for it to settle (`refunds.CALL_SETTLE_MARGIN`).
    reversal_last_call_at = models.DateTimeField(null=True, blank=True)
    # PAY.8: when staff were last alerted that the reversal is stale (once per alert window).
    reversal_stale_alerted_at = models.DateTimeField(null=True, blank=True)
    # The refund and its lines are recorded but the order states were not rolled forward (a
    # deadlock, a refused transition): the sweep or a replay applies them.
    states_pending = models.BooleanField(default=False)
    # L-10: set by platform staff only; the reason is required.
    platform_error = models.BooleanField(default=False)
    platform_error_reason = models.TextField(blank=True)
    # Outside the platform (D-41): the vendor's own statement.
    declared_date = models.DateField(null=True, blank=True)
    declared_method = models.CharField(max_length=64, blank=True)
    reason = models.TextField(blank=True)
    created_by = models.CharField(max_length=128, blank=True)  # the audit actor label
    # ORD.20: the amendment whose decrease this refund is (null for every other refund).
    amendment = models.ForeignKey(
        OrderAmendment,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="refunds",
    )
    # ORD.20, owner 2026-11-16: no refund fee for an amendment the customer asked for.
    fee_exclusion_reason = models.CharField(
        max_length=32, blank=True, choices=FeeExclusionReason.choices
    )
    # Art. 61 c. 4 Codice del consumo (joint opinion 2026-11-16): an amendment or cancel-the-rest
    # refund is due within 14 days of the event; never 30. Staff are alerted 4 days before.
    due_by = models.DateTimeField(null=True, blank=True)
    provider_status = models.CharField(max_length=24, blank=True)
    # ORD.20: recorded with the change, not yet taken by the provider (submitted right after the
    # change commits; the sweep retries until the provider takes it).
    submission_pending = models.BooleanField(default=False)
    # When staff were alerted that the refund is close to `due_by` (4 days before) and when it
    # passed it unconfirmed: each alert goes once.
    due_alerted_at = models.DateTimeField(null=True, blank=True)
    overdue_alerted_at = models.DateTimeField(null=True, blank=True)
    succeeded_at = models.DateTimeField(null=True, blank=True)

    objects: ClassVar[VendorScopedManager["Refund"]] = VendorScopedManager()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(refunded_gross__gt=0), name="ledger_refund_gross_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(channel__in=RefundChannel.values),
                name="ledger_refund_channel_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(platform_error=True) | ~models.Q(platform_error_reason=""),
                name="ledger_refund_platform_error_needs_reason",
            ),
            models.CheckConstraint(
                condition=models.Q(channel="outside_platform")
                | (models.Q(declared_date__isnull=True) & models.Q(declared_method="")),
                name="ledger_refund_declared_only_outside",
            ),
            models.CheckConstraint(
                condition=~models.Q(channel="outside_platform")
                | (models.Q(declared_date__isnull=False) & ~models.Q(declared_method="")),
                name="ledger_refund_outside_needs_date_and_method",
            ),
            models.CheckConstraint(
                condition=models.Q(fee_exclusion_reason__in=FeeExclusionReason.values),
                name="ledger_refund_fee_exclusion_reason_valid",
            ),
            # Each exclusion only on the refund it belongs to: an amendment the customer asked
            # for, or a whole package cancelled by staff because the customer asked (ORD.20).
            models.CheckConstraint(
                condition=models.Q(fee_exclusion_reason="")
                | models.Q(
                    fee_exclusion_reason="customer_requested_amendment", amendment__isnull=False
                )
                | models.Q(
                    fee_exclusion_reason="customer_requested_cancellation",
                    cause="cancel_package",
                    amendment__isnull=True,
                ),
                name="ledger_refund_fee_exclusion_bound_to_its_refund",
            ),
            models.CheckConstraint(
                condition=models.Q(fee_exclusion_reason="") | models.Q(refund_fee=0),
                name="ledger_refund_fee_exclusion_means_no_fee",
            ),
            models.CheckConstraint(
                condition=models.Q(fee_exclusion_reason="") | models.Q(platform_error=False),
                name="ledger_refund_one_fee_exclusion",
            ),
        ]
        indexes = [models.Index(fields=["vendor_order", "id"], name="ledger_refund_order_idx")]

    def __str__(self) -> str:
        return f"{self.channel} {self.refunded_gross} ({self.vendor_order_id})"


class ReconciliationRun(models.Model):
    """One nightly ledger <-> provider reconciliation (VEN.8, spec 04 flow 5): the window it
    checked, its figures and its anomalies. Written once by `reconciliation.run_reconciliation`
    and never edited. It reports only: staff correct the ledger with a new `adjustment` entry.
    `ledger_net` and `provider_net` are the money sent to vendors minus the money taken back."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    provider = models.CharField(max_length=32)
    window_start = models.DateTimeField()
    window_end = models.DateTimeField()
    matched = models.PositiveIntegerField()
    pending = models.PositiveIntegerField()
    ledger_net = MoneyField()
    provider_net = MoneyField()

    class Meta:
        ordering = ["-window_end"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "window_end"], name="ledger_reconciliation_one_run_per_night"
            ),
            models.CheckConstraint(
                condition=models.Q(window_end__gt=models.F("window_start")),
                name="ledger_reconciliation_window_not_empty",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.provider} {self.window_start:%Y-%m-%d} - {self.window_end:%Y-%m-%d}"

    @property
    def is_clean(self) -> bool:
        return not self.anomalies.exists()


class ReconciliationAnomaly(models.Model):
    """One difference a run found (`reconciliation_engine.ANOMALY_KINDS`). `ledger_entries` holds
    the public ids of the ledger entries involved; an amount is None on the side that has none."""

    run = models.ForeignKey(ReconciliationRun, on_delete=models.PROTECT, related_name="anomalies")
    kind = models.CharField(max_length=40)
    ref = models.CharField(max_length=128, blank=True)
    ledger_entries = models.JSONField(default=list, blank=True)
    account_ref = models.CharField(max_length=128, blank=True)
    provider_account_ref = models.CharField(max_length=128, blank=True)
    ledger_amount = MoneyField(null=True, blank=True)
    provider_amount = MoneyField(null=True, blank=True)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name_plural = "reconciliation anomalies"

    def __str__(self) -> str:
        return f"{self.kind} {self.ref}"
