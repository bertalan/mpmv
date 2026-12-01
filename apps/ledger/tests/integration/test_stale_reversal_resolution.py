"""PAY.9: staff resolve a transfer reversal left in flight past the provider's key window.

PAY.8 never calls the provider again for a reversal whose first call is older than
`refunds.RETRY_WINDOW`: it audits `ledger.refund_reversal_stale` and alerts staff. A member of
the Finance and payments role checks the provider dashboard and then records exactly one outcome:
the provider reversed (its reference finishes the refund like a confirmed retry, no provider
call), or it did not (the retry is re-armed under a new provider key, so the next sweep calls the
provider once).
"""

import io
import secrets
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.core.audit import AuditContext, user_context
from apps.core.models import AuditLog
from apps.core.opschecks import Alert
from apps.ledger import engine, refunds, services
from apps.ledger.models import EntryExternalRef, LedgerEntry, Refund
from apps.ledger.tests.factories import EntryExternalRefFactory
from apps.ledger.tests.integration import test_refunds as refund_tests
from apps.ledger.tests.integration import test_reversal_ref_link as base
from apps.orders.models import VendorOrder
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


def stale_refund(stripe: FakeStripeClient) -> tuple[VendorOrder, Refund]:
    """A refund whose reversal failed, now in flight past the key window: the sweep flagged it."""
    sub = base.pending_refund(stripe)
    base.age_the_call(21)
    assert refunds.retry_pending_reversals() == 0
    assert AuditLog.objects.filter(action=refunds.REFUND_REVERSAL_STALE).count() == 1
    return sub, Refund.objects.get()


def resolve(refund: Refund, outcome: str, **kwargs: Any) -> Any:
    actor = kwargs.pop("actor", None) or finance()
    return refunds.resolve_stale_reversal(
        refund,
        outcome,
        actor=actor,
        ctx=kwargs.pop("ctx", None) or ctx_of(actor),
        stepped_up=kwargs.pop("stepped_up", True),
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
    calls = base.reversal_calls(stripe)
    actor = finance()
    resolve(refund, REVERSED, provider_ref="trr_dashboard1", actor=actor)
    assert base.reversal_calls(stripe) == calls
    refund.refresh_from_db()
    assert not refund.reversal_pending
    assert not refund.reversal_record_pending
    assert refund.reversal_call_started_at is None
    assert refund.reversal_refs == ["trr_dashboard1"]
    # finished exactly like a confirmed retry: the link and the done audit entry
    assert services.effective_external_ref(base.reversal_line(sub)) == "trr_dashboard1"
    done = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_DONE).after
    assert done is not None
    assert done["reversal_refs"] == ["trr_dashboard1"]
    [entry] = resolved_entries()
    assert entry["outcome"] == REVERSED
    assert entry["reversal_ref"] == "trr_dashboard1"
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
    _, refund = stale_refund(stripe)
    resolve(refund, REVERSED, provider_ref="trr_dash")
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
    _, refund = stale_refund(stripe)
    resolve(refund, first, provider_ref="trr_one" if first == REVERSED else "")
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


def test_a_resolution_needs_a_fresh_step_up(stripe: FakeStripeClient) -> None:
    _, refund = stale_refund(stripe)
    with pytest.raises(refunds.StepUpRequired):
        resolve(refund, NOT_REVERSED, stepped_up=False)
    assert resolved_entries() == []


@pytest.mark.parametrize("outcome", [REVERSED, NOT_REVERSED])
def test_a_dry_run_reports_the_change_and_writes_nothing(
    stripe: FakeStripeClient, outcome: str
) -> None:
    _, refund = stale_refund(stripe)
    before = Refund.objects.values().get()
    audits = AuditLog.objects.count()
    changes = resolve(
        refund, outcome, provider_ref="trr_dash" if outcome == REVERSED else "", dry_run=True
    )
    [change] = changes.changes
    assert change.after is not None
    assert change.after["outcome"] == outcome
    assert Refund.objects.values().get() == before
    assert AuditLog.objects.count() == audits
    assert not EntryExternalRef.objects.exists()


# --- the management command --------------------------------------------------------------------


def test_the_command_resolves_as_the_named_finance_member(stripe: FakeStripeClient) -> None:
    sub, refund = stale_refund(stripe)
    actor = finance()
    out = io.StringIO()
    args = ["resolve_stale_reversal", str(refund.public_id), REVERSED, "--ref", "trr_cli"]
    args += ["--reason", REASON]
    call_command(*args, "--actor", actor.email, "--dry-run", stdout=out)
    assert "would" in out.getvalue()
    assert resolved_entries() == []
    call_command(*args, "--actor", actor.email, stdout=out)
    row = AuditLog.objects.get(action=refunds.REFUND_REVERSAL_RESOLVED)
    assert (row.actor_id, row.source) == (actor.pk, AuditLog.Source.COMMAND)
    assert services.effective_external_ref(base.reversal_line(sub)) == "trr_cli"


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
