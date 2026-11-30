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
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from django.apps import apps as django_apps
from django.db import DatabaseError, connection, transaction

from apps.core.audit import AuditContext, record
from apps.core.models import AuditLog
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


def test_the_link_is_written_in_the_transaction_that_clears_the_pending_flag(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub = pending_refund(stripe)

    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("the audit write failed")

    monkeypatch.setattr(refunds, "audit_changes", broken)
    with pytest.raises(RuntimeError):
        refunds.retry_pending_reversals()
    # all or nothing: the flag, the link and the audit entry stay as they were
    assert Refund.objects.get().reversal_pending
    assert not EntryExternalRef.objects.exists()
    assert services.effective_external_ref(reversal_line(sub)) == ""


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


def backfill() -> None:
    module = importlib.import_module("apps.ledger.migrations.0009_backfill_entry_external_refs")
    module.backfill(django_apps, None)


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
    backfill()
    link = EntryExternalRef.objects.get()
    assert (link.entry, link.external_ref) == (reversal_line(sub), "trr_past")
    assert link.origin == EntryExternalRef.Origin.BACKFILL
    assert link.recorded_at == entry.created_at
    assert services.effective_external_ref(reversal_line(sub)) == "trr_past"
    backfill()  # a second run writes nothing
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
    backfill()
    assert not EntryExternalRef.objects.exists()
    assert services.effective_external_ref(reversal_line(done)).startswith("trr_")


def pending_refund_of_another_order(stripe: FakeStripeClient) -> Refund:
    sub = pay(stripe, place_409())
    stripe.fail_reversals = 1
    refund_through(sub, HALF)
    return Refund.objects.get(vendor_order=sub)
