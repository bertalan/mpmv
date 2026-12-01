"""PAY.8: the provider reference of a transfer reversal that the retry finished.

A refund whose first transfer reversal fails posts its `transfer_reversal` line without a
provider reference. The ledger is append-only, so the successful retry never edits that line: it
writes an append-only link (`EntryExternalRef`) in the same transaction, and
`services.effective_external_ref` reads the line's own reference or else the link's. A data
migration backfills the links of retries that succeeded before the link existed, from their
`ledger.refund_reversal_done` audit entries.
"""

import datetime as dt
import importlib
import threading
from collections import Counter
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from django.apps import apps as django_apps
from django.conf import settings
from django.db import DatabaseError, IntegrityError, connection, connections, transaction

from apps.core import services as core_services
from apps.core.audit import AuditContext, record
from apps.core.models import AuditLog
from apps.core.opschecks import Alert
from apps.core.services import FLAG_CACHE
from apps.core.tests.factories import PlatformOperatorFactory
from apps.ledger import engine, refunds, services, settlement
from apps.ledger.models import EntryExternalRef, LedgerEntry, Refund
from apps.ledger.refund_engine import RefundSelection
from apps.ledger.tests.factories import EntryExternalRefFactory
from apps.ledger.tests.integration.test_refunds import SECRET, place_409, refund_through, webhook
from apps.orders.models import Order, VendorOrder
from apps.payments import registry
from apps.payments.models import Payment
from apps.payments.stripe_provider import StripePaymentProvider, provider_from_settings
from apps.payments.tests.fake_stripe import FakeStripeClient

pytestmark = pytest.mark.django_db

D = Decimal
HALF = RefundSelection("amount", amount=D("61.00"))
SYSTEM_CTX = AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM)


@pytest.fixture(autouse=True)
def _operator() -> Iterator[None]:
    FLAG_CACHE.clear()
    PlatformOperatorFactory.create(
        valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC), open_ended=True
    )
    yield
    FLAG_CACHE.clear()


@pytest.fixture
def stripe(settings: Any) -> Iterator[FakeStripeClient]:
    client = FakeStripeClient(confirm=False, refund_fee_minor=120)
    provider = StripePaymentProvider(client, webhook_secret=SECRET)
    settings.PAYMENT_PROVIDER = "stripe"
    registry.unregister_provider("stripe")
    registry.register_provider(lambda: provider)
    yield client
    registry.unregister_provider("stripe")
    registry.register_provider(provider_from_settings)


def pay(stripe: FakeStripeClient, order: Order, *, transfer: bool = True) -> VendorOrder:
    """Pay `order` by webhook (its own event id, so several orders can be paid in one test)."""
    answer = webhook(stripe, order, order.payment_intent_ref, f"evt_{order.number}")
    assert answer.status_code == 200
    if transfer:
        settlement.transfer_payment(Payment.objects.get(provider_ref=order.payment_intent_ref))
    return order.vendor_orders.get()


def reversal_line(sub: VendorOrder) -> LedgerEntry:
    return LedgerEntry.objects.get(vendor_order=sub, kind=engine.TRANSFER_REVERSAL)


def pending_refund(stripe: FakeStripeClient) -> VendorOrder:
    """A refund whose reversal failed: the line is posted without a provider reference."""
    sub = pay(stripe, place_409())
    stripe.fail_reversals = 1
    refund_through(sub, HALF)
    assert Refund.objects.get().reversal_pending
    assert reversal_line(sub).external_ref == ""
    return sub


# --- the retry writes the link -------------------------------------------------------------


def test_a_successful_retry_links_the_reversal_line_to_the_provider_reference(
    stripe: FakeStripeClient,
) -> None:
    sub = pending_refund(stripe)
    assert refunds.retry_pending_reversals() == 1
    line = reversal_line(sub)
    assert line.external_ref == ""  # the posted line is never edited
    link = EntryExternalRef.objects.get()
    assert link.entry == line
    assert link.external_ref.startswith("trr_")
    assert link.origin == EntryExternalRef.Origin.RETRY
    assert services.effective_external_ref(line) == link.external_ref
    # the same reference the audit entry of the retry kept, and the link is audited too
    done = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_DONE).after
    assert done is not None
    assert done["reversal_refs"] == [link.external_ref]
    linked = AuditLog.objects.get(action=services.REF_LINKED).after
    assert linked is not None
    assert (linked["external_ref"], linked["entry"]) == (link.external_ref, str(line.public_id))
    # a second sweep finds nothing pending and writes no second link
    assert refunds.retry_pending_reversals() == 0
    assert EntryExternalRef.objects.count() == 1


