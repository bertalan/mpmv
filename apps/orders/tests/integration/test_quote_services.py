"""SHP.9 slice 2: `submit_vendor_quote` and `send_quote`.

Done-when (slice): two vendors quote, partial then full; the request is `quote_ready` only when
both have; a vendor quotes only its own package and only as a member with ORDERS; a wrong state
is refused; `dry_run` writes nothing; every step writes AuditLog rows; amounts round half up;
`send_quote` issues one link for the current revision, stores only its HMAC, and a revision
revokes the older link. Needs human review: orders, shipping prices.
"""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.apps import apps
from django.core.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.core.tests.factories import utc
from apps.orders import quotes
from apps.orders.models import (
    Order,
    OrderState,
    QuoteLink,
    QuoteRequest,
    ShippingQuote,
    VendorOrder,
)
from apps.orders.tests.factories import (
    OrderFactory,
    OrderLineFactory,
    QuoteRequestFactory,
    VendorOrderFactory,
    unchecked,
)
from apps.shipping.engine import QuoteState, link_is_valid
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="user:test", source=AuditLog.Source.SYSTEM)
NOW = utc(2027, 3, 1, 10)
COMMISSION = {
    "rule_id": "default",
    "version": 1,
    "percent": "10.00",
    "base": "net_goods",
    "fee_percent": "1.40",
    "fee_fixed": "0.25",
    "fee_base": "gross_paid",
}


def account_model() -> type[Any]:
    """Looked up by name: orders never imports payments, tests included."""
    return apps.get_model("payments", "ConnectedAccount")


class Case:
    def __init__(self) -> None:
        with unchecked():
            self._build()

    def _build(self) -> None:
        self.order: Order = OrderFactory.create(
            state=OrderState.QUOTE_FLOW,
            goods_net=Decimal("200.00"),
            tax_total=Decimal("44.00"),
            grand_total=Decimal("244.00"),
        )
        self.request: QuoteRequest = QuoteRequestFactory.create(
            order=self.order, expires_at=NOW + dt.timedelta(hours=168)
        )
        self.vendors: list[Vendor] = []
        self.users: list[User] = []
        self.packages: list[VendorOrder] = []
        for _ in range(2):
            package = VendorOrderFactory.create(
                order=self.order,
                goods_net=Decimal("100.00"),
                tax_total=Decimal("22.00"),
                gross_total=Decimal("122.00"),
                commission_snapshot=dict(COMMISSION),
            )
            OrderLineFactory.create(
                vendor_order=package,
                unit_price_net=Decimal("100.00"),
                net_total=Decimal("100.00"),
                tax_amount=Decimal("22.00"),
            )
            account_model().objects.create(
                vendor=package.vendor,
                provider="stripe",
                account_ref=f"acct_test_{package.pk}",
                status="active",
            )
            self.packages.append(package)
            self.vendors.append(package.vendor)
            member = VendorMemberFactory.create(vendor=package.vendor)
            self.users.append(member.user)
        self.staff = UserFactory.create(platform_role="support")

    def quote(
        self, i: int, shipping: str = "9.90", discount: str = "0", **kw: object
    ) -> quotes.QuoteResult:
        return quotes.submit_vendor_quote(
            self.order,
            self.vendors[i],
            Decimal(shipping),
            Decimal(discount),
            "",
            self.users[i],
            ctx=CTX,
            now=NOW,
            **kw,  # type: ignore[arg-type]
        )

    def state(self) -> str:
        self.request.refresh_from_db()
        return self.request.state


def test_one_vendor_quote_leaves_the_request_partial() -> None:
    case = Case()
    result = case.quote(0)
    assert result.state is QuoteState.PARTIAL
    assert case.state() == "quote_partial"
    assert ShippingQuote.objects.count() == 1


def test_both_vendors_make_it_ready_and_it_is_then_sent() -> None:
    case = Case()
    case.quote(0)
    assert case.quote(1, "4.00", "5.00").state is QuoteState.READY
    assert case.state() == "quote_ready"
    result = quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)
    assert result.link is not None
    assert result.link.revision == 1
    assert result.link.expires_at == NOW + dt.timedelta(hours=168)
    assert case.state() == "quote_ready"


