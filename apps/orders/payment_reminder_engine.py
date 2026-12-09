"""When the payment-incomplete service message may go (PRM.11): pure rules, no ORM.

The notice is a service message about an order the customer submitted, not marketing, so it needs
no consent (spec 18, 18.5). Decision L-1 (spec 92) makes it a service message only while all of
these hold, and it wins over the "within 24 hours" of the task row:

- an order was actually submitted and is still `awaiting_payment`, never paid;
- one single send, 15 to 60 minutes after the failure (the failed attempt, else the checkout);
- it states the deadline after which the held items are released, so there must be one still
  ahead, and it gives a retry link;
- it holds no coupon and no other products (the template takes neither).

A privacy-restricted or anonymised order, or one without an address, gets nothing (D-30).
"""

import dataclasses
import datetime as dt
from enum import StrEnum

MIN_DELAY = dt.timedelta(minutes=15)
MAX_DELAY = dt.timedelta(minutes=60)


class Verdict(StrEnum):
    SEND = "send"
    NOT_AWAITING_PAYMENT = "not_awaiting_payment"
    ALREADY_PAID = "already_paid"
    NOT_ACTIVE = "not_active"
    NO_ADDRESS = "no_address"
    ALREADY_SENT = "already_sent"
    NO_DEADLINE = "no_deadline"
    DEADLINE_PASSED = "deadline_passed"
    TOO_EARLY = "too_early"
    TOO_LATE = "too_late"


@dataclasses.dataclass(frozen=True)
class Candidate:
    """What the rules read about one order, gathered by the service."""

    state: str
    paid_at: dt.datetime | None
    privacy_status: str
    email: str
    created_at: dt.datetime
    #: The latest failed payment attempt, when the provider reported one.
    failed_at: dt.datetime | None
    #: When the held items are released (the latest stock hold of the order), if any.
    deadline: dt.datetime | None
    already_sent: bool


def failure_time(candidate: Candidate) -> dt.datetime:
    """The moment the 15 to 60 minute window counts from."""
    return max(candidate.failed_at or candidate.created_at, candidate.created_at)


def decide(candidate: Candidate, now: dt.datetime) -> Verdict:
    if candidate.paid_at is not None:
        return Verdict.ALREADY_PAID
    if candidate.state != "awaiting_payment":
        return Verdict.NOT_AWAITING_PAYMENT
    if candidate.privacy_status != "active":
        return Verdict.NOT_ACTIVE
    if not candidate.email:
        return Verdict.NO_ADDRESS
    if candidate.already_sent:
        return Verdict.ALREADY_SENT
    if candidate.deadline is None:
        return Verdict.NO_DEADLINE
    if candidate.deadline <= now:
        return Verdict.DEADLINE_PASSED
    age = now - failure_time(candidate)
    if age < MIN_DELAY:
        return Verdict.TOO_EARLY
    if age > MAX_DELAY:
        return Verdict.TOO_LATE
    return Verdict.SEND