def reversal_calls(stripe: FakeStripeClient) -> int:
    return stripe.calls.count("create_transfer_reversal")


def age_the_call(hours: int) -> None:
    """Move the first reversal call of the (only) refund `hours` into the past."""
    started = dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours)
    Refund.objects.update(reversal_call_started_at=started)


def test_the_failed_first_attempt_opens_the_provider_key_window(stripe: FakeStripeClient) -> None:
    pending_refund(stripe)
    refund = Refund.objects.get()
    assert refund.reversal_call_started_at is not None
    assert not refund.reversal_record_pending


def test_a_reversal_the_provider_confirmed_is_never_called_again_when_its_record_fails(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The provider reversed: that fact is committed before the done audit and the link, so a
    # failure there never brings the provider call back, even past the key window.
    sub = pending_refund(stripe)
    audit_changes = core_services.audit_changes

    def broken(*args: Any, action: str, **kwargs: Any) -> Any:
        if action == refunds.REFUND_REVERSAL_DONE:
            raise RuntimeError("the audit write failed")
        return audit_changes(*args, action=action, **kwargs)

    monkeypatch.setattr(refunds, "audit_changes", broken)
    assert refunds.retry_pending_reversals() == 0
    calls = reversal_calls(stripe)
    refund = Refund.objects.get()
    assert not refund.reversal_pending
    assert refund.reversal_record_pending
    assert refund.reversal_call_started_at is None
    assert refund.reversal_refs[0].startswith("trr_")
    # the record is all or nothing: no link without its done audit entry
    assert not EntryExternalRef.objects.exists()
    assert not AuditLog.objects.filter(action=services.REF_LINKED).exists()
    failed = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_RETRY_FAILED).after
    assert failed is not None
    assert failed["error"] == "RuntimeError"
    # later sweeps, even a day later, repair the record only: no provider call
    age_the_call(30)
    assert refunds.retry_pending_reversals() == 0
    monkeypatch.setattr(refunds, "audit_changes", audit_changes)
    assert refunds.retry_pending_reversals() == 1
    assert reversal_calls(stripe) == calls
    refund = Refund.objects.get()
    assert not refund.reversal_record_pending
    assert services.effective_external_ref(reversal_line(sub)) == refund.reversal_refs[0]
    done = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_DONE).after
    assert done is not None
    assert done["reversal_refs"] == refund.reversal_refs
    assert refunds.retry_pending_reversals() == 0
    assert reversal_calls(stripe) == calls


def test_a_lost_answer_is_replayed_under_the_same_key_inside_the_window(
    stripe: FakeStripeClient,
) -> None:
    sub = pending_refund(stripe)
    stripe.lose_reversal_answers = 1  # the provider reverses, the answer never comes back
    assert refunds.retry_pending_reversals() == 0
    assert Refund.objects.get().reversal_call_started_at is not None  # the call may have reversed
    assert refunds.retry_pending_reversals() == 1
    assert len(stripe.reversals) == 1  # replayed under the key: one reversal at the provider
    assert services.effective_external_ref(reversal_line(sub)).startswith("trr_")


def test_a_call_in_flight_past_the_key_window_goes_to_staff_never_to_the_provider(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub = pending_refund(stripe)
    alerts: list[Alert] = []
    monkeypatch.setattr(refunds, "raise_alert", lambda alert, **kwargs: alerts.append(alert))
    age_the_call(21)
    calls = reversal_calls(stripe)
    for _ in range(3):
        assert refunds.retry_pending_reversals() == 0
    assert reversal_calls(stripe) == calls
    refund = Refund.objects.get()
    assert refund.reversal_pending
    assert services.effective_external_ref(reversal_line(sub)) == ""
    stale = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_STALE)  # audited once
    assert stale.target_key == str(refund.public_id)
    # alerted once per repeat window, like the other ops alerts, not on every sweep
    key = f"refund-reversal-stale:{refund.public_id}"
    assert [alert.key for alert in alerts] == [key]
    assert refund.reversal_stale_alerted_at is not None
    window = dt.timedelta(hours=settings.OPS_ALERT_REPEAT_HOURS)
    Refund.objects.update(reversal_stale_alerted_at=refund.reversal_stale_alerted_at - window)
    assert refunds.retry_pending_reversals() == 0
    assert [alert.key for alert in alerts] == [key, key]
    assert reversal_calls(stripe) == calls


