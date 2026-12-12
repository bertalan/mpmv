"""ORD.20 (2/3): amendments that move money, on real PostgreSQL with the Stripe double.

Seed vendor order (spec 07, ORD.20): A 2 x 50.00 and B 1 x 30.00 net at 22 %, shipping 10.00 net,
gross 170.80, 10 % commission rule on the goods (13.00). Owner decision on #564: an amendment
gives back the commission of its recompute (3.00 for B, 1.00 for A's lower price), while an
ordinary PAY.4 refund keeps the pro rata of the refunded gross (2.79 for B under this rule; the
two agree under a rule on goods and shipping, `RULE_WITH_SHIPPING`). Stripe is doubled only
behind our own `StripeClient`. Every assertion of an outcome says in plain words what was
expected and what happened (owner, 2026-11-16: control tests with intelligible answers).
"""

import datetime as dt
import inspect
import re
import secrets
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts import levels
from apps.accounts.tests.factories import UserFactory
from apps.core.audit import AuditContext
from apps.core.i18n import primary_language
from apps.core.models import AuditLog
from apps.core.services import FLAG_CACHE
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.ledger import refunds, settlement
from apps.ledger.models import LedgerEntry, Refund
from apps.ledger.refund_engine import InvalidRefundRequest, RefundSelection
from apps.ledger.tests.integration.test_refunds import SECRET, set_operator, webhook
from apps.orders import amendment_engine as am
from apps.orders import amendments, services
from apps.orders.models import AmendmentState, OrderAmendment, VendorOrder
from apps.orders.services import place_order
from apps.orders.tests.control import plainly
from apps.orders.tests.integration.test_place_order import FakeTax, line, preview, vendor_of
from apps.payments import registry
from apps.payments.models import Payment
from apps.payments.stripe_provider import StripePaymentProvider, provider_from_settings
from apps.payments.tests.fake_stripe import FakeStripeClient
from apps.shipping.models import ShippingMethod
from apps.shipping.tests.factories import (
    ShippingMethodFactory,
    ShippingMethodTranslationFactory,
    ShippingZoneFactory,
    WeightBandFactory,
)
from apps.tax import engine as tax
from apps.tax.tests.factories import TaxRateFactory, VendorTaxProfileFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory
from tests.i18n import translated

pytestmark = pytest.mark.django_db

D = Decimal


def _refusal(msgid: str) -> str:
    """A refusal as the primary language words it: the full sentence, never a word of it
    (I18N.26). Outside English a missing translation fails here instead of passing."""
    found = translated(msgid)
    if primary_language() != "en":
        assert found != msgid, f"{msgid!r} must be translated into {primary_language()}"
    return found


def withdrawn() -> str:
    return _refusal(
        "The customer has withdrawn from this package, so it can no longer be changed: "
        "the withdrawal and its refund run on the current version."
    )


def staff_draft() -> str:
    return _refusal(
        "This draft was started by platform staff: only that side may change or apply it."
    )


CTX = AuditContext(actor_label="vendor:test", source=AuditLog.Source.VENDOR)
ROME = {"line1": "1 Via Test", "city": "Roma", "postcode": "00100", "country": "IT"}
RULE = {
    "rule_id": "ord20",
    "version": 1,
    "percent": "10.00",
    "base": "net_goods",
    "fee_percent": "0.00",
    "fee_fixed": "0.00",
    "fee_base": "gross_paid",
    "promo_label": "",
}
RULE_WITH_SHIPPING = {**RULE, "rule_id": "ord20-shipping", "base": "net_goods_and_shipping"}
DOMESTIC = FakeTax(rate=D("22"), reason=tax.REASON_DOMESTIC_VENDOR_COUNTRY)
CUSTOMER_ASKED = {"channel": "email", "date": "2026-11-16", "text": "Please fix my house number"}


@pytest.fixture
def stripe(settings: Any) -> Iterator[FakeStripeClient]:
    """The Stripe double behind our own provider (as in `test_refunds`)."""
    client = FakeStripeClient(confirm=False, refund_fee_minor=120)
    provider = StripePaymentProvider(client, webhook_secret=SECRET)
    settings.PAYMENT_PROVIDER = "stripe"
    registry.unregister_provider("stripe")
    registry.register_provider(lambda: provider)
    yield client
    registry.unregister_provider("stripe")
    registry.register_provider(provider_from_settings)


@pytest.fixture(autouse=True)
def _setup() -> Iterator[None]:
    FLAG_CACHE.clear()
    PlatformOperatorFactory.create(
        valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC), open_ended=True, country="IT"
    )
    TaxRateFactory.create(
        country="IT", category=tax.STANDARD, rate=D("22"), valid_from=utc(2020, 1, 1)
    )
    yield
    FLAG_CACHE.clear()


def method(seller: Vendor, cost: str, *, zone: Any = None) -> None:
    found = ShippingMethodFactory.create(
        vendor=seller,
        zone=zone or ShippingZoneFactory.create(vendor=seller, countries=["IT"]),
        key="standard",
        is_default=True,
        min_delivery_days=1,
        max_delivery_days=5,
    )
    ShippingMethodTranslationFactory.create(method=found, name="Standard", status="published")
    WeightBandFactory.create(method=found, from_kg=D("0"), to_kg=D("30"), cost_net=D(cost))


def seller() -> Vendor:
    """An Italian vendor without OSS, standard shipping 10.00 net in Italy, 5 days."""
    found = VendorFactory.create(status=Vendor.Status.ACTIVE, country="IT", sells_online=True)
    VendorTaxProfileFactory.create(vendor=found, valid_from=utc(2020, 1, 1))
    method(found, "10.00")
    return found


