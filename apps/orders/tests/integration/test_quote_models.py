"""SHP.9 slice 1: the database rules of quote requests, vendor quotes and quote links."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.orders.models import Order, QuoteLink, QuoteRequest
from apps.orders.tests.factories import (
    OrderFactory,
    QuoteLinkFactory,
    QuoteRequestFactory,
    ShippingQuoteFactory,
    VendorOrderFactory,
)
from apps.shipping.engine import IllegalQuoteTransition, QuoteState

pytestmark = pytest.mark.django_db

LATER = datetime(2027, 3, 8, 12, 0, tzinfo=UTC)


def request_for(order: Order) -> QuoteRequest:
    return QuoteRequest.objects.create(order=order, expires_at=LATER, fingerprint="0" * 64)


def test_a_request_starts_as_requested_at_revision_one() -> None:
    quote_request = request_for(OrderFactory.create())
    assert quote_request.state == QuoteState.REQUESTED
    assert quote_request.revision == 1


def test_the_factories_build_a_valid_request_and_link() -> None:
    assert QuoteRequestFactory.create().state == QuoteState.REQUESTED
    assert QuoteLinkFactory.create().used_at is None


def test_an_order_has_one_request() -> None:
    order = OrderFactory.create()
    request_for(order)
    with transaction.atomic(), pytest.raises(IntegrityError):
        request_for(order)


def test_set_state_follows_the_diagram() -> None:
    quote_request = request_for(OrderFactory.create())
    quote_request.set_state(QuoteState.PARTIAL)
    with pytest.raises(IllegalQuoteTransition):
        quote_request.set_state(QuoteState.AWAITING_PAYMENT)
    assert quote_request.state == QuoteState.PARTIAL


def test_a_state_outside_the_machine_is_refused_by_the_model() -> None:
    quote_request = request_for(OrderFactory.create())
    with pytest.raises(ValueError, match="shipped"):
        quote_request.set_state("shipped")


def test_one_quote_per_revision_and_vendor_order() -> None:
    sub = VendorOrderFactory.create()
    ShippingQuoteFactory.create(vendor_order=sub, revision=1)
    ShippingQuoteFactory.create(vendor_order=sub, revision=2)
    with transaction.atomic(), pytest.raises(IntegrityError):
        ShippingQuoteFactory.create(vendor_order=sub, revision=2)


@pytest.mark.parametrize("field", ["shipping_net", "discount_net"])
def test_a_quote_cannot_be_negative(field: str) -> None:
    with transaction.atomic(), pytest.raises(IntegrityError):
        ShippingQuoteFactory.create(**{field: Decimal("-0.01")})


def test_the_link_stores_a_hash_only_and_it_is_unique() -> None:
    order = OrderFactory.create()
    QuoteLink.objects.create(order=order, token_hash="a" * 64, revision=1, expires_at=LATER)
    assert not hasattr(QuoteLink, "token")
    with transaction.atomic(), pytest.raises(IntegrityError):
        QuoteLink.objects.create(order=order, token_hash="a" * 64, revision=2, expires_at=LATER)


def test_a_link_revision_must_be_positive() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        QuoteLinkFactory.create(revision=0)


def test_deleting_the_quoting_user_keeps_the_quote() -> None:
    from apps.accounts.tests.factories import UserFactory

    user = UserFactory.create()
    quote = ShippingQuoteFactory.create(quoted_by=user)
    user.delete()
    quote.refresh_from_db()
    assert quote.quoted_by is None