def test_the_confirmed_reversal_is_audited_when_it_is_committed(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Step 3 is recorded before the ledger record: even if step 4 fails, the audit trail says
    # the provider reversed, with its references.
    pending_refund(stripe)
    audit_changes = core_services.audit_changes

    def broken(*args: Any, action: str, **kwargs: Any) -> Any:
        if action == refunds.REFUND_REVERSAL_DONE:
            raise RuntimeError("the audit write failed")
        return audit_changes(*args, action=action, **kwargs)

    monkeypatch.setattr(refunds, "audit_changes", broken)
    refunds.retry_pending_reversals()
    refund = Refund.objects.get()
    confirmed = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_CONFIRMED)
    assert confirmed.target_key == str(refund.public_id)
    assert confirmed.after == {
        "vendor": str(refund.vendor.public_id),
        "reversal_refs": refund.reversal_refs,
    }


@pytest.mark.parametrize("committed", [None, ["trr_other"]])
def test_an_answer_a_concurrent_run_already_committed_is_never_dropped_silently(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch, committed: list[str] | None
) -> None:
    # A request replay beside the sweep committed step 3 first: the same references are a
    # no-op, other ones are kept as committed and flagged for staff.
    pending_refund(stripe)
    alerts: list[Alert] = []
    monkeypatch.setattr(refunds, "raise_alert", lambda alert, **kwargs: alerts.append(alert))
    original = stripe.create_transfer_reversal
    answered: list[str] = []

    def concurrent(**kwargs: Any) -> str:
        ref = original(**kwargs)
        answered.append(ref)
        Refund.objects.update(
            reversal_pending=False,
            reversal_call_started_at=None,
            reversal_refs=committed or [ref],
            reversal_record_pending=True,
        )
        return ref

    monkeypatch.setattr(stripe, "create_transfer_reversal", concurrent)
    assert refunds.retry_pending_reversals() == 1
    refund = Refund.objects.get()
    differ = AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_REFS_DIFFER)
    assert not AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_CONFIRMED).exists()
    if committed is None:
        assert not differ.exists()
        assert alerts == []
        return
    assert refund.reversal_refs == committed  # kept as committed, not overwritten
    assert differ.get().after == {
        "vendor": str(refund.vendor.public_id),
        "committed_refs": committed,
        "answer_refs": answered,
    }
    assert [alert.key for alert in alerts] == [f"refund-reversal-refs:{refund.public_id}"]


def test_the_migration_marks_pending_refunds_with_their_first_call(
    stripe: FakeStripeClient,
) -> None:
    pending_refund(stripe)
    Refund.objects.update(reversal_call_started_at=None)
    module = importlib.import_module("apps.ledger.migrations.0010_refund_reversal_progress")
    module.mark_pending_calls(django_apps, None)
    refund = Refund.objects.get()
    assert refund.reversal_call_started_at == refund.created_at


def test_an_unexpected_error_on_one_refund_does_not_stop_the_sweep(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = pending_refund(stripe)
    good = pending_refund_of_another_order(stripe).vendor_order
    link = services.link_external_ref

    def broken(entry: LedgerEntry, *args: Any, **kwargs: Any) -> Any:
        if entry.vendor_order_id == bad.pk:
            raise RuntimeError("the database went away")
        return link(entry, *args, **kwargs)

    monkeypatch.setattr(services, "link_external_ref", broken)
    assert refunds.retry_pending_reversals() == 1
    # the broken record rolled back alone: no link, repaired by the next sweep (the provider
    # reversal itself is committed)
    assert Refund.objects.get(vendor_order=bad).reversal_record_pending
    assert services.effective_external_ref(reversal_line(bad)) == ""
    assert not Refund.objects.get(vendor_order=good).reversal_pending
    assert services.effective_external_ref(reversal_line(good)).startswith("trr_")
    failed = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_RETRY_FAILED)
    assert failed.target_key == str(Refund.objects.get(vendor_order=bad).public_id)
    assert failed.after == {"vendor": str(bad.vendor.public_id), "error": "RuntimeError"}
    # the next runs fail the same way: alerted again (deduplicated by the alert), audited once
    # per repeat window, not on every run
    assert refunds.retry_pending_reversals() == 0
    assert AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_RETRY_FAILED).count() == 1


