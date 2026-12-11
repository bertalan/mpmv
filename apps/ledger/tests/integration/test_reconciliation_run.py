"""VEN.8 slice 2: the nightly ledger <-> provider reconciliation service, report and job.

The provider is the in-memory fake (the only payment double, through our interface). Ledger
entries are written now, so each run is placed a day later: its window is the business day of
the entries. Provider ids are built at run time, never realistic literals.
"""

import datetime as dt
import logging
import secrets
import string
from decimal import Decimal
from typing import Any

import pytest
from django.utils import timezone

from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.core.observability import redact_text
from apps.core.tasks import schedules
from apps.core.tests.factories import PlatformOperatorFactory
from apps.ledger import engine, reconciliation, services
from apps.ledger import reconciliation_engine as rec
from apps.ledger import tasks as ledger_tasks
from apps.ledger.models import LedgerEntry, ReconciliationRun, RefundChannel
from apps.ledger.tests.factories import (
    ReconciliationAnomalyFactory,
    ReconciliationRunFactory,
    RefundFactory,
)
from apps.orders.tests.factories import VendorOrderFactory
from apps.payments.engine import MovementKind, ProviderError, TransferMovement
from apps.payments.fake import FakePaymentProvider
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="system:test", source="system")
TOMORROW = dt.timedelta(days=1)


@pytest.fixture(autouse=True)
def operator() -> None:
    PlatformOperatorFactory.create(
        valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC), open_ended=True
    )


def ref(prefix: str) -> str:
    """A random provider id of letters only: random hex can look like an IBAN ("ad28" + 12
    characters) or a card number to the log redaction, which then hides it in the alert line."""
    return f"{prefix}_{''.join(secrets.choice(string.ascii_lowercase) for _ in range(16))}"


def test_the_test_ids_survive_the_alert_redaction() -> None:
    """The alert line names references after log redaction: a test id must never look like
    personal data to it (an IBAN, a card or VAT number), or the alert assertions flake."""
    ids = [ref("tr") for _ in range(500)]
    assert [i for i in ids if redact_text(f"references: {i}") != f"references: {i}"] == []


def transfer(vendor: Any, amount: str, provider_ref: str, account: str, **extra: Any) -> None:
    services.record_entry(
        vendor,
        kind=engine.TRANSFER,
        amount=-Decimal(amount),
        idempotency_key=ref("test-transfer"),
        ctx=CTX,
        external_ref=provider_ref,
        gateway_account=account,
        **extra,
    )


def movement(provider_ref: str, account: str, amount: str, **extra: Any) -> TransferMovement:
    fields: dict[str, Any] = {"kind": MovementKind.TRANSFER, "created_at": timezone.now()}
    fields.update(extra)
    return TransferMovement(
        provider_ref, account_ref=account, amount=Decimal(amount), currency="eur", **fields
    )


def alerts(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if reconciliation.ALERT_KEY in r.getMessage() and r.levelno == logging.ERROR
    ]


def test_a_clean_night_stores_a_report_without_anomalies_and_alerts_nobody(
    caplog: pytest.LogCaptureFixture,
) -> None:
    provider = FakePaymentProvider()
    vendor, tr, account = VendorFactory.create(), ref("tr"), ref("acct")
    transfer(vendor, "40.00", tr, account)
    provider.simulate_movement(movement(tr, account, "40.00"))

    changes = reconciliation.run_reconciliation(now=timezone.now() + TOMORROW, provider=provider)

    run = ReconciliationRun.objects.get()
    assert (run.matched, run.anomalies.count(), run.is_clean) == (1, 0, True)
    assert run.ledger_net == run.provider_net == Decimal("40.00")
    assert run.window_end - run.window_start == dt.timedelta(days=1)
    assert [c.op for c in changes.changes] == ["create"]
    assert AuditLog.objects.filter(action=reconciliation.RECONCILIATION_RUN).count() == 1
    assert not alerts(caplog)


