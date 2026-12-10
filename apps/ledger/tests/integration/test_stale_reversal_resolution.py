"""PAY.9: staff resolve a transfer reversal left in flight past the provider's key window.

PAY.8 never calls the provider again for a reversal whose first call is older than
`refunds.RETRY_WINDOW`: it audits `ledger.refund_reversal_stale` and alerts staff. A member of
the Finance and payments role checks the provider dashboard and then records exactly one outcome:
the provider reversed (its reference finishes the refund like a confirmed retry, no provider
call), or it did not (the retry is re-armed under a new provider key, so the next sweep calls the
provider once).
"""

import dataclasses
import datetime as dt
import io
import secrets
import threading
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command
from django.db import connections
from django.db.migrations.recorder import MigrationRecorder
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.core import session_policy
from apps.core.audit import AuditContext, user_context
from apps.core.models import AuditLog
from apps.core.opschecks import Alert
from apps.ledger import engine, refunds, services
from apps.ledger.models import EntryExternalRef, LedgerEntry, Refund
from apps.ledger.tests.factories import EntryExternalRefFactory
from apps.ledger.tests.integration import test_refunds as refund_tests
from apps.ledger.tests.integration import test_reversal_ref_link as base
from apps.orders.models import VendorOrder
from apps.payments.engine import ProviderError
from apps.payments.stripe_client import StripeError
from apps.payments.stripe_provider import StripePaymentProvider
from apps.payments.tests.fake_stripe import FakeStripeClient

pytestmark = pytest.mark.django_db

_operator = base._operator  # the autouse PAY.8 operator fixture
stripe = base.stripe  # the PAY.4 fake Stripe fixture

REVERSED = refunds.STALE_REVERSED
NOT_REVERSED = refunds.STALE_NOT_REVERSED
# The staff note may name the buyer: the append-only audit keeps its length and hash only.
REASON = "Dashboard checked: reversal of Mario Rossi's order shown on 30 Nov."


def finance() -> User:
    return UserFactory.create(platform_role="finance")


def ctx_of(user: User) -> AuditContext:
    return user_context(user, None)