def test_send_is_refused_until_every_vendor_has_quoted() -> None:
    case = Case()
    case.quote(0)
    with pytest.raises(quotes.QuoteRefused):
        quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)
    assert QuoteLink.objects.count() == 0


def test_a_vendor_cannot_quote_for_another_vendor() -> None:
    case = Case()
    with pytest.raises(PermissionDenied):
        quotes.submit_vendor_quote(
            case.order, case.vendors[1], Decimal("5"), Decimal("0"), "", case.users[0], ctx=CTX
        )
    assert ShippingQuote.objects.count() == 0


def test_a_vendor_with_no_package_in_the_order_is_refused() -> None:
    case = Case()
    other = VendorFactory.create()
    member = VendorMemberFactory.create(vendor=other)
    with pytest.raises(quotes.QuoteRefused):
        quotes.submit_vendor_quote(
            case.order, other, Decimal("5"), Decimal("0"), "", member.user, ctx=CTX, now=NOW
        )


@pytest.mark.parametrize("state", ["awaiting_payment", "paid", "expired"])
def test_a_wrong_state_is_refused(state: str) -> None:
    case = Case()
    QuoteRequest.objects.filter(pk=case.request.pk).update(state=state)
    with pytest.raises(quotes.QuoteRefused):
        case.quote(0)
    assert ShippingQuote.objects.count() == 0


def test_an_order_not_in_quote_flow_is_refused() -> None:
    case = Case()
    with unchecked():
        Order.objects.filter(pk=case.order.pk).update(state="awaiting_payment")
    with pytest.raises(quotes.QuoteRefused):
        case.quote(0)


def test_an_expired_request_is_refused() -> None:
    case = Case()
    QuoteRequest.objects.filter(pk=case.request.pk).update(expires_at=NOW)
    with pytest.raises(quotes.QuoteRefused):
        case.quote(0)


def test_send_is_refused_in_a_state_that_is_not_ready() -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    QuoteRequest.objects.filter(pk=case.request.pk).update(state="paid")
    with pytest.raises(quotes.QuoteRefused):
        quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)


def test_a_discount_above_the_goods_total_is_refused() -> None:
    case = Case()
    with pytest.raises(quotes.QuoteRefused):
        case.quote(0, "5", "100.01")


def test_amounts_round_half_up() -> None:
    case = Case()
    case.quote(0, "9.995", "0.005")
    row = ShippingQuote.objects.get()
    assert (row.shipping_net, row.discount_net) == (Decimal("10.00"), Decimal("0.01"))


def test_dry_run_writes_nothing_and_returns_the_changes() -> None:
    case = Case()
    result = case.quote(0, dry_run=True)
    assert result.state is QuoteState.PARTIAL
    assert {c.model for c in result.changeset.changes} == {
        "orders.shippingquote",
        "orders.quoterequest",
    }
    assert ShippingQuote.objects.count() == 0
    assert AuditLog.objects.count() == 0
    assert case.state() == "quote_requested"


def test_send_dry_run_writes_nothing() -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    audits = AuditLog.objects.count()
    result = quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW, dry_run=True)
    assert result.link is not None
    assert QuoteLink.objects.count() == 0
    assert AuditLog.objects.count() == audits


def test_every_step_is_audited() -> None:
    case = Case()
    case.quote(0)
    case.quote(1)
    assert AuditLog.objects.filter(action=quotes.ACTION_QUOTED).count() == 4
    quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)
    sent = AuditLog.objects.filter(action=quotes.ACTION_SENT)
    assert {a.target_model for a in sent} == {"orders.quotelink"}


def test_only_the_hash_of_the_token_is_stored() -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    result = quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)
    link = QuoteLink.objects.get()
    assert result.token
    assert result.token != link.token_hash
    assert link.token_hash == quotes.token_digest(result.token)
    blob = " ".join(str(a.after) for a in AuditLog.objects.all())
    assert result.token not in blob