@pytest.mark.parametrize(
    "error", [engine.IdempotencyConflict("linked elsewhere"), engine.InvalidEntry("too long")]
)
def test_a_link_the_ledger_refuses_never_calls_the_provider_again(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    # The provider has reversed: undoing the cleared flag would make the sweep reverse again,
    # past the provider's key window. The refusal is a link conflict for staff instead.
    sub = pending_refund(stripe)
    alerts: list[Alert] = []
    monkeypatch.setattr(refunds, "raise_alert", lambda alert, **kwargs: alerts.append(alert))

    def refused(*args: Any, **kwargs: Any) -> Any:
        raise error

    monkeypatch.setattr(services, "link_external_ref", refused)
    assert refunds.retry_pending_reversals() == 1
    refund = Refund.objects.get()
    assert not refund.reversal_pending
    assert not EntryExternalRef.objects.exists()
    done = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_DONE).after
    assert done is not None
    conflict = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_LINK_REFUSED)
    assert conflict.target_key == str(refund.public_id)
    assert conflict.after == {
        "vendor": str(refund.vendor.public_id),
        "entry": str(reversal_line(sub).public_id),
        "reversal_refs": done["reversal_refs"],
        "error": type(error).__name__,
    }
    assert [alert.key for alert in alerts] == [f"refund-reversal-link:{refund.public_id}"]
    assert not AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_RETRY_FAILED).exists()
    # the next sweep finds nothing pending: no second reversal at the provider
    reversals = stripe.calls.count("create_transfer_reversal")
    assert refunds.retry_pending_reversals() == 0
    assert stripe.calls.count("create_transfer_reversal") == reversals


def test_a_retry_of_the_same_request_also_writes_the_link(stripe: FakeStripeClient) -> None:
    sub = pay(stripe, place_409())
    stripe.fail_reversals = 1
    refund_through(sub, HALF, request_id="replay-1")
    refund_through(sub, HALF, request_id="replay-1")
    assert not Refund.objects.get().reversal_pending
    assert services.effective_external_ref(reversal_line(sub)).startswith("trr_")


def test_a_reversal_that_never_succeeds_has_no_link_and_stays_pending(
    stripe: FakeStripeClient,
) -> None:
    sub = pending_refund(stripe)
    stripe.fail_reversals = 3
    for _ in range(3):
        assert refunds.retry_pending_reversals() == 0
    assert Refund.objects.get().reversal_pending
    assert not EntryExternalRef.objects.exists()
    assert services.effective_external_ref(reversal_line(sub)) == ""


def test_a_reversal_that_succeeded_first_time_needs_no_link(stripe: FakeStripeClient) -> None:
    sub = pay(stripe, place_409())
    refund_through(sub, HALF)
    line = reversal_line(sub)
    assert line.external_ref.startswith("trr_")
    assert not EntryExternalRef.objects.exists()
    assert services.effective_external_ref(line) == line.external_ref


# --- the link service and the reader -------------------------------------------------------


def test_linking_is_idempotent_and_a_second_reference_is_a_conflict(
    stripe: FakeStripeClient,
) -> None:
    line = reversal_line(pending_refund(stripe))
    assert services.link_external_ref(line, "trr_dry", ctx=SYSTEM_CTX, dry_run=True).changes
    assert not EntryExternalRef.objects.exists()
    assert services.link_external_ref(line, "trr_one", ctx=SYSTEM_CTX).changes
    assert services.link_external_ref(line, "trr_one", ctx=SYSTEM_CTX).is_empty
    with pytest.raises(engine.IdempotencyConflict):
        services.link_external_ref(line, "trr_two", ctx=SYSTEM_CTX)
    assert EntryExternalRef.objects.get().external_ref == "trr_one"


def test_a_provider_reference_links_one_entry_only(stripe: FakeStripeClient) -> None:
    first = reversal_line(pending_refund(stripe))
    second = reversal_line(pending_refund_of_another_order(stripe).vendor_order)
    services.link_external_ref(first, "trr_once", ctx=SYSTEM_CTX)
    with pytest.raises(engine.IdempotencyConflict):
        services.link_external_ref(second, "trr_once", ctx=SYSTEM_CTX)
    # the database refuses it too, whatever writes the row
    with pytest.raises(IntegrityError), transaction.atomic():
        EntryExternalRef.objects.create(entry=second, external_ref="trr_once")
    assert list(EntryExternalRef.objects.values_list("entry", flat=True)) == [first.pk]


