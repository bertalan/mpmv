"""CMS.6: `may_review`, the pure verified-purchase rule (spec 16 §16.3, §16.11 case 1)."""

import datetime as dt

import pytest

from apps.trust import engine
from apps.trust.engine import may_review

DELIVERED = dt.datetime(2027, 3, 2, 12, 0, tzinfo=dt.UTC)
NOW = DELIVERED + dt.timedelta(days=10)


def ask(**changes: object) -> engine.ReviewEligibility:
    args: dict[str, object] = {
        "vendor_order_state": "delivered",
        "delivered_at": DELIVERED,
        "now": NOW,
        "buyer_is_author": True,
        "already_reviewed": False,
    }
    return may_review(**{**args, **changes})  # type: ignore[arg-type]


def test_a_delivered_line_of_the_buyer_may_be_reviewed() -> None:
    assert ask() == engine.ReviewEligibility(True, "")


def test_completed_counts_as_delivered() -> None:
    assert ask(vendor_order_state="completed").allowed


@pytest.mark.parametrize(
    "state", ["pending", "accepted", "shipped", "cancelled", "refunded", "unknown"]
)
def test_an_undelivered_cancelled_or_refunded_order_cannot_be_reviewed(state: str) -> None:
    assert ask(vendor_order_state=state) == engine.ReviewEligibility(False, "not_delivered")


def test_a_missing_delivery_date_is_not_delivered() -> None:
    assert ask(delivered_at=None).reason == "not_delivered"


def test_only_the_buyer_may_review_and_that_is_checked_first() -> None:
    result = ask(buyer_is_author=False, vendor_order_state="pending", already_reviewed=True)
    assert result == engine.ReviewEligibility(False, "not_the_buyer")


def test_one_review_per_line() -> None:
    assert ask(already_reviewed=True).reason == "already_reviewed"


def test_the_window_closes_90_days_after_delivery() -> None:
    last = DELIVERED + dt.timedelta(days=90)
    assert ask(now=last).allowed
    assert ask(now=last + dt.timedelta(seconds=1)).reason == "window_closed"


def test_the_window_is_a_parameter() -> None:
    assert ask(now=NOW, window_days=5).reason == "window_closed"