def keys_used(stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record the provider key of every transfer reversal call from now on."""
    keys: list[str] = []
    create = stripe.create_transfer_reversal

    def recording(**kwargs: Any) -> str:
        keys.append(kwargs["idempotency_key"])
        return create(**kwargs)

    monkeypatch.setattr(stripe, "create_transfer_reversal", recording)
    return keys


def age_the_last_call(minutes: int) -> None:
    """Move the latest provider call of the (only) refund `minutes` into the past."""
    last = timezone.now() - dt.timedelta(minutes=minutes)
    Refund.objects.update(reversal_last_call_at=last)


def stale_refund(stripe: FakeStripeClient) -> tuple[VendorOrder, Refund]:
    """A refund whose reversal failed, now in flight past the key window: the sweep flagged it."""
    sub = base.pending_refund(stripe)
    base.age_the_call(21)
    age_the_last_call(21 * 60)
    assert refunds.retry_pending_reversals() == 0
    assert AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_STALE).count() == 1
    return sub, Refund.objects.get()


def dashboard_reversal(
    stripe: FakeStripeClient,
    sub: VendorOrder,
    refund: Refund,
    *,
    tag: str | None = None,
    minor: int | None = None,
) -> str:
    """The reversal the provider made for `refund` whose answer never came back: what the
    dashboard (and the read-back) shows. Tagged `metadata[refund]` with the refund's public id
    as every call now is; `tag=""` makes one from before the tag. Returns its reference."""
    transfer = LedgerEntry.objects.get(vendor_order=sub, kind=engine.TRANSFER).external_ref
    refund_ref = str(refund.public_id) if tag is None else tag
    return stripe.create_transfer_reversal(
        transfer_id=transfer,
        amount_minor=int(refund.transfer_reversed * 100) if minor is None else minor,
        idempotency_key=f"lost-answer-{refund.public_id}-{refund_ref}-{minor}",
        metadata={"refund": refund_ref} if refund_ref else None,
    )


def resolve(refund: Refund, outcome: str, **kwargs: Any) -> Any:
    actor = kwargs.pop("actor", None) or finance()
    return refunds.resolve_stale_reversal(
        refund,
        outcome,
        actor=actor,
        ctx=kwargs.pop("ctx", None) or ctx_of(actor),
        step_up=kwargs.pop("step_up", refunds.StepUp.PASSKEY),
        reason=kwargs.pop("reason", REASON),
        **kwargs,
    )


def resolved_entries() -> list[dict[str, Any]]:
    rows = AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_RESOLVED).order_by("id")
    return [row.after or {} for row in rows]


# --- (a) the provider reversed ---------------------------------------------------------------


def test_reversed_records_the_reference_and_finishes_without_a_provider_call(
    stripe: FakeStripeClient,
) -> None:
    sub, refund = stale_refund(stripe)
    shown = dashboard_reversal(stripe, sub, refund)
    calls = base.reversal_calls(stripe)
    actor = finance()
    resolve(refund, REVERSED, provider_ref=shown, actor=actor)
    assert base.reversal_calls(stripe) == calls
    refund.refresh_from_db()
    assert not refund.reversal_pending
    assert not refund.reversal_record_pending
    assert refund.reversal_call_started_at is None
    assert refund.reversal_refs == [shown]
    # finished exactly like a confirmed retry: the link and the done audit entry
    assert services.effective_external_ref(base.reversal_line(sub)) == shown
    done = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_DONE).after
    assert done is not None
    assert done["reversal_refs"] == [shown]
    [entry] = resolved_entries()
    assert entry["outcome"] == REVERSED
    assert entry["reversal_ref"] == shown
    assert entry["provider_checked"] is True  # the read-back showed it, for that amount
    assert entry["step_up"] == refunds.StepUp.PASSKEY
    row = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_RESOLVED)
    assert (row.actor_id, row.target_key) == (actor.pk, str(refund.public_id))
    assert entry["role"] == "finance"
    assert entry["reason_length"] == len(REASON)
    assert len(entry["reason_sha256"]) == 64
    assert actor.email not in str(entry)  # the public id names the actor, never the email
    assert "Rossi" not in str(entry)
    assert refund_tests.SECRET not in str(entry)
    # nothing is left for the sweep, and it never calls the provider again
    assert refunds.retry_pending_reversals() == 0
    assert base.reversal_calls(stripe) == calls


def test_reversed_refuses_a_reference_already_held_or_linked_elsewhere(
    stripe: FakeStripeClient,
) -> None:
    sub, refund = stale_refund(stripe)
    transfer = LedgerEntry.objects.get(vendor_order=sub, kind=engine.TRANSFER).external_ref
    linked = EntryExternalRefFactory.create().external_ref
    for taken in (transfer, linked):
        with pytest.raises(refunds.RefundRefused):
            resolve(refund, REVERSED, provider_ref=taken)
    with pytest.raises(refunds.RefundRefused):
        resolve(refund, REVERSED, provider_ref="")  # (a) needs the reference
    with pytest.raises(refunds.RefundRefused):
        resolve(refund, NOT_REVERSED, provider_ref="trr_x")  # (b) takes none
    with pytest.raises(refunds.RefundRefused):
        resolve(refund, "maybe")
    for blank in ("", "   "):
        with pytest.raises(refunds.RefundRefused):
            resolve(refund, NOT_REVERSED, reason=blank)  # an explicit, reasoned decision
    assert resolved_entries() == []
    assert Refund.objects.get().reversal_pending
    assert EntryExternalRef.objects.count() == 1


def test_reversed_refuses_a_reference_recorded_anywhere_the_read_back_counts_it_held(
    stripe: FakeStripeClient,
) -> None:
    # One "already recorded" rule for the read-back and the hold check (`_recorded_refs`): a
    # reference on an entry, on a link, or in another refund's confirmed answer still waiting
    # for its record is refused with the same reason, and nothing is written.
    sub, refund = stale_refund(stripe)
    shown = dashboard_reversal(stripe, sub, refund)  # the read-back shows it, for this refund
    other = base.pending_refund_of_another_order(stripe)
    Refund.objects.filter(pk=other.pk).update(
        reversal_pending=False, reversal_refs=[shown], reversal_record_pending=True
    )
    with pytest.raises(refunds.RefundRefused, match="already recorded in the ledger"):
        resolve(refund, REVERSED, provider_ref=shown)
    Refund.objects.filter(pk=other.pk).update(reversal_refs=[])
    EntryExternalRefFactory.create(external_ref=shown)
    with pytest.raises(refunds.RefundRefused, match="already recorded in the ledger"):
        resolve(refund, REVERSED, provider_ref=shown)
    assert resolved_entries() == []
    refund.refresh_from_db()
    assert refund.reversal_pending
    assert refund.reversal_refs == []
    assert services.effective_external_ref(base.reversal_line(sub)) == ""


def test_reversed_refuses_a_refund_whose_reversal_line_is_already_linked(
    stripe: FakeStripeClient,
) -> None:
    sub, refund = stale_refund(stripe)
    services.link_external_ref(base.reversal_line(sub), "trr_backfilled", ctx=base.SYSTEM_CTX)
    with pytest.raises(refunds.RefundRefused):
        resolve(refund, REVERSED, provider_ref="trr_other")
    assert resolved_entries() == []


def test_after_a_resolution_the_sweep_no_longer_alerts(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub, refund = stale_refund(stripe)
    resolve(refund, REVERSED, provider_ref=dashboard_reversal(stripe, sub, refund))
    alerts: list[Alert] = []
    monkeypatch.setattr(refunds, "raise_alert", lambda alert, **kwargs: alerts.append(alert))
    refunds.retry_pending_reversals()
    assert alerts == []


# --- (b) the provider did not reverse ----------------------------------------------------------


def test_not_reversed_rearms_under_a_new_key_and_the_next_sweep_calls_once(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub, refund = stale_refund(stripe)
    old_key = refunds.reversal_key(refund)
    assert old_key == refund.idempotency_key
    keys = keys_used(stripe, monkeypatch)
    resolve(refund, NOT_REVERSED)
    refund.refresh_from_db()
    assert refund.reversal_pending
    assert refund.reversal_call_started_at is None
    new_key = refunds.reversal_key(refund)
    assert new_key != old_key
    [entry] = resolved_entries()
    assert entry["outcome"] == NOT_REVERSED
    assert (entry["old_key"], entry["new_key"]) == (old_key, new_key)
    assert keys == []  # the resolution itself never calls the provider
    assert refunds.retry_pending_reversals() == 1
    assert [key.startswith(new_key) for key in keys] == [True]
    assert len(stripe.reversals) == 1
    assert services.effective_external_ref(base.reversal_line(sub)).startswith("trr_")
    assert refunds.retry_pending_reversals() == 0
    assert len(keys) == 1


def test_a_rearmed_call_that_goes_stale_again_is_audited_again(
    stripe: FakeStripeClient,
) -> None:
    _, refund = stale_refund(stripe)
    resolve(refund, NOT_REVERSED)
    stripe.fail_reversals = 1
    assert refunds.retry_pending_reversals() == 0  # the re-armed call fails: in flight again
    base.age_the_call(21)
    age_the_last_call(21 * 60)
    assert refunds.retry_pending_reversals() == 0
    assert AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_STALE).count() == 2
    resolve(Refund.objects.get(), NOT_REVERSED)  # a second re-arm gets yet another key
    [first, second] = resolved_entries()
    assert second["old_key"] == first["new_key"] != second["new_key"]


# --- refusals ----------------------------------------------------------------------------------


@pytest.mark.parametrize("outcome", [REVERSED, NOT_REVERSED])
def test_a_refund_that_is_not_stale_is_refused(stripe: FakeStripeClient, outcome: str) -> None:
    base.pending_refund(stripe)
    base.age_the_call(19)  # still inside the key window: the sweep handles it
    ref = "trr_dash" if outcome == REVERSED else ""
    with pytest.raises(refunds.RefundRefused):
        resolve(Refund.objects.get(), outcome, provider_ref=ref)
    assert refunds.retry_pending_reversals() == 1  # the sweep finishes it
    with pytest.raises(refunds.RefundRefused):
        resolve(Refund.objects.get(), outcome, provider_ref=ref)  # nothing pending at all
    assert resolved_entries() == []


@pytest.mark.parametrize("first", [REVERSED, NOT_REVERSED])
@pytest.mark.parametrize("second", [REVERSED, NOT_REVERSED])
def test_a_second_resolution_is_refused(stripe: FakeStripeClient, first: str, second: str) -> None:
    sub, refund = stale_refund(stripe)
    shown = dashboard_reversal(stripe, sub, refund) if first == REVERSED else ""
    resolve(refund, first, provider_ref=shown)
    with pytest.raises(refunds.RefundRefused):
        resolve(refund, second, provider_ref="trr_two" if second == REVERSED else "")
    assert len(resolved_entries()) == 1


@pytest.mark.parametrize(
    "who",
    [
        {"platform_role": "support"},
        {"platform_role": "owner"},
        {"platform_staff": True},
        {"is_superuser": True, "is_staff": True},
        {"platform_role": "finance", "is_active": False},
    ],
)
def test_only_an_active_finance_member_resolves(
    stripe: FakeStripeClient, who: dict[str, Any]
) -> None:
    _, refund = stale_refund(stripe)
    actor = UserFactory.create(**who)
    for outcome, ref in ((REVERSED, "trr_dash"), (NOT_REVERSED, "")):
        with pytest.raises(PermissionDenied):
            resolve(refund, outcome, provider_ref=ref, actor=actor)
    assert resolved_entries() == []
    assert Refund.objects.get().reversal_pending


def test_a_resolution_needs_a_step_up_and_the_actor_s_own_context(
    stripe: FakeStripeClient,
) -> None:
    _, refund = stale_refund(stripe)
    with pytest.raises(refunds.StepUpRequired):
        resolve(refund, NOT_REVERSED, step_up=None)
    actor, other = finance(), finance()
    with pytest.raises(PermissionDenied):  # the audited actor is the one who acts
        resolve(refund, NOT_REVERSED, actor=actor, ctx=ctx_of(other))
    assert resolved_entries() == []


def test_the_resolution_is_a_critical_session_action_on_the_floor() -> None:
    action = refunds.STALE_REVERSAL_ACTION
    assert session_policy.DEFAULT_POLICY.group_of(action) == session_policy.GROUP_CRITICAL
    assert action in session_policy.FLOOR_CRITICAL_ACTIONS
    with pytest.raises(ValueError, match="cannot be relaxed"):
        session_policy.parse_policy({"actions": {"sensitive": [action]}})


@pytest.mark.parametrize("outcome", [REVERSED, NOT_REVERSED])
def test_a_dry_run_reports_the_change_and_writes_nothing(
    stripe: FakeStripeClient, outcome: str
) -> None:
    sub, refund = stale_refund(stripe)
    shown = dashboard_reversal(stripe, sub, refund) if outcome == REVERSED else ""
    before = Refund.objects.values().get()
    audits = AuditLog.objects.count()
    changes = resolve(refund, outcome, provider_ref=shown, dry_run=True)
    [change] = changes.changes
    assert change.after is not None
    assert change.after["outcome"] == outcome
    assert Refund.objects.values().get() == before
    assert AuditLog.objects.count() == audits
    assert not EntryExternalRef.objects.exists()


# --- the management command --------------------------------------------------------------------


def test_the_command_resolves_as_the_named_finance_member(stripe: FakeStripeClient) -> None:
    sub, refund = stale_refund(stripe)
    shown = dashboard_reversal(stripe, sub, refund)
    actor = finance()
    out = io.StringIO()
    args = ["resolve_stale_reversal", str(refund.public_id), REVERSED, "--ref", shown]
    args += ["--reason", REASON]
    call_command(*args, "--actor", actor.email, "--dry-run", stdout=out)
    assert "would" in out.getvalue()
    assert resolved_entries() == []
    call_command(*args, "--actor", actor.email, stdout=out)
    row = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_RESOLVED)
    assert (row.actor_id, row.source) == (actor.pk, AuditLog.Source.COMMAND)
    assert (row.after or {})["step_up"] == refunds.StepUp.SERVER_SHELL
    assert services.effective_external_ref(base.reversal_line(sub)) == shown


def test_the_command_refuses_an_unknown_actor_or_refund(stripe: FakeStripeClient) -> None:
    _, refund = stale_refund(stripe)
    support = UserFactory.create(platform_role="support")
    unknown = f"{secrets.token_hex(4)}@example.test"
    for refund_id, email in (
        (str(refund.public_id), unknown),
        (str(refund.public_id), support.email),
        ("00000000-0000-0000-0000-000000000000", finance().email),
    ):
        with pytest.raises(CommandError):
            call_command(
                "resolve_stale_reversal", refund_id, NOT_REVERSED, "--actor", email, "--reason", "x"
            )
    assert resolved_entries() == []


# --- the provider read-back (PAY.9 follow-up) --------------------------------------------------


def test_not_reversed_is_refused_while_the_provider_shows_an_unrecorded_reversal_of_that_amount(
    stripe: FakeStripeClient,
) -> None:
    # The call reversed at the provider and its answer was lost: a re-arm would reverse twice.
    sub, refund = stale_refund(stripe)
    shown = dashboard_reversal(stripe, sub, refund)
    with pytest.raises(refunds.RefundRefused, match="provider shows a reversal"):
        resolve(refund, NOT_REVERSED)
    assert resolved_entries() == []
    assert refunds.reversal_key(Refund.objects.get()) == refund.idempotency_key
    resolve(refund, REVERSED, provider_ref=shown)  # the way out: record what it shows
    assert services.effective_external_ref(base.reversal_line(sub)) == shown


def test_not_reversed_ignores_a_reversal_of_another_amount(stripe: FakeStripeClient) -> None:
    sub, refund = stale_refund(stripe)
    transfer = LedgerEntry.objects.get(vendor_order=sub, kind=engine.TRANSFER).external_ref
    stripe.create_transfer_reversal(transfer_id=transfer, amount_minor=1, idempotency_key="other")
    resolve(refund, NOT_REVERSED)
    assert [entry["provider_checked"] for entry in resolved_entries()] == [True]


def test_reversed_is_refused_unless_the_provider_shows_that_reference_for_that_amount(
    stripe: FakeStripeClient,
) -> None:
    sub, refund = stale_refund(stripe)
    with pytest.raises(refunds.RefundRefused, match="does not show"):
        resolve(refund, REVERSED, provider_ref="trr_typed_by_hand")
    transfer = LedgerEntry.objects.get(vendor_order=sub, kind=engine.TRANSFER).external_ref
    smaller = stripe.create_transfer_reversal(
        transfer_id=transfer, amount_minor=1, idempotency_key="smaller"
    )
    with pytest.raises(refunds.RefundRefused, match="amount"):
        resolve(refund, REVERSED, provider_ref=smaller)
    assert resolved_entries() == []
    assert Refund.objects.get().reversal_pending


def test_without_a_read_back_a_rearm_is_refused_and_a_reference_is_taken_on_trust(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(StripePaymentProvider, "list_transfer_reversals")
    sub, refund = stale_refund(stripe)
    with pytest.raises(refunds.RefundRefused, match="cannot read back"):
        resolve(refund, NOT_REVERSED)
    resolve(refund, REVERSED, provider_ref="trr_attested")
    [entry] = resolved_entries()
    assert entry["provider_checked"] is False
    assert services.effective_external_ref(base.reversal_line(sub)) == "trr_attested"


@pytest.mark.parametrize("outcome", [REVERSED, NOT_REVERSED])
def test_a_read_back_that_fails_refuses_the_resolution(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    sub, refund = stale_refund(stripe)
    shown = dashboard_reversal(stripe, sub, refund) if outcome == REVERSED else ""

    def down(self: Any, **kwargs: Any) -> Any:
        raise ProviderError("Stripe is unavailable")

    monkeypatch.setattr(StripePaymentProvider, "list_transfer_reversals", down)
    with pytest.raises(refunds.RefundRefused, match="read back"):
        resolve(refund, outcome, provider_ref=shown)
    assert resolved_entries() == []


# --- a provider call that may still be in flight ----------------------------------------------


@pytest.mark.parametrize("outcome", [REVERSED, NOT_REVERSED])
def test_a_resolution_waits_for_the_latest_provider_call_to_settle(
    stripe: FakeStripeClient, outcome: str
) -> None:
    sub, refund = stale_refund(stripe)
    shown = dashboard_reversal(stripe, sub, refund) if outcome == REVERSED else ""
    margin = int(refunds.CALL_SETTLE_MARGIN.total_seconds() // 60)
    age_the_last_call(margin - 1)
    with pytest.raises(refunds.RefundRefused, match="in flight"):
        resolve(refund, outcome, provider_ref=shown)
    age_the_last_call(margin + 1)
    resolve(refund, outcome, provider_ref=shown)
    assert len(resolved_entries()) == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("role_groups")
def test_a_rearm_beside_a_sweep_call_still_in_flight_is_refused(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The sweep passed step 1 just inside the key window and is at its provider call when the
    # window closes and staff resolve on another connection: the re-arm must not happen, or the
    # next sweep could reverse again under the new key.
    sub = base.pending_refund(stripe)
    just_inside = timezone.now() - refunds.RETRY_WINDOW + dt.timedelta(minutes=1)
    Refund.objects.update(reversal_call_started_at=just_inside)
    refund = Refund.objects.get()
    outcomes: list[str] = []
    create = stripe.create_transfer_reversal

    def staff_resolve() -> None:
        try:
            resolve(refund, NOT_REVERSED, now=timezone.now() + dt.timedelta(minutes=2))
            outcomes.append("resolved")
        except refunds.RefundRefused as error:
            outcomes.append(str(error))
        finally:
            connections.close_all()

    def racing(**kwargs: Any) -> str:
        if not outcomes:
            worker = threading.Thread(target=staff_resolve)
            worker.start()
            worker.join()
        return create(**kwargs)

    monkeypatch.setattr(stripe, "create_transfer_reversal", racing)
    assert refunds.retry_pending_reversals() == 1
    [outcome] = outcomes
    assert "in flight" in outcome
    assert resolved_entries() == []
    refund = Refund.objects.get()
    assert refund.reversal_rearms == 0
    assert len(stripe.reversals) == 1
    assert services.effective_external_ref(base.reversal_line(sub)).startswith("trr_")


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("role_groups")
def test_a_staff_reference_that_races_into_the_ledger_rolls_the_resolution_back(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The ledger check passed, then another writer linked the same reference before the link:
    # a reference typed by staff is refused and nothing of the resolution stays (unlike a
    # provider-confirmed reference, whose refusal is only flagged).
    sub, refund = stale_refund(stripe)
    shown = dashboard_reversal(stripe, sub, refund)
    other = base.pending_refund_of_another_order(stripe)
    monkeypatch.setattr(refunds, "_refuse_ref_held", lambda refund, ref: None)
    services.link_external_ref(base.reversal_line(other.vendor_order), shown, ctx=base.SYSTEM_CTX)
    with pytest.raises(refunds.RefundRefused, match="already"):
        resolve(refund, REVERSED, provider_ref=shown)
    refund.refresh_from_db()
    assert refund.reversal_pending
    assert refund.reversal_refs == []
    assert resolved_entries() == []
    assert not AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_DONE).exists()
    assert not AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_LINK_REFUSED).exists()
    assert services.effective_external_ref(base.reversal_line(sub)) == ""


# --- the refund tag on every reversal call and the matching by tag and currency ----------------


def test_every_reversal_call_carries_its_refund(stripe: FakeStripeClient) -> None:
    first_time = base.pay(stripe, refund_tests.place_409())
    refund_tests.refund_through(first_time, base.HALF)  # the first attempt, with the refund call
    retried = base.pending_refund_of_another_order(stripe)
    refunds.retry_pending_reversals()  # the retry
    tags = [made.refund_ref for _, made in stripe.reversal_records]
    assert tags == [
        str(Refund.objects.get(vendor_order=first_time).public_id),
        str(retried.public_id),
    ]


def test_reversed_refuses_a_reversal_made_for_another_refund(stripe: FakeStripeClient) -> None:
    sub, refund = stale_refund(stripe)
    other = dashboard_reversal(stripe, sub, refund, tag="00000000-0000-0000-0000-000000000001")
    with pytest.raises(refunds.RefundRefused, match="another refund"):
        resolve(refund, REVERSED, provider_ref=other)
    assert resolved_entries() == []


def test_not_reversed_matches_by_tag_and_falls_back_to_amount_for_untagged_reversals(
    stripe: FakeStripeClient,
) -> None:
    sub, refund = stale_refund(stripe)
    # another refund's reversal of the same amount does not block this refund's re-arm
    dashboard_reversal(stripe, sub, refund, tag="00000000-0000-0000-0000-000000000001")
    resolve(refund, NOT_REVERSED, dry_run=True)
    # this refund's own reversal blocks it, whatever its amount
    dashboard_reversal(stripe, sub, refund, minor=1)
    with pytest.raises(refunds.RefundRefused, match="provider shows a reversal"):
        resolve(refund, NOT_REVERSED)


def test_an_untagged_reversal_of_the_amount_blocks_a_rearm(stripe: FakeStripeClient) -> None:
    sub, refund = stale_refund(stripe)
    dashboard_reversal(stripe, sub, refund, tag="")  # made before the tag existed
    with pytest.raises(refunds.RefundRefused, match="provider shows a reversal"):
        resolve(refund, NOT_REVERSED)


def test_a_reversal_in_another_currency_never_matches(stripe: FakeStripeClient) -> None:
    sub, refund = stale_refund(stripe)
    shown = dashboard_reversal(stripe, sub, refund, tag="")
    transfer, made = stripe.reversal_records[-1]
    stripe.reversal_records[-1] = (transfer, dataclasses.replace(made, currency="USD"))
    with pytest.raises(refunds.RefundRefused, match="another amount"):
        resolve(refund, REVERSED, provider_ref=shown)
    resolve(refund, NOT_REVERSED)  # an untagged reversal in another currency does not block
    assert [entry["outcome"] for entry in resolved_entries()] == [NOT_REVERSED]


def test_a_malformed_read_back_refuses_the_resolution(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, refund = stale_refund(stripe)

    def malformed(transfer_id: str) -> Any:
        raise StripeError("Unexpected Stripe answer on a transfer's reversals")

    monkeypatch.setattr(stripe, "list_transfer_reversals", malformed)
    with pytest.raises(refunds.RefundRefused, match="read back"):
        resolve(refund, NOT_REVERSED)
    assert resolved_entries() == []


# --- the untagged fallback, bounded in time and by rival refunds ---------------------------------


def tag_deployed(monkeypatch: pytest.MonkeyPatch, *, hours_from_now: int) -> None:
    """Where the reversal tag's deploy sits (the applied time of `refunds.TAG_MIGRATION`)."""
    cutoff = timezone.now() + dt.timedelta(hours=hours_from_now)
    monkeypatch.setattr(refunds, "_tag_cutoff", lambda: cutoff)


def test_an_untagged_reversal_from_before_the_tag_can_be_claimed(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub, refund = stale_refund(stripe)
    legacy = dashboard_reversal(stripe, sub, refund, tag="")
    tag_deployed(monkeypatch, hours_from_now=1)  # the reversal predates the tag's deploy
    resolve(refund, REVERSED, provider_ref=legacy)
    assert services.effective_external_ref(base.reversal_line(sub)) == legacy


def test_an_untagged_reversal_made_after_the_tag_cannot_be_claimed(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub, refund = stale_refund(stripe)
    tag_deployed(monkeypatch, hours_from_now=-1)
    by_hand = dashboard_reversal(stripe, sub, refund, tag="")  # e.g. made on the dashboard
    with pytest.raises(refunds.RefundRefused, match="after the tag"):
        resolve(refund, REVERSED, provider_ref=by_hand)
    with pytest.raises(refunds.RefundRefused, match="provider shows a reversal"):
        resolve(refund, NOT_REVERSED)  # blocking a re-arm, it still counts: the safe side
    assert resolved_entries() == []


def untagged_reversal_at(
    stripe: FakeStripeClient, sub: VendorOrder, refund: Refund, at: dt.datetime
) -> str:
    """An untagged reversal of the refund's amount that the provider dates `at`."""
    ref = dashboard_reversal(stripe, sub, refund, tag="")
    transfer, made = stripe.reversal_records[-1]
    stripe.reversal_records[-1] = (transfer, dataclasses.replace(made, created=at))
    return ref


def test_a_lost_pre_tag_first_reversal_older_than_the_refund_row_blocks_a_rearm(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Lane-b's case: a direct refund calls the provider before it saves the refund row, so the
    # first call's reversal (made before the tag, its answer lost) is older than the row. It
    # must still block a re-arm, or the transfer is reversed twice; and it can be claimed.
    sub, refund = stale_refund(stripe)
    first_call = untagged_reversal_at(
        stripe, sub, refund, refund.created_at - dt.timedelta(seconds=5)
    )
    tag_deployed(monkeypatch, hours_from_now=1)
    with pytest.raises(refunds.RefundRefused, match="provider shows a reversal"):
        resolve(refund, NOT_REVERSED)
    resolve(refund, REVERSED, provider_ref=first_call)  # inside `CLAIM_MARGIN`
    assert services.effective_external_ref(base.reversal_line(sub)) == first_call


def test_an_untagged_reversal_far_older_than_the_refund_is_not_claimed_but_blocks(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub, refund = stale_refund(stripe)
    earlier = refund.created_at - refunds.CLAIM_MARGIN - dt.timedelta(seconds=1)
    older = untagged_reversal_at(stripe, sub, refund, earlier)
    tag_deployed(monkeypatch, hours_from_now=1)
    with pytest.raises(refunds.RefundRefused, match="before the refund"):
        resolve(refund, REVERSED, provider_ref=older)
    with pytest.raises(refunds.RefundRefused, match="provider shows a reversal"):
        resolve(refund, NOT_REVERSED)  # no date bound when blocking a re-arm
    assert resolved_entries() == []


def test_the_tag_cutoff_is_read_from_the_applied_migration() -> None:
    app, name = refunds.TAG_MIGRATION
    applied = MigrationRecorder.Migration.objects.get(app=app, name=name).applied
    assert applied is not None
    assert refunds._tag_cutoff() == applied


def test_without_a_recorded_cutoff_no_untagged_reversal_is_claimed(
    stripe: FakeStripeClient,
) -> None:
    sub, refund = stale_refund(stripe)
    legacy = dashboard_reversal(stripe, sub, refund, tag="")
    app, name = refunds.TAG_MIGRATION
    MigrationRecorder.Migration.objects.filter(app=app, name=name).delete()
    assert refunds._tag_cutoff() is None
    with pytest.raises(refunds.RefundRefused, match="after the tag"):
        resolve(refund, REVERSED, provider_ref=legacy)
    with pytest.raises(refunds.RefundRefused, match="provider shows a reversal"):
        resolve(refund, NOT_REVERSED)
    assert resolved_entries() == []


def test_two_stale_refunds_of_one_amount_cannot_trade_an_untagged_reversal(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Lane-b's case: refunds A and B of one amount on one transfer, both stale, and one
    # untagged reversal that the provider made for A. Staff must not give it to B (A would
    # then re-arm and reverse again), nor re-arm either of them while it is unrecorded.
    sub = base.pay(stripe, refund_tests.place_409())
    stripe.fail_reversals = 2
    refund_tests.refund_through(sub, base.HALF)
    refund_tests.refund_through(sub, base.HALF)
    a, b = Refund.objects.filter(vendor_order=sub).order_by("id")
    assert a.reversal_pending
    assert b.reversal_pending
    assert a.transfer_reversed == b.transfer_reversed
    base.age_the_call(21)
    age_the_last_call(21 * 60)
    refunds.retry_pending_reversals()  # both go stale
    for_a = dashboard_reversal(stripe, sub, a, tag="")
    tag_deployed(monkeypatch, hours_from_now=1)
    with pytest.raises(refunds.RefundRefused, match="another pending refund"):
        resolve(b, REVERSED, provider_ref=for_a)
    with pytest.raises(refunds.RefundRefused, match="another pending refund"):
        resolve(a, REVERSED, provider_ref=for_a)  # ambiguous for A too: by hand
    for refund in (a, b):
        with pytest.raises(refunds.RefundRefused, match="provider shows a reversal"):
            resolve(refund, NOT_REVERSED)
    assert resolved_entries() == []
    assert len(stripe.reversals) == 1


def test_a_refund_saved_just_after_an_untagged_reversal_is_a_rival_for_it(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Refund B's row is saved after its provider calls, so B's own untagged reversal can be up
    # to `CLAIM_MARGIN` older than B's row. Claiming that reversal for an older refund A must
    # be refused, or B's re-arm would later reverse a second time. Pins the margin on the rival
    # query: without it B (saved after the reversal) would not count.
    sub = base.pay(stripe, refund_tests.place_409())
    stripe.fail_reversals = 2
    refund_tests.refund_through(sub, base.HALF)
    refund_tests.refund_through(sub, base.HALF)
    a, b = Refund.objects.filter(vendor_order=sub).order_by("id")
    now = timezone.now()
    Refund.objects.filter(pk=a.pk).update(created_at=now - dt.timedelta(minutes=10))
    Refund.objects.filter(pk=b.pk).update(created_at=now)
    base.age_the_call(21)
    age_the_last_call(21 * 60)
    refunds.retry_pending_reversals()  # both go stale
    a.refresh_from_db()
    b.refresh_from_db()
    within = b.created_at - refunds.CLAIM_MARGIN + dt.timedelta(seconds=30)
    for_b = untagged_reversal_at(stripe, sub, b, within)
    tag_deployed(monkeypatch, hours_from_now=1)
    with pytest.raises(refunds.RefundRefused, match="another pending refund"):
        resolve(a, REVERSED, provider_ref=for_b)
    assert resolved_entries() == []
    assert a.reversal_pending