def test_only_a_reversal_line_without_its_own_reference_can_be_linked(
    stripe: FakeStripeClient,
) -> None:
    sub = pay(stripe, place_409())
    refund_through(sub, HALF)
    refund_line = LedgerEntry.objects.get(vendor_order=sub, kind=engine.REFUND)
    with_own_ref = reversal_line(sub)
    for entry in (refund_line, with_own_ref):
        with pytest.raises(engine.InvalidEntry):
            services.link_external_ref(entry, "trr_x", ctx=SYSTEM_CTX)
    with pytest.raises(engine.InvalidEntry):
        services.link_external_ref(with_own_ref, "", ctx=SYSTEM_CTX)
    # the database refuses it too, whatever writes the row
    refused = "not a transfer reversal without a reference"
    with pytest.raises(DatabaseError, match=refused), transaction.atomic():
        EntryExternalRef.objects.create(entry=refund_line, external_ref="trr_x")
    assert not EntryExternalRef.objects.exists()


def test_the_reader_reads_the_link_without_another_query_when_selected(
    stripe: FakeStripeClient, django_assert_num_queries: Any
) -> None:
    sub = pending_refund(stripe)
    refunds.retry_pending_reversals()
    line = LedgerEntry.objects.select_related("late_external_ref").get(pk=reversal_line(sub).pk)
    with django_assert_num_queries(0):
        assert services.effective_external_ref(line).startswith("trr_")


# --- the link is append-only ---------------------------------------------------------------


def test_a_link_cannot_be_changed_or_deleted() -> None:
    link = EntryExternalRefFactory.create()
    stored = link.external_ref
    link.external_ref = "trr_other"
    with pytest.raises(PermissionError):
        link.save()
    with pytest.raises(PermissionError):
        link.delete()
    for sql in (
        "UPDATE ledger_entryexternalref SET external_ref = 'trr_other'",
        "DELETE FROM ledger_entryexternalref",
    ):
        with (
            pytest.raises(DatabaseError, match="append-only"),
            transaction.atomic(),
            connection.cursor() as cursor,
        ):
            cursor.execute(sql)
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        EntryExternalRef.objects.filter(pk=link.pk).update(external_ref="trr_other")
    entry = LedgerEntry.objects.get(pk=link.entry_id)
    assert services.effective_external_ref(entry) == stored
    assert stored.startswith("trr_test")


# --- the backfill from the audit trail -----------------------------------------------------


BACKFILL = importlib.import_module("apps.ledger.migrations.0009_backfill_entry_external_refs")


def backfill() -> Counter[str]:
    counts: Counter[str] = BACKFILL.run(django_apps)
    return counts


def past_retry(refund: Refund, refs: list[str]) -> AuditLog:
    """The audit entry a retry wrote before PAY.8: the reference lived only here."""
    return record(
        SYSTEM_CTX,
        refunds.REFUND_REVERSAL_DONE,
        refunds.REFUND_MODEL,
        str(refund.public_id),
        None,
        {"vendor": str(refund.vendor.public_id), "reversal_refs": refs},
    )


def test_the_backfill_links_past_retries_once(stripe: FakeStripeClient) -> None:
    sub = pending_refund(stripe)
    refund = Refund.objects.get()
    entry = past_retry(refund, ["trr_past"])
    assert backfill() == Counter({BACKFILL.LINKED: 1})
    link = EntryExternalRef.objects.get()
    assert (link.entry, link.external_ref) == (reversal_line(sub), "trr_past")
    assert link.origin == EntryExternalRef.Origin.BACKFILL
    assert link.recorded_at == entry.created_at
    assert services.effective_external_ref(reversal_line(sub)) == "trr_past"
    assert backfill() == Counter({BACKFILL.SKIP_LINKED: 1})  # a second run writes nothing
    assert EntryExternalRef.objects.count() == 1


def test_the_backfill_skips_what_it_cannot_or_need_not_link(stripe: FakeStripeClient) -> None:
    # a reversal that succeeded first time: its line already holds the reference
    done = pay(stripe, place_409())
    refund_through(done, HALF)
    past_retry(Refund.objects.get(vendor_order=done), ["trr_ignored"])
    # a refund before the transfer: no reversal, so no reversal line to link
    untransferred = pay(stripe, place_409(), transfer=False)
    refund_through(untransferred, HALF)
    past_retry(Refund.objects.get(vendor_order=untransferred), ["trr_no_line"])
    # a retry entry that names no reference, and one whose refund does not resolve
    past_retry(pending_refund_of_another_order(stripe), [])
    record(
        SYSTEM_CTX,
        refunds.REFUND_REVERSAL_DONE,
        refunds.REFUND_MODEL,
        "00000000-0000-0000-0000-000000000000",
        None,
        {"reversal_refs": ["trr_orphan"]},
    )
    record(
        SYSTEM_CTX,
        refunds.REFUND_REVERSAL_DONE,
        refunds.REFUND_MODEL,
        "not-a-uuid",
        None,
        {"reversal_refs": ["trr_bad_key"]},
    )
    # a reference longer than the column
    past_retry(pending_refund_of_another_order(stripe), ["trr_" + "x" * 125])
    # every skip is counted by kind
    assert backfill() == Counter(
        {
            BACKFILL.SKIP_OWN_REF: 1,
            BACKFILL.SKIP_NO_LINE: 1,
            BACKFILL.SKIP_NO_REF: 1,
            BACKFILL.SKIP_NO_REFUND: 1,
            BACKFILL.SKIP_BAD_TARGET: 1,
            BACKFILL.SKIP_REF_TOO_LONG: 1,
        }
    )
    assert not EntryExternalRef.objects.exists()
    assert not AuditLog.objects.filter(action=BACKFILL.CONFLICT).exists()
    assert services.effective_external_ref(reversal_line(done)).startswith("trr_")