def test_simulated_discrepancies_produce_report_rows_and_one_alert(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Done when: a missing transfer, an amount mismatch and an unknown provider movement."""
    provider = FakePaymentProvider()
    vendor, account = VendorFactory.create(), ref("acct")
    missing, mismatch, unknown = ref("tr"), ref("tr"), ref("tr")
    transfer(vendor, "25.00", missing, account)  # the provider never made it
    transfer(vendor, "30.00", mismatch, account)
    provider.simulate_movement(movement(mismatch, account, "31.50"))
    provider.simulate_movement(movement(unknown, account, "12.00"))  # no ledger entry

    reconciliation.run_reconciliation(now=timezone.now() + TOMORROW, provider=provider)

    run = ReconciliationRun.objects.get()
    rows = {a.kind: a for a in run.anomalies.all()}
    assert set(rows) == {rec.MISSING_AT_PROVIDER, rec.AMOUNT_MISMATCH, rec.MISSING_IN_LEDGER}
    assert rows[rec.MISSING_AT_PROVIDER].ref == missing
    assert rows[rec.MISSING_AT_PROVIDER].ledger_amount == Decimal("25.00")
    assert rows[rec.MISSING_AT_PROVIDER].provider_amount is None
    assert len(rows[rec.MISSING_AT_PROVIDER].ledger_entries) == 1
    assert (rows[rec.AMOUNT_MISMATCH].ledger_amount, rows[rec.AMOUNT_MISMATCH].provider_amount) == (
        Decimal("30.00"),
        Decimal("31.50"),
    )
    assert rows[rec.MISSING_IN_LEDGER].ref == unknown
    assert rows[rec.MISSING_IN_LEDGER].provider_account_ref == account
    assert not run.is_clean
    sent = alerts(caplog)
    assert len(sent) == 1
    assert "3 anomalies" in sent[0]
    assert unknown in sent[0]


def test_dry_run_returns_the_report_and_stores_audits_and_alerts_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    provider = FakePaymentProvider()
    provider.simulate_movement(movement(ref("tr"), ref("acct"), "9.00"))

    changes = reconciliation.run_reconciliation(
        now=timezone.now() + TOMORROW, provider=provider, dry_run=True
    )

    (change,) = changes.changes
    assert change.after is not None
    assert [a["kind"] for a in change.after["anomalies"]] == [rec.MISSING_IN_LEDGER]
    assert not ReconciliationRun.objects.exists()
    assert not AuditLog.objects.filter(action=reconciliation.RECONCILIATION_RUN).exists()
    assert not alerts(caplog)


def test_a_second_run_for_the_same_night_changes_nothing_and_the_next_starts_where_it_ended(
    caplog: pytest.LogCaptureFixture,
) -> None:
    provider = FakePaymentProvider()
    provider.simulate_movement(movement(ref("tr"), ref("acct"), "9.00"))
    night = timezone.now() + TOMORROW
    reconciliation.run_reconciliation(now=night, provider=provider)

    assert reconciliation.run_reconciliation(now=night, provider=provider).is_empty
    assert ReconciliationRun.objects.count() == 1
    assert len(alerts(caplog)) == 1

    reconciliation.run_reconciliation(now=night + 2 * TOMORROW, provider=provider)
    first, later = ReconciliationRun.objects.order_by("window_end")
    assert later.window_start == first.window_end  # missed nights are caught up, not skipped
    assert later.window_end - later.window_start == 2 * TOMORROW


def test_a_pending_reversal_older_than_the_lookback_is_still_reported() -> None:
    provider = FakePaymentProvider()
    vendor = VendorFactory.create()
    sub = VendorOrderFactory.create(vendor=vendor)
    refund = RefundFactory.create(
        vendor=vendor,
        vendor_order=sub,
        channel=RefundChannel.THROUGH_PLATFORM,
        declared_date=None,
        declared_method="",
        reversal_pending=True,
    )
    services.record_entry(
        vendor,
        kind=engine.TRANSFER_REVERSAL,
        amount=Decimal("5.00"),
        idempotency_key=f"refund:{refund.public_id}:{engine.TRANSFER_REVERSAL}",
        ctx=CTX,
        vendor_order=sub,
    )

    reconciliation.run_reconciliation(now=timezone.now() + 10 * TOMORROW, provider=provider)

    (anomaly,) = ReconciliationRun.objects.get().anomalies.all()
    assert anomaly.kind == rec.REVERSAL_PENDING_AT_PROVIDER


def test_a_reversal_is_matched_with_its_parent_transfer() -> None:
    provider = FakePaymentProvider()
    vendor, account, tr, trr = VendorFactory.create(), ref("acct"), ref("tr"), ref("trr")
    sub = VendorOrderFactory.create(vendor=vendor)
    services.record_entry(
        vendor,
        kind=engine.TRANSFER,
        amount=Decimal("-20.00"),
        idempotency_key=f"order-paid:{sub.public_id}:{engine.TRANSFER}",
        ctx=CTX,
        vendor_order=sub,
        external_ref=tr,
        gateway_account=account,
    )
    services.record_entry(
        vendor,
        kind=engine.TRANSFER_REVERSAL,
        amount=Decimal("5.00"),
        idempotency_key=ref("refund-test"),
        ctx=CTX,
        vendor_order=sub,
        external_ref=trr,
        gateway_account=account,
    )
    provider.simulate_movement(movement(tr, account, "20.00"))
    provider.simulate_movement(
        movement(trr, account, "5.00", kind=MovementKind.REVERSAL, transfer_ref=ref("tr"))
    )

    reconciliation.run_reconciliation(now=timezone.now() + TOMORROW, provider=provider)

    run = ReconciliationRun.objects.get()
    assert run.matched == 1
    assert [a.kind for a in run.anomalies.all()] == [rec.REVERSAL_PARENT_MISMATCH]


def late_linked_reversal(provider: FakePaymentProvider) -> tuple[str, str, str]:
    """A transfer and a reversal line posted without a reference whose provider reference a
    later retry linked through `EntryExternalRef` (PAY.8, `services.link_external_ref`)."""
    vendor, account, tr, trr = VendorFactory.create(), ref("acct"), ref("tr"), ref("trr")
    sub = VendorOrderFactory.create(vendor=vendor)
    services.record_entry(
        vendor,
        kind=engine.TRANSFER,
        amount=Decimal("-20.00"),
        idempotency_key=f"order-paid:{sub.public_id}:{engine.TRANSFER}",
        ctx=CTX,
        vendor_order=sub,
        external_ref=tr,
        gateway_account=account,
    )
    key = ref("refund-test")
    services.record_entry(
        vendor,
        kind=engine.TRANSFER_REVERSAL,
        amount=Decimal("5.00"),
        idempotency_key=key,
        ctx=CTX,
        vendor_order=sub,
        gateway_account=account,
    )
    services.link_external_ref(LedgerEntry.objects.get(idempotency_key=key), trr, ctx=CTX)
    return tr, trr, account


def test_a_reversal_whose_reference_was_linked_later_is_matched() -> None:
    provider = FakePaymentProvider()
    tr, trr, account = late_linked_reversal(provider)
    provider.simulate_movement(movement(tr, account, "20.00"))
    provider.simulate_movement(
        movement(trr, account, "5.00", kind=MovementKind.REVERSAL, transfer_ref=tr)
    )

    reconciliation.run_reconciliation(now=timezone.now() + TOMORROW, provider=provider)

    run = ReconciliationRun.objects.get()
    assert (run.matched, list(run.anomalies.all())) == (2, [])


def test_a_late_linked_reversal_outside_the_window_is_read_by_its_linked_reference() -> None:
    """The provider lists the reversal tonight; the ledger line is older than the lookback, so
    only its linked reference brings it into the run."""
    provider = FakePaymentProvider()
    tr, trr, account = late_linked_reversal(provider)
    night = timezone.now() + 10 * TOMORROW
    provider.simulate_movement(
        movement(
            trr,
            account,
            "5.00",
            kind=MovementKind.REVERSAL,
            transfer_ref=tr,
            created_at=night - 1.5 * TOMORROW,
        )
    )

    reconciliation.run_reconciliation(now=night, provider=provider)

    run = ReconciliationRun.objects.get()
    assert (run.matched, list(run.anomalies.all())) == (1, [])


def test_linked_references_are_read_without_a_query_per_entry(
    django_assert_num_queries: Any,
) -> None:
    provider = FakePaymentProvider()
    linked = [late_linked_reversal(provider) for _ in range(3)]
    now = timezone.now()

    with django_assert_num_queries(3):  # pending refunds, entries, parent transfers
        rows = reconciliation._ledger_rows(now - TOMORROW, now + TOMORROW, set())

    reversals = {r.ref: r.transfer_ref for r in rows if r.kind == engine.TRANSFER_REVERSAL}
    assert reversals == {trr: tr for tr, trr, _ in linked}


class NoListing:
    code = "nolisting"


def test_a_provider_that_cannot_list_movements_is_refused() -> None:
    with pytest.raises(reconciliation.ReconciliationUnavailable):
        reconciliation.run_reconciliation(provider=NoListing())  # type: ignore[arg-type]
    assert not ReconciliationRun.objects.exists()


class BrokenProvider(FakePaymentProvider):
    def list_transfer_movements(
        self, *, since: dt.datetime, until: dt.datetime
    ) -> list[TransferMovement]:
        raise ProviderError("provider unavailable")


def test_a_provider_failure_alerts_and_stores_nothing(caplog: pytest.LogCaptureFixture) -> None:
    changes = reconciliation.run_reconciliation(provider=BrokenProvider())

    assert changes.is_empty
    assert not ReconciliationRun.objects.exists()
    assert len(alerts(caplog)) == 1
    with pytest.raises(ProviderError):
        reconciliation.run_reconciliation(provider=BrokenProvider(), dry_run=True)
    assert len(alerts(caplog)) == 1


def test_the_nightly_job_is_scheduled_locked_and_reconciles_the_configured_provider(
    settings: Any,
) -> None:
    job = ledger_tasks.reconcile_with_provider
    assert {s.task_name: s.cron for s in schedules()}[job.name] == "43 3 * * *"
    assert job.lock == job.queueing_lock == job.name
    settings.PAYMENT_PROVIDER = FakePaymentProvider.code

    job.func(timestamp=0)

    assert ReconciliationRun.objects.get().provider == FakePaymentProvider.code


def test_the_job_skips_without_a_provider(settings: Any, caplog: pytest.LogCaptureFixture) -> None:
    settings.PAYMENT_PROVIDER = ""

    ledger_tasks.reconcile_with_provider.func(timestamp=0)

    assert not ReconciliationRun.objects.exists()
    assert any("not reconciled" in r.getMessage() for r in caplog.records)


def test_factories_build_runs_with_their_anomalies() -> None:
    run = ReconciliationRunFactory.create()
    anomaly = ReconciliationAnomalyFactory.create(run=run)
    other = ReconciliationRunFactory.create()
    assert list(run.anomalies.all()) == [anomaly]
    assert other.window_end != run.window_end
