"""SHP.9 slice 3b: `open_quote_link` and `expire_quotes`.

Done-when (slice): a link opens its two-vendor order only while it is neither used nor revoked,
at the current revision, before it expires, with the same address and lines, and while every
vendor can be paid; opening changes nothing; the hourly job expires the requests that ran out,
once, with audit rows, and `dry_run` writes nothing. Needs human review: orders, payments.
"""

import datetime as dt
import secrets
from typing import Any

import pytest
from django.apps import apps

from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.orders import quotes, tasks
from apps.orders.models import Order, OrderState, PrivacyStatus, QuoteLink, QuoteRequest
from apps.orders.tests.factories import (
    OrderFactory,
    OrderLineFactory,
    QuoteLinkFactory,
    QuoteRequestFactory,
    VendorOrderFactory,
    unchecked,
)

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM)
LATER = dt.timedelta(hours=200)


def account_model() -> type[Any]:
    """Looked up by name: orders never imports payments, tests included."""
    return apps.get_model("payments", "ConnectedAccount")


class Case:
    def __init__(self, state: str = "quote_ready") -> None:
        self.now = dt.datetime.now(dt.UTC)
        self.token = secrets.token_urlsafe(32)
        with unchecked():
            self.order: Order = OrderFactory.create(state=OrderState.QUOTE_FLOW)
            self.vendors = []
            for _ in range(2):
                package = VendorOrderFactory.create(order=self.order)
                OrderLineFactory.create(vendor_order=package)
                account_model().objects.create(
                    vendor=package.vendor,
                    provider="stripe",
                    account_ref=f"acct_test_{package.pk}",
                    status="active",
                )
                self.vendors.append(package.vendor)
            self.request: QuoteRequest = QuoteRequestFactory.create(
                order=self.order,
                state=state,
                fingerprint=quotes.order_fingerprint(self.order),
            )
            self.link: QuoteLink = QuoteLinkFactory.create(
                order=self.order,
                token_hash=quotes.token_digest(self.token),
                expires_at=self.request.expires_at,
            )

    def open(self, **kw: Any) -> Order:
        return quotes.open_quote_link(self.token, **kw)

    def refused(self, **kw: Any) -> str:
        with pytest.raises(quotes.QuoteRefused) as error:
            self.open(**kw)
        return str(error.value)

    def change(self, model: Any, **fields: Any) -> None:
        with unchecked():
            model._base_manager.filter(
                pk__in=[self.request.pk if model is QuoteRequest else self.link.pk]
            ).update(**fields)


def test_a_valid_link_opens_the_order_and_is_not_used_up() -> None:
    case = Case()
    assert case.open().pk == case.order.pk
    assert case.open().pk == case.order.pk
    case.link.refresh_from_db()
    assert case.link.used_at is None
    assert Order.objects.get(pk=case.order.pk).state == OrderState.QUOTE_FLOW
    assert not AuditLog.objects.exists()


def test_an_unknown_token_is_refused_with_the_same_message() -> None:
    case = Case()
    message = case.refused(now=case.now + LATER)
    case.token = secrets.token_urlsafe(32)
    assert case.refused() == message


@pytest.mark.parametrize("field", ["used_at", "revoked_at"])
def test_a_used_or_revoked_link_is_refused(field: str) -> None:
    case = Case()
    case.change(QuoteLink, **{field: case.now})
    case.refused()


@pytest.mark.parametrize("state", ["quote_revision", "expired", "quote_partial"])
def test_only_a_ready_request_opens(state: str) -> None:
    case = Case()
    case.change(QuoteRequest, state=state)
    case.refused()


def test_an_old_revision_is_refused() -> None:
    case = Case()
    case.change(QuoteRequest, revision=2)
    case.refused()


def test_an_expired_link_is_refused() -> None:
    case = Case()
    case.refused(now=case.link.expires_at)


def test_a_changed_address_or_line_makes_the_quote_unpayable() -> None:
    case = Case()
    with unchecked():
        Order.objects.filter(pk=case.order.pk).update(shipping_address={"city": "Elsewhere"})
    case.refused()
    other = Case()
    with unchecked():
        package = other.order.vendor_orders.first()
        assert package is not None
        package.lines.update(sku="SKU-OTHER")
    other.refused()


def test_a_vendor_that_can_no_longer_be_paid_blocks_the_link() -> None:
    case = Case()
    account_model().objects.filter(vendor=case.vendors[0]).update(status="restricted")
    case.refused()


def test_an_anonymised_order_is_refused() -> None:
    case = Case()
    with unchecked():
        Order.objects.filter(pk=case.order.pk).update(privacy_status=PrivacyStatus.ANONYMIZED)
    case.refused()


@pytest.mark.parametrize(
    "state", ["quote_requested", "quote_partial", "quote_ready", "quote_revision"]
)
def test_every_open_request_expires_once_and_its_link_is_revoked(state: str) -> None:
    case = Case(state)
    changes = quotes.expire_quotes(case.now + LATER, ctx=CTX)
    assert len(changes.changes) == 2
    case.request.refresh_from_db()
    case.link.refresh_from_db()
    assert case.request.state == "expired"
    assert case.link.revoked_at == case.now + LATER
    assert Order.objects.get(pk=case.order.pk).state == OrderState.QUOTE_FLOW
    assert AuditLog.objects.filter(action="orders.quote.expired").count() == 2
    assert not quotes.expire_quotes(case.now + LATER, ctx=CTX).changes


def test_a_request_still_in_time_or_paid_is_left_alone() -> None:
    case = Case()
    paid = Case("paid")
    assert not quotes.expire_quotes(case.now, ctx=CTX).changes
    quotes.expire_quotes(case.now + LATER, ctx=CTX)
    paid.request.refresh_from_db()
    assert paid.request.state == "paid"


def test_expiry_dry_run_writes_nothing() -> None:
    case = Case()
    changes = quotes.expire_quotes(case.now + LATER, ctx=CTX, dry_run=True)
    assert len(changes.changes) == 2
    case.request.refresh_from_db()
    case.link.refresh_from_db()
    assert case.request.state == "quote_ready"
    assert case.link.revoked_at is None
    assert not AuditLog.objects.exists()


def test_the_hourly_job_expires_the_due_requests() -> None:
    case = Case()
    case.change(QuoteRequest, expires_at=case.now - dt.timedelta(minutes=1))
    tasks.expire_quotes(0)
    case.request.refresh_from_db()
    assert case.request.state == "expired"


def test_an_account_of_another_provider_blocks_the_link() -> None:
    case = Case()
    account_model().objects.filter(vendor=case.vendors[0]).update(provider="other")
    case.refused()
