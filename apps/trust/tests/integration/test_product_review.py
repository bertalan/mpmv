"""CMS.6: ProductReview constraints and `submit_review` (spec 16 §16.3, §16.11 case 1)."""

import datetime as dt

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.i18n import primary_language
from apps.core.models import AuditLog
from apps.orders.models import CustomerTaxStatus, Order, OrderLine, VendorOrder
from apps.orders.tests.factories import OrderLineFactory
from apps.trust import services
from apps.trust.models import ProductReview, ReviewOrigin, ReviewState
from apps.trust.tests.factories import ProductReviewFactory
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_id=1, actor_label="user:x", source="web", ip="127.0.0.1")
TEXT = "Arrived well packed and fits as described."


def delivered_line(
    *,
    customer: object = None,
    days_ago: int = 3,
    state: str = "delivered",
    tax_status: str = CustomerTaxStatus.B2C,
) -> OrderLine:
    """A line whose vendor order is `state`; the state guard is bypassed with a queryset update."""
    line = OrderLineFactory.create(vendor_order__order__customer_tax_status=tax_status)
    vendor_order = line.vendor_order
    path = ["pending", "accepted", "shipped", "delivered", "refunded"]
    if state == "completed":
        path = ["pending", "accepted", "shipped", "delivered", "completed"]
    if state == "cancelled":
        path = ["pending", "cancelled"]
    for step in path[: path.index(state) + 1]:
        VendorOrder.objects.filter(pk=vendor_order.pk).update(state=step)
    VendorOrder.objects.filter(pk=vendor_order.pk, state__in=path[3:]).update(
        delivered_at=timezone.now() - dt.timedelta(days=days_ago)
    )
    Order.objects.filter(pk=vendor_order.order_id).update(customer=customer)
    return OrderLine.objects.get(pk=line.pk)


def submit(line: OrderLine, user: object = None, **kw: object) -> ChangeSet:
    args: dict[str, object] = {
        "reviewer": user,
        "rating": 5,
        "body": TEXT,
        "language": primary_language(),
        "ctx": CTX,
        "guest_link_verified": user is None,
    }
    return services.submit_review(line, **{**args, **kw})  # type: ignore[arg-type]


def test_a_buyer_reviews_a_delivered_line() -> None:
    user = UserFactory.create()
    line = delivered_line(customer=user)
    changes = submit(line, user)
    review = ProductReview.objects.get()
    assert (review.order_line, review.reviewer, review.vendor) == (
        line,
        user,
        line.vendor_order.vendor,
    )
    assert review.state == ReviewState.PENDING_CHECK
    assert review.origin == ReviewOrigin.MPMV_VERIFIED
    assert review.published_at is None
    assert not review.business_purchase
    assert [c.op for c in changes.changes] == ["create"]


def test_the_audit_entry_has_no_text_and_no_account() -> None:
    user = UserFactory.create()
    submit(delivered_line(customer=user), user)
    entry = AuditLog.objects.get(action=services.REVIEW_SUBMITTED)
    assert entry.target_model == "trust.productreview"
    assert entry.after is not None
    assert entry.after["body_length"] == len(TEXT)
    assert TEXT not in str(entry.after)
    assert "reviewer" not in entry.after


def test_dry_run_returns_the_change_set_and_writes_nothing() -> None:
    user = UserFactory.create()
    changes = submit(delivered_line(customer=user), user, dry_run=True)
    assert len(changes.changes) == 1
    assert not ProductReview.objects.exists()
    assert not AuditLog.objects.filter(action=services.REVIEW_SUBMITTED).exists()


@pytest.mark.parametrize("state", ["pending", "accepted", "shipped", "cancelled", "refunded"])
def test_an_undelivered_cancelled_or_refunded_line_cannot_be_reviewed(state: str) -> None:
    user = UserFactory.create()
    line = delivered_line(customer=user, state=state)
    with pytest.raises(services.ReviewNotAllowed) as caught:
        submit(line, user)
    assert caught.value.reason == "not_delivered"
    assert not ProductReview.objects.exists()


def test_another_account_cannot_review_the_line() -> None:
    line = delivered_line(customer=UserFactory.create())
    with pytest.raises(services.ReviewNotAllowed) as caught:
        submit(line, UserFactory.create())
    assert caught.value.reason == "not_the_buyer"


def test_a_guest_order_needs_the_verified_link() -> None:
    line = delivered_line(customer=None)
    with pytest.raises(services.ReviewNotAllowed):
        submit(line, None, guest_link_verified=False)
    submit(line, None)
    assert ProductReview.objects.get().reviewer is None


def test_a_registered_order_cannot_be_reviewed_as_a_guest() -> None:
    line = delivered_line(customer=UserFactory.create())
    with pytest.raises(services.ReviewNotAllowed):
        submit(line, None)


def test_one_review_per_line() -> None:
    user = UserFactory.create()
    line = delivered_line(customer=user)
    submit(line, user)
    with pytest.raises(services.ReviewNotAllowed) as caught:
        submit(line, user)
    assert caught.value.reason == "already_reviewed"
    assert ProductReview.objects.count() == 1


def test_the_window_closes_after_90_days() -> None:
    user = UserFactory.create()
    line = delivered_line(customer=user, days_ago=91)
    with pytest.raises(services.ReviewNotAllowed) as caught:
        submit(line, user)
    assert caught.value.reason == "window_closed"


def test_a_business_buyer_is_flagged() -> None:
    user = UserFactory.create()
    line = delivered_line(customer=user, tax_status=CustomerTaxStatus.B2B)
    submit(line, user)
    assert ProductReview.objects.get().business_purchase


@pytest.mark.parametrize(
    ("rating", "body"),
    [(0, TEXT), (6, TEXT), (5, "too short"), (5, "x" * 2001)],
)
def test_a_bad_rating_or_text_is_refused(rating: int, body: str) -> None:
    user = UserFactory.create()
    with pytest.raises(ValidationError):
        submit(delivered_line(customer=user), user, rating=rating, body=body)
    assert not ProductReview.objects.exists()


def test_the_text_is_optional() -> None:
    user = UserFactory.create()
    submit(delivered_line(customer=user), user, body="")
    assert ProductReview.objects.get().body == ""


def test_the_database_refuses_a_rating_out_of_range() -> None:
    for rating in (0, 6):
        with pytest.raises(IntegrityError), transaction.atomic():
            ProductReviewFactory.create(rating=rating)


def test_the_database_refuses_a_second_review_of_a_line() -> None:
    first = ProductReviewFactory.create()
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductReviewFactory.create(order_line=first.order_line)


def test_the_database_refuses_a_verified_review_without_a_line() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductReviewFactory.create(order_line=None, vendor=VendorFactory.create())
    # an imported row (a later slice) is the only one allowed without a line
    ProductReviewFactory.create(
        order_line=None, vendor=VendorFactory.create(), origin=ReviewOrigin.SUPPLIER_IMPORT
    )


def test_the_database_refuses_a_published_review_without_a_date_and_bad_text() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductReviewFactory.create(state=ReviewState.PUBLISHED)
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductReviewFactory.create(body="short")