@pytest.mark.parametrize(
    "after",
    [
        {"reversal_refs": "trr_a_string"},  # a string must not link its first character
        {"reversal_refs": [42]},
        {"reversal_refs": ["trr_ok", None]},
        {"reversal_refs": {"0": "trr_a_dict"}},
        {"reversal_refs": None},
        {},
    ],
)
def test_the_backfill_reads_only_a_list_of_strings(
    stripe: FakeStripeClient, after: dict[str, object]
) -> None:
    sub = pending_refund(stripe)
    refund = Refund.objects.get()
    record(
        SYSTEM_CTX,
        refunds.REFUND_REVERSAL_DONE,
        refunds.REFUND_MODEL,
        str(refund.public_id),
        None,
        {"vendor": str(refund.vendor.public_id), **after},
    )
    assert backfill() == Counter({BACKFILL.SKIP_MALFORMED: 1})
    assert services.effective_external_ref(reversal_line(sub)) == ""


def test_the_backfill_skips_an_entry_whose_after_is_not_an_object(
    stripe: FakeStripeClient,
) -> None:
    sub = pending_refund(stripe)
    key = str(Refund.objects.get().public_id)
    record(SYSTEM_CTX, refunds.REFUND_REVERSAL_DONE, refunds.REFUND_MODEL, key, None, ["trr_x"])
    record(SYSTEM_CTX, refunds.REFUND_REVERSAL_DONE, refunds.REFUND_MODEL, key, None, None)
    assert backfill() == Counter({BACKFILL.SKIP_MALFORMED: 2})
    assert services.effective_external_ref(reversal_line(sub)) == ""


def test_the_backfill_links_once_when_two_retry_entries_name_the_same_reference(
    stripe: FakeStripeClient,
) -> None:
    sub = pending_refund(stripe)
    first = past_retry(Refund.objects.get(), ["trr_same"])
    past_retry(Refund.objects.get(), ["trr_same"])
    assert backfill() == Counter({BACKFILL.LINKED: 1, BACKFILL.SKIP_REPEATED: 1})
    assert EntryExternalRef.objects.get().recorded_at == first.created_at
    assert services.effective_external_ref(reversal_line(sub)) == "trr_same"


def test_two_retry_entries_with_different_references_are_a_reported_conflict(
    stripe: FakeStripeClient,
) -> None:
    sub = pending_refund(stripe)
    refund = Refund.objects.get()
    one = past_retry(refund, ["trr_one"])
    two = past_retry(refund, ["trr_two"])
    assert backfill() == Counter({BACKFILL.CONFLICT_REFS: 1})
    # nothing is guessed: the line stays unlinked, and staff get one audit entry
    assert services.effective_external_ref(reversal_line(sub)) == ""
    conflict = AuditLog.objects.get(action=BACKFILL.CONFLICT)
    assert (conflict.target_model, conflict.target_key) == (
        refunds.REFUND_MODEL,
        str(refund.public_id),
    )
    assert conflict.vendor_key == one.vendor_key != ""
    assert conflict.after == {
        "conflict": BACKFILL.CONFLICT_REFS,
        "refs": ["trr_one", "trr_two"],
        "audit_entries": [str(one.public_id), str(two.public_id)],
    }
    # a second run counts it again, and audits it no more
    assert backfill() == Counter({BACKFILL.CONFLICT_REFS: 1})
    assert AuditLog.objects.filter(action=BACKFILL.CONFLICT).count() == 1


