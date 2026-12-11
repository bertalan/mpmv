"""PRM.11: the rules of the payment-incomplete service message (no database)."""

import datetime as dt

import pytest

from apps.orders import payment_reminder_engine as engine
from apps.orders.payment_reminder_engine import Candidate, Verdict

NOW = dt.datetime(2027, 3, 1, 10, 0, tzinfo=dt.UTC)


def minutes(count: int) -> dt.timedelta:
    return dt.timedelta(minutes=count)


def candidate(**overrides: object) -> Candidate:
    values: dict[str, object] = {
        "state": "awaiting_payment",
        "paid_at": None,
        "privacy_status": "active",
        "email": "buyer@example.com",
        "created_at": NOW - minutes(30),
        "failed_at": None,
        "deadline": NOW + minutes(30),
        "already_sent": False,
    }
    values.update(overrides)
    return Candidate(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("overrides", "verdict"),
    [
        ({}, Verdict.SEND),
        ({"created_at": NOW - minutes(15)}, Verdict.SEND),  # the window opens at 15 minutes
        ({"created_at": NOW - minutes(14)}, Verdict.TOO_EARLY),
        ({"created_at": NOW - minutes(60), "deadline": NOW + minutes(1)}, Verdict.SEND),
        ({"created_at": NOW - minutes(61)}, Verdict.TOO_LATE),
        # the failed attempt, not the checkout, starts the clock when it came later
        ({"created_at": NOW - minutes(90), "failed_at": NOW - minutes(20)}, Verdict.SEND),
        ({"created_at": NOW - minutes(90), "failed_at": NOW - minutes(5)}, Verdict.TOO_EARLY),
        ({"paid_at": NOW - minutes(1)}, Verdict.ALREADY_PAID),
        ({"state": "paid", "paid_at": NOW - minutes(1)}, Verdict.ALREADY_PAID),
        ({"state": "cancelled"}, Verdict.NOT_AWAITING_PAYMENT),
        ({"state": "checkout"}, Verdict.NOT_AWAITING_PAYMENT),
        ({"state": "quote_flow"}, Verdict.NOT_AWAITING_PAYMENT),
        ({"privacy_status": "restricted_tax_only"}, Verdict.NOT_ACTIVE),
        ({"privacy_status": "anonymized"}, Verdict.NOT_ACTIVE),
        ({"email": ""}, Verdict.NO_ADDRESS),
        ({"already_sent": True}, Verdict.ALREADY_SENT),
        ({"deadline": None}, Verdict.NO_DEADLINE),
        ({"deadline": NOW}, Verdict.DEADLINE_PASSED),
        ({"deadline": NOW - minutes(1)}, Verdict.DEADLINE_PASSED),
    ],
)
def test_decide(overrides: dict[str, object], verdict: Verdict) -> None:
    assert engine.decide(candidate(**overrides), NOW) is verdict


def test_an_earlier_failure_never_moves_the_clock_before_the_checkout() -> None:
    odd = candidate(created_at=NOW - minutes(20), failed_at=NOW - minutes(50))
    assert engine.failure_time(odd) == NOW - minutes(20)