def place_seed(
    stripe: FakeStripeClient,
    owner: Vendor | None = None,
    *,
    rule: dict[str, Any] | None = None,
    stock: int = 10,
    **kw: Any,
) -> VendorOrder:
    """The ORD.20 seed, placed, paid through the Stripe double and transferred."""
    owner = owner or seller()
    from apps.catalog.models import Product
    from apps.catalog.tests.factories import ProductFactory

    def product(price: str) -> Product:
        return ProductFactory.create(
            vendor=owner,
            status=Product.Status.PUBLISHED,
            stock_qty=stock,
            price_net=D(price),
            weight_kg=D("0.500"),
            fiscal_category=tax.STANDARD,
        )

    a, b = product("50.00"), product("30.00")
    order, _ = place_order(
        preview(
            vendor_of(
                a,
                line(a, 2, title="A", tax=DOMESTIC),
                line(b, 1, title="B", tax=DOMESTIC),
                shipping_net=D("10.00"),
                shipping_tax=DOMESTIC,
                shipping_choice={"key": "standard", "label": "Standard", "max_days": 5},
                commission_snapshot=rule or RULE,
            ),
            shipping_address=ROME,
            billing_address=ROME,
            **kw,
        ),
        ctx=CTX,
        now=timezone.now(),
    )
    assert order is not None
    assert order.grand_total == D("170.80"), plainly(
        "the seed order must total 170.80", f"it totals {order.grand_total}"
    )
    event = f"evt_{secrets.token_hex(6)}"
    assert webhook(stripe, order, order.payment_intent_ref, event).status_code == 200
    settlement.transfer_payment(Payment.objects.get(provider_ref=order.payment_intent_ref))
    return order.vendor_orders.get()


def owner_of(sub: VendorOrder) -> Any:
    return VendorMemberFactory.create(vendor=sub.vendor, role="owner").user


def key_of(sub: VendorOrder, sku_title: str) -> str:
    return str(sub.lines.get(title=sku_title).public_id)


def draft(sub: VendorOrder, actor: Any, *changes: am.AmendmentChange, **kw: Any) -> Any:
    kw.setdefault("reason", "Out of stock at the supplier")
    found, _ = amendments.draft_amendment(sub, list(changes), actor=actor, ctx=CTX, **kw)
    assert found is not None
    return found


def confirm(amendment: OrderAmendment, actor: Any) -> str:
    """A fresh passkey grant for exactly this amendment (what the CORE.25 prompt mints)."""
    ask = amendments.amendment_passkey(amendment)
    assert ask is not None
    session = secrets.token_hex(16)
    levels.create_grant(session, actor, ask.action, ask.digest, ttl=120)
    return session


def apply_now(*args: Any, **kw: Any) -> Any:
    """Apply, then run what waits for the commit (the refund's submission): the test runs in
    one transaction that never commits."""
    with TestCase.captureOnCommitCallbacks(execute=True):
        return amendments.apply_amendment(*args, **kw)


def cancel_now(*args: Any, **kw: Any) -> Any:
    with TestCase.captureOnCommitCallbacks(execute=True):
        return amendments.cancel_rest_of_package(*args, **kw)


def apply(amendment: OrderAmendment, actor: Any, **kw: Any) -> Any:
    kw.setdefault("passkey_session", confirm(amendment, actor))
    return apply_now(amendment, actor=actor, ctx=CTX, **kw)


def rows(sub: VendorOrder, after_id: int = 0) -> list[tuple[str, Decimal]]:
    return [
        (e.kind, e.amount)
        for e in LedgerEntry.objects.filter(vendor_order=sub, pk__gt=after_id).order_by("id")
    ]


def last_id(sub: VendorOrder) -> int:
    entry = LedgerEntry.objects.filter(vendor_order=sub).order_by("-id").first()
    return entry.pk if entry else 0


def assert_balanced(sub: VendorOrder, when: str, *, versions: bool = True) -> None:
    """The ledger of the package sums to zero after each version: the customer's money (sale and
    refunds) equals what the platform kept and what the vendor got (commission, collection cost,
    transfer and its reversals). The refund fee is the one line outside: a debit the vendor owes
    the platform, settled against later transfers. And what the customer paid net of refunds is
    the current version's gross."""
    entries = LedgerEntry.objects.filter(vendor_order=sub)
    total = sum((e.amount for e in entries.exclude(kind="refund_fee")), D("0"))
    assert total == 0, plainly(f"the package's ledger must sum to zero {when}", f"it sums {total}")
    if not versions:  # an ordinary refund moves money without writing a version
        return
    sub.refresh_from_db()
    assert sub.current_version is not None
    charged = sum((e.amount for e in entries.filter(kind__in=["sale", "shipping"])), D("0"))
    refunded = -sum((e.amount for e in entries.filter(kind="refund")), D("0"))
    assert charged - refunded == sub.current_version.gross_total, plainly(
        f"what the customer paid net of refunds must be the current version's gross {when}",
        f"it is {charged - refunded} against {sub.current_version.gross_total}",
    )


# --- the regression cases ----------------------------------------------------------------------


def test_removing_b_applies_v2_refunds_36_60_and_reverses_3_00_with_one_refund_fee(
    stripe: FakeStripeClient,
) -> None:
    sub = place_seed(stripe)
    assert_balanced(sub, "after v1")
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    apply(amendment, actor)

    sub.refresh_from_db()
    assert getattr(sub.current_version, "number", None) == 2, plainly(
        "removing B must apply v2 at once", f"the current version is {sub.current_version}"
    )
    refund = Refund.objects.get(vendor_order=sub)
    assert refund.refunded_gross == D("36.60"), plainly(
        "removing B must refund 36.60", f"it refunded {refund.refunded_gross}"
    )
    assert refund.commission_reversal == D("3.00"), plainly(
        "removing B must give back 3.00 commission", f"it gave back {refund.commission_reversal}"
    )
    fees = LedgerEntry.objects.filter(vendor_order=sub, kind="refund_fee")
    assert (fees.count(), refund.refund_fee > 0) == (1, True), plainly(
        "a removal the vendor makes must write one refund fee", f"{fees.count()} fee line(s)"
    )
    assert refund.amendment_id == amendment.pk
    assert refund.fee_exclusion_reason == ""
    amendment.refresh_from_db()
    assert amendment.state == AmendmentState.APPLIED
    assert amendment.refund_ref == str(refund.public_id)
    assert stripe.calls.count("create_refund") == 1, plainly(
        "the refund must be submitted to the provider in the same step",
        f"the provider saw {stripe.calls.count('create_refund')} refund call(s)",
    )
    assert_balanced(sub, "after v2")