def test_an_edit_after_sending_is_a_revision_and_a_new_send_revokes_the_old_link() -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    first = quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)
    assert case.quote(0, "12.00").state is QuoteState.REVISION
    assert ShippingQuote.objects.filter(vendor_order__vendor=case.vendors[0]).count() == 2
    assert case.state() == "quote_revision"
    second = quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)
    assert second.link is not None
    assert second.link.revision == 2
    assert case.state() == "quote_ready"
    case.request.refresh_from_db()
    assert case.request.revision == 2
    assert AuditLog.objects.filter(
        action=quotes.ACTION_SENT, target_model="orders.quoterequest"
    ).exists()
    old = QuoteLink.objects.get(pk=first.link.pk)  # type: ignore[union-attr]
    assert old.revoked_at is not None
    assert QuoteLink.objects.get(pk=second.link.pk).revoked_at is None


def test_a_stranger_cannot_send() -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    with pytest.raises(PermissionDenied):
        quotes.send_quote(case.order, UserFactory.create(), ctx=CTX, now=NOW)
    with pytest.raises(PermissionDenied):
        quotes.send_quote(case.order, VendorMemberFactory.create().user, ctx=CTX, now=NOW)


def test_a_zero_expiry_is_refused() -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    with pytest.raises(quotes.QuoteRefused):
        quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW, expires_in_h=0)


def test_a_second_edit_stays_in_revision_and_the_old_link_stays_dead() -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    first = quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)
    assert first.link is not None
    case.quote(0, "12.00")
    case.quote(1, "6.00")
    assert case.state() == "quote_revision"
    old = QuoteLink.objects.get(pk=first.link.pk)
    assert old.revoked_at is not None
    assert old.used_at is None
    case.request.refresh_from_db()
    assert not link_is_valid(
        QuoteState(case.request.state),
        link_revision=old.revision,
        current_revision=case.request.revision,
        expires_at=old.expires_at,
        used=old.used_at is not None or old.revoked_at is not None,
        now=NOW,
    )
    second = quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)
    assert second.link is not None
    assert second.link.revision == 2


def test_the_first_edit_after_sending_revokes_the_link_at_once_and_audits_it() -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)
    dry = case.quote(0, "12.00", dry_run=True)
    assert "orders.quotelink" in {c.model for c in dry.changeset.changes}
    assert QuoteLink.objects.get().revoked_at is None
    case.quote(0, "12.00")
    assert QuoteLink.objects.get().revoked_at is not None
    assert AuditLog.objects.filter(
        action=quotes.ACTION_QUOTED, target_model="orders.quotelink"
    ).exists()


def test_a_resend_revokes_the_old_link_in_the_changeset() -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW)
    dry = quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW, dry_run=True)
    assert [c.op for c in dry.changeset.changes if c.model == "orders.quotelink"] == [
        "update",
        "create",
    ]


def test_a_vendor_cannot_send_and_gets_no_token() -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    with pytest.raises(PermissionDenied):
        quotes.send_quote(case.order, case.users[0], ctx=CTX, now=NOW)
    assert QuoteLink.objects.count() == 0


def test_a_stranger_learns_nothing_from_the_refusal() -> None:
    case = Case()  # still requested: a staff send would be refused as not ready
    with pytest.raises(PermissionDenied):
        quotes.send_quote(case.order, UserFactory.create(), ctx=CTX, now=NOW)


@pytest.mark.parametrize("amount", ["10000000000", "1e11", "1e30", "NaN", "Infinity"])
def test_out_of_range_amounts_are_refused(amount: str) -> None:
    case = Case()
    with pytest.raises(quotes.QuoteRefused):
        case.quote(0, amount)
    with pytest.raises(quotes.QuoteRefused):
        case.quote(0, "5", amount)
    assert ShippingQuote.objects.count() == 0


@pytest.mark.parametrize("hours", [0, -1, quotes.QUOTE_MAX_EXPIRY_HOURS + 1, 10**8])
def test_an_out_of_range_expiry_is_refused(hours: int) -> None:
    case = Case()
    for i in (0, 1):
        case.quote(i)
    with pytest.raises(quotes.QuoteRefused):
        quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW, expires_in_h=hours)


def test_the_request_is_audited_under_its_own_key() -> None:
    case = Case()
    case.quote(0)
    row = AuditLog.objects.get(action=quotes.ACTION_QUOTED, target_model="orders.quoterequest")
    assert row.target_key == str(case.request.public_id)
