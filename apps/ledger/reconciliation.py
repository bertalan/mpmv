"""The nightly ledger <-> provider reconciliation (VEN.8, spec 04 flow 5): the service.

`run_reconciliation` reads the ledger's transfers and reversals and the provider's movements
(through the optional `TransferMovementReader` capability, never the provider's SDK), runs the
pure matcher (`reconciliation_engine`), stores a `ReconciliationRun` with its anomalies, audits
it and alerts staff when anything differs. It never writes a `LedgerEntry`.

The window is a business day, or the business days since the last run, so a night the job did
not run is caught up the next night: `[previous window_end, today's business midnight)`; the
first run checks yesterday. One run per provider and window: a rerun changes nothing.
"""

import datetime as dt
import logging
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.alerts import raise_alert
from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.models import AuditLog
from apps.core.opschecks import Alert
from apps.core.services import audit_changes, business_tz
from apps.payments import registry
from apps.payments.engine import (
    PaymentProvider,
    ProviderError,
    TransferMovement,
    TransferMovementReader,
)

from . import engine, services
from . import reconciliation_engine as rec
from .models import LedgerEntry, ReconciliationAnomaly, ReconciliationRun, Refund

logger = logging.getLogger(__name__)

RUN_MODEL = "ledger.reconciliationrun"
RECONCILIATION_RUN = "ledger.reconciliation_run"
ALERT_KEY = "ledger:reconciliation"
LISTED = 10  # provider references named in the alert
# Rows this long before the window are read too, only to match the window's rows: a transfer
# made just before midnight and recorded after it, or a reference posted again tonight.
LOOKBACK = dt.timedelta(days=3)
CTX = AuditContext(actor_label="job:ledger.reconcile_with_provider", source=AuditLog.Source.SYSTEM)


class ReconciliationUnavailable(Exception):
    """No provider is configured, or it cannot list its movements: nothing to reconcile with."""


def run_reconciliation(
    *,
    now: dt.datetime | None = None,
    provider: PaymentProvider | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Reconcile the nights since the last run up to today's business midnight (see the module
    docstring). Returns the run as one `create` change, or an empty ChangeSet when the window is
    already reconciled or the provider could not be read (staff are alerted; on a dry run the
    error is raised instead)."""
    moment = now or timezone.now()
    provider = provider or registry.configured_provider()
    if provider is None or not isinstance(provider, TransferMovementReader):
        raise ReconciliationUnavailable(getattr(provider, "code", "no provider configured"))
    local = moment.astimezone(business_tz(moment))
    window_end = dt.datetime(local.year, local.month, local.day, tzinfo=local.tzinfo)
    window_end = window_end.astimezone(dt.UTC)
    last = ReconciliationRun.objects.filter(provider=provider.code).first()
    if last is not None and last.window_end >= window_end:
        return ChangeSet()
    window_start = last.window_end if last is not None else window_end - dt.timedelta(days=1)
    since = window_start - LOOKBACK
    try:
        listed = provider.list_transfer_movements(since=since, until=moment)
        theirs = [_provider_row(m) for m in listed]
        result = rec.reconcile(
            _ledger_rows(since, moment, {m.ref for m in theirs}),
            theirs,
            window_start=window_start,
            window_end=window_end,
        )
    except (ProviderError, ValueError) as exc:
        if dry_run:  # a dry run alerts nobody: the caller sees the error
            raise
        raise_alert(
            Alert(
                f"{ALERT_KEY}-failed:{provider.code}",
                "The nightly ledger reconciliation with the payment provider could not run",
                {"window_start": window_start.isoformat(), "window_end": window_end.isoformat()},
            ),
            now=moment,
            exc=exc,
        )
        return ChangeSet()
    run = ReconciliationRun(
        provider=provider.code,
        window_start=window_start,
        window_end=window_end,
        matched=result.matched,
        pending=result.pending,
        ledger_net=_money(result.ledger_net_minor),
        provider_net=_money(result.provider_net_minor),
    )
    rows = [_anomaly_row(a) for a in result.anomalies]
    changes = ChangeSet()
    changes.create(RUN_MODEL, str(run.public_id), _snapshot(run, rows))
    if dry_run:
        return changes
    with transaction.atomic():
        run.save()
        for row in rows:
            row.run = run
        ReconciliationAnomaly.objects.bulk_create(rows)
        audit_changes(changes, ctx=CTX, action=RECONCILIATION_RUN)
    if rows:
        _alert(run, result.anomalies, moment)
    return changes


def _ledger_rows(
    since: dt.datetime, until: dt.datetime, provider_refs: set[str]
) -> list[rec.LedgerMovement]:
    """The ledger side, per the matcher's contract: the transfers and reversals recorded in
    `[since, until)`, whatever their date those the provider lists, and every reversal still
    pending at the provider (PAY.4)."""
    pending_keys = [
        _reversal_key(public_id)
        for public_id in Refund.objects.filter(reversal_pending=True).values_list(
            "public_id", flat=True
        )
    ]
    entries = list(
        LedgerEntry.objects.filter(kind__in=rec.KINDS)
        .filter(
            Q(created_at__gte=since, created_at__lt=until)
            | Q(external_ref__in=provider_refs)
            | Q(late_external_ref__external_ref__in=provider_refs)
            | Q(idempotency_key__in=pending_keys)
        )
        .select_related("late_external_ref")
    )
    reversed_orders = {e.vendor_order_id for e in entries if e.kind == engine.TRANSFER_REVERSAL}
    parents: dict[int | None, str] = {
        t.vendor_order_id: services.effective_external_ref(t)
        for t in LedgerEntry.objects.filter(
            kind=engine.TRANSFER, vendor_order_id__in=reversed_orders
        ).select_related("late_external_ref")
    }
    pending = set(pending_keys)
    return [
        rec.LedgerMovement(
            entry_id=str(e.public_id),
            kind=e.kind,
            ref=services.effective_external_ref(e),  # PAY.8: own or later-linked reference
            account_ref=e.gateway_account,
            amount=e.amount,
            currency=e.currency,
            recorded_at=e.created_at,
            transfer_ref=parents.get(e.vendor_order_id, "")
            if e.kind == engine.TRANSFER_REVERSAL
            else "",
            reversal_pending=e.idempotency_key in pending,
        )
        for e in entries
    ]


def _reversal_key(refund_public_id: object) -> str:
    """The key of a refund's `transfer_reversal` line, as `refunds._write_lines` writes it."""
    return f"refund:{refund_public_id}:{engine.TRANSFER_REVERSAL}"