def test_a_reference_already_linked_elsewhere_or_a_line_linked_to_another_is_a_conflict(
    stripe: FakeStripeClient,
) -> None:
    linked = pending_refund(stripe)
    services.link_external_ref(reversal_line(linked), "trr_taken", ctx=SYSTEM_CTX)
    # the same refund's audit names another reference; another refund names the taken one
    past_retry(Refund.objects.get(vendor_order=linked), ["trr_other"])
    other = pending_refund_of_another_order(stripe)
    past_retry(other, ["trr_taken"])
    assert backfill() == Counter(
        {BACKFILL.CONFLICT_LINE_LINKED: 1, BACKFILL.CONFLICT_REF_IN_USE: 1}
    )
    assert EntryExternalRef.objects.count() == 1
    assert services.effective_external_ref(reversal_line(other.vendor_order)) == ""
    kinds = AuditLog.objects.filter(action=BACKFILL.CONFLICT).values_list(
        "after__conflict", flat=True
    )
    assert sorted(kinds) == [BACKFILL.CONFLICT_LINE_LINKED, BACKFILL.CONFLICT_REF_IN_USE]


def test_the_migration_prints_its_counts(
    stripe: FakeStripeClient, capsys: pytest.CaptureFixture[str]
) -> None:
    pending_refund(stripe)
    past_retry(Refund.objects.get(), ["trr_counted"])
    BACKFILL.backfill(django_apps, None)
    assert "linked=1" in capsys.readouterr().out


def pending_refund_of_another_order(stripe: FakeStripeClient) -> Refund:
    sub = pay(stripe, place_409())
    stripe.fail_reversals = 1
    refund_through(sub, HALF)
    return Refund.objects.get(vendor_order=sub)


def test_a_reference_named_by_two_refunds_is_a_conflict_for_both(
    stripe: FakeStripeClient,
) -> None:
    # The audit order does not tell which refund the reference belongs to: neither is linked.
    first = pending_refund(stripe)
    one = Refund.objects.get()
    two = pending_refund_of_another_order(stripe)
    past_retry(one, ["trr_shared"])
    past_retry(two, ["trr_shared"])
    assert backfill() == Counter({BACKFILL.CONFLICT_REF_SHARED: 2})
    assert not EntryExternalRef.objects.exists()
    assert services.effective_external_ref(reversal_line(first)) == ""
    conflicts: dict[str, Any] = {
        log.target_key: log.after for log in AuditLog.objects.filter(action=BACKFILL.CONFLICT)
    }
    assert conflicts[str(one.public_id)]["shared_with_refunds"] == [str(two.public_id)]
    assert conflicts[str(two.public_id)]["shared_with_refunds"] == [str(one.public_id)]
    assert {after["conflict"] for after in conflicts.values()} == {BACKFILL.CONFLICT_REF_SHARED}


# --- the per-step commits, with real transactions ----------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_a_lost_answer_commits_the_call_in_flight_and_is_replayed_once(
    stripe: FakeStripeClient,
) -> None:
    sub = pending_refund(stripe)
    stripe.lose_reversal_answers = 1
    assert refunds.retry_pending_reversals() == 0
    assert Refund.objects.get().reversal_call_started_at is not None  # committed for real
    assert refunds.retry_pending_reversals() == 1
    assert len(stripe.reversals) == 1
    assert services.effective_external_ref(reversal_line(sub)).startswith("trr_")


@pytest.mark.django_db(transaction=True)
def test_a_failed_record_leaves_the_confirmed_reversal_committed(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub = pending_refund(stripe)
    link = services.link_external_ref

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("the database went away")

    monkeypatch.setattr(services, "link_external_ref", broken)
    assert refunds.retry_pending_reversals() == 0
    refund = Refund.objects.get()
    assert (refund.reversal_pending, refund.reversal_record_pending) == (False, True)
    assert AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_CONFIRMED).count() == 1
    assert not AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_DONE).exists()
    calls = reversal_calls(stripe)
    monkeypatch.setattr(services, "link_external_ref", link)
    assert refunds.retry_pending_reversals() == 1
    assert reversal_calls(stripe) == calls
    assert services.effective_external_ref(reversal_line(sub)) == refund.reversal_refs[0]