def test_the_removal_writes_the_same_ledger_rows_as_a_pay7_refund_of_line_b(
    stripe: FakeStripeClient,
) -> None:
    amended = place_seed(stripe, rule=RULE_WITH_SHIPPING)
    refunded = place_seed(stripe, rule=RULE_WITH_SHIPPING)
    actor = owner_of(amended)
    start_a, start_b = last_id(amended), last_id(refunded)
    apply(draft(amended, actor, am.RemoveLine(key_of(amended, "B"))), actor)
    refunds.refund_through_platform(
        refunded,
        RefundSelection("line", ((refunded.lines.get(title="B").pk, 1),)),
        request_id=secrets.token_urlsafe(12),
        actor=VendorMemberFactory.create(vendor=refunded.vendor, role="staff").user,
        ctx=CTX,
    )
    assert rows(amended, start_a) == rows(refunded, start_b), plainly(
        "removing B by amendment must write the same ledger rows as a PAY.7 refund of line B",
        f"the amendment wrote {rows(amended, start_a)} and the refund {rows(refunded, start_b)}",
    )


def test_lowering_a_to_45_refunds_12_20_and_reverses_1_00(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    apply(draft(sub, actor, am.ChangePrice(key_of(sub, "A"), D("45.00"))), actor)
    refund = Refund.objects.get(vendor_order=sub)
    assert (refund.refunded_gross, refund.commission_reversal) == (D("12.20"), D("1.00")), plainly(
        "lowering A to 45.00 must refund 12.20 and give back 1.00 commission",
        f"it refunded {refund.refunded_gross} and gave back {refund.commission_reversal}",
    )
    assert_balanced(sub, "after the lower price")


def test_a_second_version_keeps_the_ledger_at_zero(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor)
    sub.refresh_from_db()
    apply(draft(sub, actor, am.ChangePrice(key_of(sub, "A"), D("45.00"))), actor)
    sub.refresh_from_db()
    assert sub.current_version is not None
    assert sub.current_version.number == 3
    assert_balanced(sub, "after v3")


# --- refund-fee exemption (owner, 2026-11-16) --------------------------------------------------


def milan_seller() -> Vendor:
    """Shipping 10.00 in Italy, 6.00 to Milan postcodes (a cheaper zone of the same territory)."""
    found = seller()
    milan = ShippingZoneFactory.create(
        vendor=found, countries=["IT"], postcode_patterns=["20*"], priority=10
    )
    method(found, "6.00", zone=milan)
    assert ShippingMethod.objects.filter(vendor=found).count() == 2
    return found


def fix_to_milan() -> am.ChangeAddress:
    return am.ChangeAddress(
        address={"line1": "3 Via Nuova", "city": "Milano", "postcode": "20121", "country": "IT"},
        requested_by_customer=True,
    )


def test_a_customer_requested_correction_refunding_shipping_charges_no_refund_fee(
    stripe: FakeStripeClient,
) -> None:
    sub = place_seed(stripe, milan_seller())
    actor = owner_of(sub)
    amendment = draft(sub, actor, fix_to_milan(), customer_request=CUSTOMER_ASKED)
    assert amendment.kind == "minor", plainly(
        "an address fix asked by the customer, same territory, cheaper shipping, must be minor",
        f"it was {amendment.kind}: {amendment.reasons}",
    )
    apply(amendment, actor)
    refund = Refund.objects.get(vendor_order=sub)
    assert refund.refunded_gross == D("4.88"), plainly(
        "the cheaper shipping must be refunded with its VAT: 4.00 + 0.88 = 4.88",
        f"{refund.refunded_gross} was refunded",
    )
    assert refund.fee_exclusion_reason == "customer_requested_amendment", plainly(
        "a refund from an address correction the customer asked for must carry the exclusion "
        "reason customer_requested_amendment",
        f"it carries {refund.fee_exclusion_reason!r}",
    )
    fee_lines = LedgerEntry.objects.filter(vendor_order=sub, kind="refund_fee")
    assert (refund.refund_fee, fee_lines.exists()) == (0, False), plainly(
        "a refund from an address correction the customer asked for must not charge a refund fee",
        f"a fee of {refund.refund_fee} was written ({fee_lines.count()} line(s))",
    )
    excluded = AuditLog.objects.get(action="ledger.refund_fee_excluded")
    assert (excluded.after or {})["reason"] == "customer_requested_amendment"
    assert (excluded.after or {})["amendment"] == str(amendment.public_id)
    assert_balanced(sub, "after the address correction")


def test_a_customer_request_attached_to_a_vendor_removal_keeps_the_refund_fee(
    stripe: FakeStripeClient,
) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")), customer_request=CUSTOMER_ASKED)
    apply(amendment, actor)
    refund = Refund.objects.get(vendor_order=sub)
    assert (refund.fee_exclusion_reason, refund.refund_fee > 0) == ("", True), plainly(
        "only an address correction the customer asked for is exempt; a line the vendor removes "
        "keeps the refund fee even with a customer request attached",
        f"the exclusion is {refund.fee_exclusion_reason!r} and the fee {refund.refund_fee}",
    )


def test_the_exclusion_reason_cannot_be_set_by_hand(stripe: FakeStripeClient) -> None:
    for service in (refunds.refund_through_platform, refunds.refund_by_platform):
        names = set(inspect.signature(service).parameters)
        assert not {"fee_exclusion_reason", "amendment", "exclusion"} & names, plainly(
            f"{service.__name__} must not let a person set the amendment exclusion",
            f"it takes {sorted(names)}",
        )
    sub = place_seed(stripe)
    with pytest.raises(IntegrityError), transaction.atomic():
        Refund.objects.create(
            vendor=sub.vendor,
            vendor_order=sub,
            channel="through_platform",
            idempotency_key=secrets.token_hex(8),
            refunded_gross=D("1.00"),
            fee_exclusion_reason="customer_requested_amendment",
        )


# --- the passkey (CORE.25) ---------------------------------------------------------------------


def test_a_refund_asks_a_fresh_passkey_even_with_the_window_open(
    stripe: FakeStripeClient,
) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    ask = amendments.amendment_passkey(amendment)
    assert getattr(ask, "action", None) == "vendor_refund", plainly(
        "a vendor amendment that refunds must spend the PAY.7 vendor_refund grant",
        f"it asks {ask}",
    )
    # An open window is a session flag; the service never reads it for a critical action.
    window = secrets.token_hex(16)
    levels.create_grant(window, actor, "export", "anything", ttl=900)
    with pytest.raises(amendments.PasskeyRequired):
        apply_now(amendment, actor=actor, ctx=CTX, passkey_session=window)
    assert not Refund.objects.filter(vendor_order=sub).exists()
    assert stripe.calls.count("create_refund") == 0
    amendment.refresh_from_db()
    assert amendment.state == AmendmentState.DRAFT


def test_a_grant_is_void_after_a_draft_edit_and_is_spent_once(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    session = confirm(amendment, actor)
    amendments.revise_amendment(
        amendment, [am.ChangePrice(key_of(sub, "A"), D("45.00"))], actor=actor, ctx=CTX
    )
    amendment.refresh_from_db()
    assert amendment.revision == 2
    with pytest.raises(amendments.PasskeyRequired):
        apply_now(amendment, actor=actor, ctx=CTX, passkey_session=session)
    fresh = confirm(amendment, actor)
    apply_now(amendment, actor=actor, ctx=CTX, passkey_session=fresh)
    assert Refund.objects.get(vendor_order=sub).refunded_gross == D("12.20")
    assert AuditLog.objects.filter(action="orders.amendment_edited").count() == 1


def test_a_grant_for_one_amendment_does_not_apply_another(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    other = place_seed(stripe, sub.vendor)
    actor = owner_of(sub)
    mine = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    theirs = draft(other, actor, am.RemoveLine(key_of(other, "B")))
    session = confirm(mine, actor)
    with pytest.raises(amendments.PasskeyRequired):
        apply_now(theirs, actor=actor, ctx=CTX, passkey_session=session)


# --- the 14-day deadline and the staff alert ---------------------------------------------------


def test_an_amendment_refund_is_due_within_14_days_and_alerts_once_then_once_overdue(
    stripe: FakeStripeClient, caplog: pytest.LogCaptureFixture
) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    stripe.refund_status = "pending"
    moment = timezone.now()
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor, now=moment)
    refund = Refund.objects.get(vendor_order=sub)
    assert refund.due_by == moment + dt.timedelta(days=14), plainly(
        "an amendment refund must be due 14 days after the event", f"it is due {refund.due_by}"
    )
    assert refund.provider_status == "pending"
    assert refund.succeeded_at is None

    def alerts() -> list[str]:
        return [r.getMessage() for r in caplog.records if r.name == "mpmv.alerts"]

    caplog.set_level("ERROR", logger="mpmv.alerts")
    assert refunds.alert_refunds_near_due(now=moment + dt.timedelta(days=9, hours=23)) == 0, (
        plainly("no alert may fire earlier than 4 days before the deadline", f"{alerts()}")
    )
    day10 = moment + dt.timedelta(days=10)
    assert refunds.alert_refunds_near_due(now=day10) == 1
    assert refunds.alert_refunds_near_due(now=day10 + dt.timedelta(hours=7)) == 0
    assert refunds.alert_refunds_near_due(now=day10 + dt.timedelta(days=3)) == 0
    overdue = moment + dt.timedelta(days=14, minutes=1)
    assert refunds.alert_refunds_near_due(now=overdue) == 1
    assert refunds.alert_refunds_near_due(now=overdue + dt.timedelta(days=5)) == 0, plainly(
        "after the overdue alert nothing more may be sent", f"{alerts()}"
    )
    sent = alerts()
    assert len(sent) == 2, plainly(
        "an unconfirmed refund must alert staff exactly twice: 4 days before and when overdue",
        f"{len(sent)} alerts were raised: {sent}",
    )
    assert f"refund-due:{refund.public_id}" in sent[0]
    assert f"refund-overdue:{refund.public_id}" in sent[1]
    assert "OVERDUE" in sent[1]


def test_a_succeeded_refund_never_alerts(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor)
    refund = Refund.objects.get(vendor_order=sub)
    assert refund.succeeded_at is not None
    assert refunds.alert_refunds_near_due(now=timezone.now() + dt.timedelta(days=20)) == 0


def test_no_refund_code_states_a_30_day_term() -> None:
    assert refunds.REFUND_DUE_DAYS == 14
    root = Path(__file__).resolve().parents[4]
    for name in (
        "apps/ledger/refunds.py",
        "apps/ledger/models.py",
        "apps/orders/amendments.py",
        "apps/orders/amendment_engine.py",
    ):
        text = (root / name).read_text()
        assert not re.search(r"\b30[ -]?(day|giorni|Tage|jours|días)", text), plainly(
            f"{name} must never state a 30-day refund term", "it does"
        )


# --- dry run, audit, failures ------------------------------------------------------------------


def test_the_dry_run_moves_nothing(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    before = rows(sub)
    changes = apply_now(amendment, actor=actor, ctx=CTX, dry_run=True)
    estimate = [c for c in changes.changes if c.model == "ledger.refund"]
    assert estimate
    assert estimate[0].after is not None
    assert estimate[0].after["refunded_gross"] == D("36.60")
    assert estimate[0].after["estimate"] is True
    assert rows(sub) == before, plainly("a dry run must write no ledger line", "it did")
    assert not Refund.objects.filter(vendor_order=sub).exists()
    assert stripe.calls.count("create_refund") == 0, plainly(
        "a dry run must not call the provider", f"{stripe.calls.count('create_refund')} call(s)"
    )
    amendment.refresh_from_db()
    sub.refresh_from_db()
    assert amendment.state == AmendmentState.DRAFT
    assert sub.current_version is not None
    assert sub.current_version.number == 1
    assert sub.ship_hold_until is None


def test_every_step_is_audited_with_before_after_role_and_money(
    stripe: FakeStripeClient,
) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    apply(amendment, actor)
    drafted = AuditLog.objects.get(action="orders.amendment_drafted")
    assert (drafted.after or {})["initiator"] == "vendor_owner"
    assert (drafted.after or {})["refund"] == "36.60"
    applied = AuditLog.objects.get(
        action="orders.amendment_applied", target_model="orders.orderamendment"
    )
    assert ((applied.before or {})["state"], (applied.after or {})["state"]) == ("draft", "applied")
    assert (applied.after or {})["initiator"] == "vendor_owner"
    assert ((applied.after or {})["money_delta"], (applied.after or {})["refund"]) == (
        "-36.60",
        "36.60",
    )
    assert (applied.after or {})["refund_ref"] == str(Refund.objects.get().public_id)
    assert (applied.before or {})["to_digest"]
    assert (applied.after or {})["from_digest"]
    assert AuditLog.objects.filter(
        action="orders.amendment_applied", target_model="orders.vendororderversion"
    ).exists()
    recorded = AuditLog.objects.get(action="ledger.refund_recorded")
    assert (recorded.after or {})["amendment"] == str(amendment.public_id)
    assert (recorded.after or {})["refunded_gross"] == "36.60"


def test_a_provider_failure_keeps_the_change_and_a_pending_refund_the_sweep_submits(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    alerts: list[str] = []
    monkeypatch.setattr(refunds, "raise_alert", lambda alert, **kw: alerts.append(alert.key))
    saved = dict(stripe.intents)
    stripe.intents.clear()  # Stripe no longer knows the payment: the refund call fails
    apply(amendment, actor)
    amendment.refresh_from_db()
    refund = Refund.objects.get(vendor_order=sub)
    assert (amendment.state, refund.submission_pending) == ("applied", True), plainly(
        "a refund the provider did not take must stay recorded and pending with its version, "
        "never be lost",
        f"the amendment is {amendment.state} and the refund pending={refund.submission_pending}",
    )
    assert not LedgerEntry.objects.filter(vendor_order=sub, kind="refund").exists()
    assert alerts == [f"refund-submission:{refund.public_id}"]
    stripe.intents.update(saved)
    assert refunds.submit_pending_refunds() == 1
    refund.refresh_from_db()
    assert refund.submission_pending is False
    assert refund.provider_refund_ref
    assert refund.commission_reversal == D("3.00")
    assert_balanced(sub, "after the sweep submitted the refund")


def test_a_refund_the_provider_reports_failed_alerts_at_once(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    alerts: list[str] = []
    monkeypatch.setattr(refunds, "raise_alert", lambda alert, **kw: alerts.append(alert.key))
    stripe.refund_status = "failed"
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor)
    refund = Refund.objects.get(vendor_order=sub)
    assert alerts == [f"refund-failed:{refund.public_id}"], plainly(
        "a refund the provider reports failed must alert staff at once", f"alerts: {alerts}"
    )


# --- second review of #564 ---------------------------------------------------------------------


def test_an_address_fix_mixed_with_a_removal_keeps_the_refund_fee(
    stripe: FakeStripeClient,
) -> None:
    sub = place_seed(stripe, milan_seller())
    actor = owner_of(sub)
    amendment = draft(
        sub,
        actor,
        fix_to_milan(),
        am.RemoveLine(key_of(sub, "B")),
        customer_request=CUSTOMER_ASKED,
    )
    apply(amendment, actor)
    refund = Refund.objects.get(vendor_order=sub)
    assert (refund.fee_exclusion_reason, refund.refund_fee > 0) == ("", True), plainly(
        "an address fix the customer asked for, mixed with a line the vendor removes, must keep "
        "the refund fee",
        f"the exclusion is {refund.fee_exclusion_reason!r} and the fee {refund.refund_fee}",
    )


def test_the_commission_delta_goes_back_even_when_fees_stay_on_refunds(
    stripe: FakeStripeClient,
) -> None:
    set_operator(reverse_fees_on_vendor_refund=False)
    sub = place_seed(stripe)
    actor = owner_of(sub)
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor)
    refund = Refund.objects.get(vendor_order=sub)
    assert refund.commission_reversal == D("3.00"), plainly(
        "an amendment's commission delta is a price correction and must go back even when the "
        "operator keeps the fees on refunds",
        f"{refund.commission_reversal} went back",
    )
    assert_balanced(sub, "after the removal")


def test_a_withdrawal_registered_after_the_draft_blocks_the_apply(
    stripe: FakeStripeClient, settings: Any
) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    session = confirm(amendment, actor)
    settings.ORDER_WITHDRAWAL_HOOKS = [
        "apps.orders.tests.integration.test_amendments_apply.always_withdrawn"
    ]
    with pytest.raises(amendments.AmendmentRefused, match=re.escape(withdrawn())):
        apply_now(amendment, actor=actor, ctx=CTX, passkey_session=session)
    assert not Refund.objects.filter(vendor_order=sub).exists()


def test_a_withdrawal_blocks_cancelling_the_rest(stripe: FakeStripeClient, settings: Any) -> None:
    customer = UserFactory.create()
    sub = place_seed(stripe, customer=customer)
    actor = owner_of(sub)
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor)
    settings.ORDER_WITHDRAWAL_HOOKS = [
        "apps.orders.tests.integration.test_amendments_apply.always_withdrawn"
    ]
    with pytest.raises(amendments.AmendmentRefused, match=re.escape(withdrawn())):
        cancel_now(sub, actor=customer, ctx=CTX)
    assert Refund.objects.filter(vendor_order=sub).count() == 1


def test_the_ledger_memo_names_the_amendment(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    apply(amendment, actor)
    entry = LedgerEntry.objects.get(vendor_order=sub, kind="refund")
    assert str(amendment.public_id) in entry.memo


def test_the_grant_spend_is_audited(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    apply(amendment, actor)
    spent = AuditLog.objects.get(action="accounts.session.single_used")
    assert (spent.after or {})["action"] == "vendor_refund"
    assert (spent.after or {})["amendment"] == str(amendment.public_id)


def test_an_exclusion_with_a_fee_is_refused_by_the_database(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    with pytest.raises(IntegrityError), transaction.atomic():
        Refund.objects.create(
            vendor=sub.vendor,
            vendor_order=sub,
            channel="through_platform",
            idempotency_key=secrets.token_hex(8),
            refunded_gross=D("1.00"),
            refund_fee=D("3.00"),
            amendment=amendment,
            fee_exclusion_reason="customer_requested_amendment",
        )


# --- an open amendment and other refunds -------------------------------------------------------


def test_a_refund_supersedes_an_open_amendment(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    refunds.refund_through_platform(
        sub,
        RefundSelection("amount", amount=D("5.00")),
        request_id=secrets.token_urlsafe(12),
        actor=actor,
        ctx=CTX,
    )
    amendment.refresh_from_db()
    assert amendment.state == AmendmentState.SUPERSEDED, plainly(
        "a refund recorded while an amendment is open must supersede it",
        f"the amendment is {amendment.state}",
    )
    entry = AuditLog.objects.get(action="orders.amendment_superseded")
    assert (entry.after or {})["closed_by"] == "refund"


def test_an_amendment_cannot_refund_a_line_already_refunded(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    session = confirm(amendment, actor)
    # The line is refunded through PAY.7 while the draft waits (which supersedes it) ...
    refunds.refund_through_platform(
        sub,
        RefundSelection("line", ((sub.lines.get(title="B").pk, 1),)),
        request_id=secrets.token_urlsafe(12),
        actor=actor,
        ctx=CTX,
    )
    with pytest.raises(amendments.AmendmentRefused):
        apply_now(amendment, actor=actor, ctx=CTX, passkey_session=session)
    # ... and a new draft removing it again cannot refund it twice.
    again = draft(sub, actor, am.RemoveLine(key_of(sub, "B")))
    with pytest.raises(amendments.AmendmentRefused, match="refund the customer twice"):
        apply(again, actor)
    assert Refund.objects.filter(vendor_order=sub).count() == 1


# --- cancel the rest after a partial unavailability --------------------------------------------


def test_a_removal_holds_shipping_and_offers_to_cancel_the_rest(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    moment = timezone.now()
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor, now=moment)
    sub.refresh_from_db()
    assert sub.ship_hold_until == moment + dt.timedelta(hours=24), plainly(
        "after a partial unavailability shipping must be held for 24 hours",
        f"the hold ends at {sub.ship_hold_until}",
    )
    services.transition_vendor_order(sub, "accepted", ctx=CTX)
    with pytest.raises(services.ShipmentOnHold, match="cancel the rest"):
        services.transition_vendor_order(
            sub, "shipped", ctx=CTX, tracking_number="T1", carrier="X", now=moment
        )
    services.transition_vendor_order(
        sub,
        "shipped",
        ctx=CTX,
        tracking_number="T1",
        carrier="X",
        now=moment + dt.timedelta(hours=24, minutes=1),
    )
    sub.refresh_from_db()
    assert sub.state == "shipped"


def test_a_lower_price_makes_no_cancel_the_rest_offer(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    apply(draft(sub, actor, am.ChangePrice(key_of(sub, "A"), D("45.00"))), actor)
    sub.refresh_from_db()
    assert sub.ship_hold_until is None
    assert sub.cancel_rest_offered_at is None


def test_the_customer_cancels_the_rest_with_a_full_refund_and_the_vendors_fee(
    stripe: FakeStripeClient,
) -> None:
    customer = UserFactory.create()
    sub = place_seed(stripe, customer=customer)
    actor = owner_of(sub)
    moment = timezone.now()
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor, now=moment)
    with pytest.raises(PermissionDenied):
        cancel_now(sub, actor=UserFactory.create(), ctx=CTX)
    cancel_now(sub, actor=customer, ctx=CTX, now=moment)
    rest = Refund.objects.get(vendor_order=sub, cause="cancel_rest")
    assert rest.refunded_gross == D("134.20"), plainly(
        "cancelling the rest must refund what is left: 170.80 - 36.60 = 134.20",
        f"{rest.refunded_gross} was refunded",
    )
    assert (rest.refund_fee > 0, rest.fee_exclusion_reason) == (True, ""), plainly(
        "a cancel of the rest keeps the vendor's refund fee", f"the fee is {rest.refund_fee}"
    )
    assert rest.due_by == moment + dt.timedelta(days=14)
    sub.refresh_from_db()
    assert sub.state == "cancelled"
    assert sub.ship_hold_until is None
    assert AuditLog.objects.filter(action="orders.amendment_package_cancelled").exists()


def test_the_customer_keeps_the_rest_and_the_hold_ends(stripe: FakeStripeClient) -> None:
    customer = UserFactory.create()
    sub = place_seed(stripe, customer=customer)
    actor = owner_of(sub)
    moment = timezone.now()
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor, now=moment)
    amendments.keep_rest_of_package(sub, actor=customer, ctx=CTX)
    services.transition_vendor_order(sub, "accepted", ctx=CTX)
    services.transition_vendor_order(
        sub, "shipped", ctx=CTX, tracking_number="T1", carrier="X", now=moment
    )
    sub.refresh_from_db()
    assert sub.state == "shipped"
    with pytest.raises(amendments.AmendmentRefused):
        cancel_now(sub, actor=customer, ctx=CTX)


# --- owner decisions on #564 -------------------------------------------------------------------


def test_with_a_goods_only_rule_the_amendment_gives_back_the_recompute_delta(
    stripe: FakeStripeClient,
) -> None:
    amended, refunded = place_seed(stripe), place_seed(stripe)
    actor = owner_of(amended)
    apply(draft(amended, actor, am.RemoveLine(key_of(amended, "B"))), actor)
    by_amendment = Refund.objects.get(vendor_order=amended)
    assert by_amendment.commission_reversal == D("3.00"), plainly(
        "an amendment removing B under a 10 % goods rule must give back 13.00 - 10.00 = 3.00",
        f"it gave back {by_amendment.commission_reversal}",
    )
    refunds.refund_through_platform(
        refunded,
        RefundSelection("line", ((refunded.lines.get(title="B").pk, 1),)),
        request_id=secrets.token_urlsafe(12),
        actor=owner_of(refunded),
        ctx=CTX,
    )
    by_refund = Refund.objects.get(vendor_order=refunded)
    assert by_refund.commission_reversal == D("2.79"), plainly(
        "an ordinary PAY.7 refund of B keeps the PAY.4 pro rata, 13.00 x 36.60 / 170.80 = 2.79",
        f"it gave back {by_refund.commission_reversal}",
    )
    assert_balanced(amended, "after the removal")


def test_a_line_refund_after_a_lower_price_reads_the_amended_line(
    stripe: FakeStripeClient,
) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    apply(draft(sub, actor, am.ChangePrice(key_of(sub, "A"), D("45.00"))), actor)
    sub.refresh_from_db()
    later = refunds.refund_through_platform(
        sub,
        RefundSelection("line", ((sub.lines.get(title="A").pk, 2),)),
        request_id=secrets.token_urlsafe(12),
        actor=actor,
        ctx=CTX,
    )
    assert later.refund is not None
    assert later.refund.refunded_gross == D("109.80"), plainly(
        "after A was lowered to 45.00, a full refund of A must give back 2 x 45.00 gross = "
        "109.80, never the 122.00 of the line as placed",
        f"it gave back {later.refund.refunded_gross}",
    )
    assert_balanced(sub, "after the later refund", versions=False)


def test_a_removed_line_cannot_be_refunded_again(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor)
    sub.refresh_from_db()
    with pytest.raises(InvalidRefundRequest):
        refunds.refund_through_platform(
            sub,
            RefundSelection("line", ((sub.lines.get(title="B").pk, 1),)),
            request_id=secrets.token_urlsafe(12),
            actor=actor,
            ctx=CTX,
        )
    assert Refund.objects.filter(vendor_order=sub).count() == 1


def test_the_rest_refund_gives_back_all_the_commission_left(stripe: FakeStripeClient) -> None:
    customer = UserFactory.create()
    sub = place_seed(stripe, customer=customer)
    actor = owner_of(sub)
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor)
    cancel_now(sub, actor=customer, ctx=CTX)
    total = sum((r.commission_reversal for r in Refund.objects.filter(vendor_order=sub)), D("0"))
    assert total == D("13.00"), plainly(
        "once the whole package is refunded, all 13.00 of commission must be back",
        f"{total} came back",
    )


def stock_of(sub: VendorOrder, title: str) -> int:
    line = sub.lines.get(title=title)
    assert line.product is not None
    line.product.refresh_from_db()
    return line.product.stock_qty


def test_a_line_removed_as_unavailable_keeps_no_stock_and_offers_the_rest(
    stripe: FakeStripeClient,
) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    before = stock_of(sub, "B")
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"), unavailable=True)), actor)
    sub.refresh_from_db()
    assert stock_of(sub, "B") == before, plainly(
        "a line removed as unavailable must not come back to stock",
        f"the stock went from {before} to {stock_of(sub, 'B')}",
    )
    assert sub.cancel_rest_offered_at is not None


def test_a_line_removed_for_another_reason_restocks_and_makes_no_offer(
    stripe: FakeStripeClient,
) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    before_a, before_b = stock_of(sub, "A"), stock_of(sub, "B")
    amendment = draft(sub, actor, am.RemoveLine(key_of(sub, "B"), unavailable=False))
    apply(amendment, actor)
    sub.refresh_from_db()
    assert stock_of(sub, "B") == before_b + 1, plainly(
        "a line removed for a reason other than unavailability must restock its unit",
        f"the stock went from {before_b} to {stock_of(sub, 'B')}",
    )
    assert stock_of(sub, "A") == before_a
    assert sub.cancel_rest_offered_at is None
    assert sub.ship_hold_until is None
    restocked = AuditLog.objects.get(
        action="orders.amendment_applied", target_model="catalog.product"
    )
    assert (restocked.after or {})["restocked_from"] == str(sub.public_id)


def test_a_lower_quantity_not_unavailable_restocks_the_units(stripe: FakeStripeClient) -> None:
    sub = place_seed(stripe)
    actor = owner_of(sub)
    before = stock_of(sub, "A")
    apply(draft(sub, actor, am.ChangeQuantity(key_of(sub, "A"), 1, unavailable=False)), actor)
    assert stock_of(sub, "A") == before + 1


def test_the_unavailable_flag_survives_the_stored_draft() -> None:
    for unavailable in (True, False):
        change = am.RemoveLine("k", unavailable=unavailable)
        assert am.change_from_json(am.change_to_json(change)) == change
    assert am.change_from_json({"kind": "remove_line", "line_key": "k"}) == am.RemoveLine("k")


# --- lane-b cross-review of #564 ---------------------------------------------------------------


def pending_refund(stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch) -> Refund:
    """A seed package with B removed while Stripe does not know the payment: the refund stays
    recorded and pending. Stripe learns the payment back afterwards."""
    sub = place_seed(stripe)
    actor = owner_of(sub)
    saved = {k: v for k, v in stripe.intents.items() if k == sub.order.payment_intent_ref}
    for key in saved:
        del stripe.intents[key]
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor)
    stripe.intents.update(saved)
    return Refund.objects.get(vendor_order=sub)


def test_one_bad_pending_refund_does_not_block_the_others(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(refunds, "raise_alert", lambda alert, **kw: None)
    bad, good = pending_refund(stripe, monkeypatch), pending_refund(stripe, monkeypatch)
    real_send = refunds._send

    def send(sub: VendorOrder, refund: Refund, **kw: Any) -> Any:
        if refund.pk == bad.pk:
            raise KeyError("a broken row")
        return real_send(sub, refund, **kw)

    monkeypatch.setattr(refunds, "_send", send)
    assert refunds.submit_pending_refunds() == 1
    bad.refresh_from_db()
    good.refresh_from_db()
    assert (bad.submission_pending, good.submission_pending) == (True, False), plainly(
        "an unexpected error on one pending refund must not stop the sweep for the next one",
        f"bad pending={bad.submission_pending}, good pending={good.submission_pending}",
    )
    assert AuditLog.objects.filter(
        action="ledger.refund_submission_failed", target_key=str(bad.public_id)
    ).exists()


def test_the_sweep_reuses_the_key_and_a_second_submission_is_a_no_op(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(refunds, "raise_alert", lambda alert, **kw: None)
    refund = pending_refund(stripe, monkeypatch)
    ctx = AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM)
    assert refunds.submit_pending_refund(str(refund.public_id), ctx=ctx)
    calls = stripe.calls.count("create_refund")
    assert refunds.submit_pending_refund(str(refund.public_id), ctx=ctx)
    assert refunds.submit_pending_refunds() == 0
    assert stripe.calls.count("create_refund") == calls, plainly(
        "a refund already submitted must never reach the provider again",
        f"{stripe.calls.count('create_refund') - calls} more call(s)",
    )
    refund.refresh_from_db()
    assert f"re:{refund.idempotency_key}" in stripe._replies, plainly(
        "the provider must have seen the refund's own idempotency key", "it did not"
    )
    assert LedgerEntry.objects.filter(vendor_order=refund.vendor_order, kind="refund").count() == 1


def test_a_pending_refund_older_than_the_key_window_waits_for_staff(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    alerts: list[str] = []
    monkeypatch.setattr(refunds, "raise_alert", lambda alert, **kw: alerts.append(alert.key))
    refund = pending_refund(stripe, monkeypatch)
    calls = stripe.calls.count("create_refund")
    later = timezone.now() + dt.timedelta(hours=21)
    assert refunds.submit_pending_refunds(now=later) == 0
    assert refunds.submit_pending_refunds(now=later) == 0
    refund.refresh_from_db()
    assert (refund.submission_pending, refund.provider_status) == (True, "needs_reconciliation")
    assert stripe.calls.count("create_refund") == calls, plainly(
        "a refund older than the provider's idempotency window must not be retried blindly",
        "it was sent again",
    )
    assert alerts.count(f"refund-reconcile:{refund.public_id}") == 1


def test_a_failed_provider_refund_posts_nothing(
    stripe: FakeStripeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(refunds, "raise_alert", lambda alert, **kw: None)
    sub = place_seed(stripe)
    actor = owner_of(sub)
    stripe.refund_status = "failed"
    before = rows(sub)
    apply(draft(sub, actor, am.RemoveLine(key_of(sub, "B"))), actor)
    refund = Refund.objects.get(vendor_order=sub)
    assert (refund.provider_status, refund.submission_pending) == ("failed", False)
    assert rows(sub) == before, plainly(
        "a refund the provider reports failed must post no ledger line", f"{rows(sub)}"
    )
    assert_balanced(sub, "after a failed refund", versions=False)
    sub.refresh_from_db()
    assert sub.order.state == "paid", plainly(
        "a failed refund must leave the order states alone", f"the order is {sub.order.state}"
    )
    assert AuditLog.objects.filter(action="ledger.refund_failed_at_provider").exists()


def test_staff_apply_their_refund_with_the_order_amend_cancel_grant(
    stripe: FakeStripeClient,
) -> None:
    from django.contrib.auth.models import Permission

    sub = place_seed(stripe)
    economy = ShippingMethodFactory.create(
        vendor=sub.vendor,
        zone=ShippingMethod.objects.get(vendor=sub.vendor).zone,
        key="economy",
        min_delivery_days=1,
        max_delivery_days=5,
    )
    ShippingMethodTranslationFactory.create(method=economy, name="Economy", status="published")
    WeightBandFactory.create(method=economy, from_kg=D("0"), to_kg=D("30"), cost_net=D("8.00"))
    staff = UserFactory.create(is_staff=True)
    staff.user_permissions.add(
        *Permission.objects.filter(codename__in=["view_all_vendors", "platform_support"])
    )
    amendment = draft(
        sub,
        staff,
        am.ChangeCarrier(am.ShippingOffer("economy", "", D("0"))),
        staff_note="customer called",
    )
    with pytest.raises(amendments.AmendmentRefused, match=re.escape(staff_draft())):
        apply(amendment, owner_of(sub))
    apply(amendment, staff)
    refund = Refund.objects.get(vendor_order=sub)
    assert refund.refunded_gross == D("2.44"), plainly(
        "a cheaper carrier chosen by staff must refund 2.00 + 0.44", f"{refund.refunded_gross}"
    )
    spent = AuditLog.objects.get(action="accounts.session.single_used")
    assert (spent.after or {})["action"] == "order_amend_cancel"


def test_a_vendor_refund_grant_cannot_apply_a_staff_address_draft(
    stripe: FakeStripeClient,
) -> None:
    from django.contrib.auth.models import Permission

    sub = place_seed(stripe, milan_seller())
    staff = UserFactory.create(is_staff=True)
    staff.user_permissions.add(
        *Permission.objects.filter(codename__in=["view_all_vendors", "platform_support"])
    )
    amendment = draft(
        sub, staff, fix_to_milan(), customer_request=CUSTOMER_ASKED, staff_note="customer called"
    )
    vendor = owner_of(sub)
    ask = amendments.amendment_passkey(amendment)
    assert ask is not None
    session = secrets.token_hex(16)
    levels.create_grant(session, vendor, "vendor_refund", ask.digest, ttl=120)
    with pytest.raises(amendments.AmendmentRefused, match=re.escape(staff_draft())):
        apply_now(amendment, actor=vendor, ctx=CTX, passkey_session=session)
    with pytest.raises(amendments.PasskeyRequired):
        apply_now(amendment, actor=staff, ctx=CTX, passkey_session=session)
    assert not Refund.objects.filter(vendor_order=sub).exists()