def _provider_row(movement: TransferMovement) -> rec.ProviderMovement:
    return rec.ProviderMovement(
        ref=movement.ref,
        kind=str(movement.kind),
        account_ref=movement.account_ref,
        amount=movement.amount,
        currency=movement.currency,
        created_at=movement.created_at,
        transfer_ref=movement.transfer_ref,
    )


def _money(minor: int) -> Decimal:
    return Decimal(minor).scaleb(-2)


def _maybe_money(minor: int | None) -> Decimal | None:
    return None if minor is None else _money(minor)


def _anomaly_row(anomaly: rec.Anomaly) -> ReconciliationAnomaly:
    return ReconciliationAnomaly(
        kind=anomaly.kind,
        ref=anomaly.ref,
        ledger_entries=list(anomaly.ledger_entries),
        account_ref=anomaly.account_ref,
        provider_account_ref=anomaly.provider_account_ref,
        ledger_amount=_maybe_money(anomaly.ledger_minor),
        provider_amount=_maybe_money(anomaly.provider_minor),
        detail=anomaly.detail,
    )


def _snapshot(run: ReconciliationRun, rows: Iterable[ReconciliationAnomaly]) -> dict[str, Any]:
    fields = ("ref", "ledger_entries", "account_ref", "provider_account_ref", "detail")
    return {
        "provider": run.provider,
        "window_start": run.window_start,
        "window_end": run.window_end,
        "matched": run.matched,
        "pending": run.pending,
        "ledger_net": run.ledger_net,
        "provider_net": run.provider_net,
        "anomalies": [
            {
                "kind": row.kind,
                **{name: getattr(row, name) for name in fields},
                "ledger_amount": row.ledger_amount,
                "provider_amount": row.provider_amount,
            }
            for row in rows
        ],
    }


def _alert(run: ReconciliationRun, anomalies: tuple[rec.Anomaly, ...], moment: dt.datetime) -> None:
    counts: dict[str, int] = {}
    for anomaly in anomalies:
        counts[anomaly.kind] = counts.get(anomaly.kind, 0) + 1
    raise_alert(
        Alert(
            f"{ALERT_KEY}:{run.provider}:{run.window_end.date().isoformat()}",
            f"The nightly ledger reconciliation found {len(anomalies)} anomalies",
            {
                "run": str(run.public_id),
                "window_start": run.window_start.isoformat(),
                "window_end": run.window_end.isoformat(),
                "kinds": ", ".join(f"{kind}: {n}" for kind, n in counts.items()),
                "references": ", ".join(a.ref for a in anomalies[:LISTED] if a.ref),
            },
        ),
        now=moment,
    )