@pytest.mark.django_db(transaction=True)
def test_a_request_replay_racing_the_sweep_reverses_and_records_once(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A request replay runs on another connection while the sweep is at its provider call,
    outside any transaction. The interleaving is fixed, not left to the scheduler: the replay
    is run to its end (joined) before the sweep's own provider call returns, so this covers the
    order where the replay commits step 3 and the record first and the sweep's step 3 then
    finds them committed. The opposite order is the plain sweep path (the replay then finds
    nothing pending); a free-running race would make the test flaky without covering more."""
    sub = pay(stripe, place_409())
    stripe.fail_reversals = 1
    refund_through(sub, HALF, request_id="race-request-1")
    assert Refund.objects.get().reversal_pending
    original = stripe.create_transfer_reversal
    raced: list[BaseException] = []
    fired: list[bool] = []

    def replay() -> None:
        try:
            refund_through(sub, HALF, request_id="race-request-1")
        except BaseException as error:  # reported to the test thread
            raced.append(error)
        finally:
            connections.close_all()

    def racing(**kwargs: Any) -> str:
        if not fired:
            fired.append(True)
            # the sweep is at its provider call, outside any transaction: the replay runs
            # the same refund to the end on another connection
            worker = threading.Thread(target=replay)
            worker.start()
            worker.join()
        return original(**kwargs)

    monkeypatch.setattr(stripe, "create_transfer_reversal", racing)
    assert refunds.retry_pending_reversals() == 1
    assert raced == []
    refund = Refund.objects.get()
    assert not refund.reversal_pending
    assert not refund.reversal_record_pending
    assert len(stripe.reversals) == 1  # one reversal at the provider, under the one key
    assert AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_CONFIRMED).count() == 1
    assert AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_DONE).count() == 1
    assert not AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_REFS_DIFFER).exists()
    assert services.effective_external_ref(reversal_line(sub)) == refund.reversal_refs[0]


def _failing_alert(monkeypatch: pytest.MonkeyPatch, prefix: str) -> list[Alert]:
    """`raise_alert` raises for the alerts whose key starts with `prefix`, records the rest."""
    raised: list[Alert] = []

    def alert(alert: Alert, **kwargs: Any) -> None:
        raised.append(alert)
        if alert.key.startswith(prefix):
            raise RuntimeError("the alert channel is down")

    monkeypatch.setattr(refunds, "raise_alert", alert)
    return raised


def test_a_failing_stale_alert_keeps_the_audit_and_the_stamp(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The alert is raised after the durable block commits: its failure is the sweep's per-key
    # failure, never a rollback of what the block wrote.
    pending_refund(stripe)
    age_the_call(21)
    raised = _failing_alert(monkeypatch, "refund-reversal-stale:")
    assert refunds.retry_pending_reversals() == 0
    refund = Refund.objects.get()
    assert AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_STALE).count() == 1
    assert refund.reversal_stale_alerted_at is not None
    failed = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_RETRY_FAILED).after
    assert failed is not None
    assert failed["error"] == "RuntimeError"
    assert [alert.key.split(":")[0] for alert in raised] == [
        "refund-reversal-stale",
        "refund-retry-failed",
    ]


def test_a_failing_refs_differ_alert_keeps_the_audit(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    pending_refund(stripe)
    original = stripe.create_transfer_reversal

    def concurrent(**kwargs: Any) -> str:
        ref = original(**kwargs)
        Refund.objects.update(
            reversal_pending=False,
            reversal_call_started_at=None,
            reversal_refs=["trr_other"],
            reversal_record_pending=True,
        )
        return ref

    monkeypatch.setattr(stripe, "create_transfer_reversal", concurrent)
    _failing_alert(monkeypatch, "refund-reversal-refs:")
    assert refunds.retry_pending_reversals() == 0
    assert AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_REFS_DIFFER).count() == 1
    refund = Refund.objects.get()
    assert refund.reversal_refs == ["trr_other"]
    assert refund.reversal_record_pending  # the record is still to write, by the next sweep
    failed = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_RETRY_FAILED).after
    assert failed is not None
    assert failed["error"] == "RuntimeError"


def test_the_sweep_goes_on_when_every_alert_fails(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = pending_refund(stripe)
    good = pending_refund_of_another_order(stripe).vendor_order
    link = services.link_external_ref

    def broken(entry: LedgerEntry, *args: Any, **kwargs: Any) -> Any:
        if entry.vendor_order_id == bad.pk:
            raise RuntimeError("the database went away")
        return link(entry, *args, **kwargs)

    monkeypatch.setattr(services, "link_external_ref", broken)
    raised = _failing_alert(monkeypatch, "refund-")  # every refund alert fails
    assert refunds.retry_pending_reversals() == 1  # the next refund still clears
    assert not Refund.objects.get(vendor_order=good).reversal_pending
    assert AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_RETRY_FAILED).count() == 1
    assert [alert.key.split(":")[0] for alert in raised] == ["refund-retry-failed"]
