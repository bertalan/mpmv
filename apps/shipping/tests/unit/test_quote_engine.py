"""SHP.9 slice 1: the pure quote rules (states, expiry, vendor input, split, fingerprint)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from apps.shipping import engine
from apps.shipping.engine import QuoteState as S

NOW = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (S.REQUESTED, S.PARTIAL),
        (S.REQUESTED, S.READY),
        (S.PARTIAL, S.READY),
        (S.READY, S.REVISION),
        (S.REVISION, S.READY),
        (S.READY, S.AWAITING_PAYMENT),
        (S.AWAITING_PAYMENT, S.PAID),
        (S.REQUESTED, S.EXPIRED),
        (S.READY, S.EXPIRED),
    ],
)
def test_arrows_of_the_diagram_are_allowed(source: S, target: S) -> None:
    engine.check_quote_transition(source, target)


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (S.REQUESTED, S.AWAITING_PAYMENT),  # an unquoted request is never payable (bug 2026-09-23)
        (S.REQUESTED, S.PAID),
        (S.PARTIAL, S.AWAITING_PAYMENT),
        (S.EXPIRED, S.READY),
        (S.PAID, S.READY),
        (S.AWAITING_PAYMENT, S.EXPIRED),
    ],
)
def test_other_changes_are_refused(source: S, target: S) -> None:
    with pytest.raises(engine.IllegalQuoteTransition):
        engine.check_quote_transition(source, target)


def test_a_vendor_quote_moves_the_request_on() -> None:
    assert engine.state_after_quote(S.REQUESTED, quoted=1, vendors=2) == S.PARTIAL
    assert engine.state_after_quote(S.PARTIAL, quoted=2, vendors=2) == S.READY
    assert engine.state_after_quote(S.REQUESTED, quoted=1, vendors=1) == S.READY
    assert engine.state_after_quote(S.PARTIAL, quoted=1, vendors=2) == S.PARTIAL
    assert engine.state_after_quote(S.READY, quoted=2, vendors=2) == S.REVISION


def test_a_request_in_revision_stays_in_revision_until_it_is_sent() -> None:
    # Only `send_quote` leads back to ready (new token, revision +1); an edit never does.
    assert engine.state_after_quote(S.REVISION, quoted=2, vendors=2) == S.REVISION
    assert engine.state_after_quote(S.REVISION, quoted=1, vendors=2) == S.REVISION


def test_a_quote_cannot_move_a_closed_request() -> None:
    with pytest.raises(engine.IllegalQuoteTransition):
        engine.state_after_quote(S.EXPIRED, quoted=1, vendors=1)
    with pytest.raises(engine.IllegalQuoteTransition):
        engine.state_after_quote(S.AWAITING_PAYMENT, quoted=1, vendors=1)


def test_expiry_defaults_to_168_hours_and_is_inclusive_of_the_instant() -> None:
    expires = engine.quote_expiry(NOW)
    assert expires == NOW + timedelta(hours=168)
    assert engine.quote_expiry(NOW, 24) == NOW + timedelta(hours=24)
    assert not engine.quote_expired(S.READY, expires, expires - timedelta(seconds=1))
    assert engine.quote_expired(S.READY, expires, expires)


def test_expiry_hours_must_be_positive() -> None:
    with pytest.raises(engine.InvalidQuote):
        engine.quote_expiry(NOW, 0)


@pytest.mark.parametrize("state", [S.AWAITING_PAYMENT, S.PAID, S.EXPIRED])
def test_only_open_states_expire(state: S) -> None:
    assert not engine.quote_expired(state, NOW, NOW + timedelta(days=30))


@pytest.mark.parametrize("state", [S.REQUESTED, S.PARTIAL, S.READY, S.REVISION])
def test_open_states_expire(state: S) -> None:
    assert engine.quote_expired(state, NOW, NOW)


def test_the_link_is_valid_only_for_the_current_revision() -> None:
    assert engine.link_is_valid(
        S.READY,
        link_revision=2,
        current_revision=2,
        expires_at=NOW + timedelta(hours=1),
        used=False,
        now=NOW,
    )
    for kwargs in (
        {"link_revision": 1},
        {"expires_at": NOW},
        {"used": True},
        {"state": S.REVISION},
        {"state": S.EXPIRED},
    ):
        args = {
            "state": S.READY,
            "link_revision": 2,
            "current_revision": 2,
            "expires_at": NOW + timedelta(hours=1),
            "used": False,
            "now": NOW,
        } | kwargs
        assert not engine.link_is_valid(**args)  # type: ignore[arg-type]


def test_a_valid_vendor_quote_is_normalised() -> None:
    quote = engine.validate_vendor_quote(
        Decimal("7.5"), Decimal("1.005"), " note ", goods_total=Decimal("40.00")
    )
    assert quote == engine.VendorQuote(Decimal("7.50"), Decimal("1.01"), "note")


@pytest.mark.parametrize(
    ("shipping", "discount", "note"),
    [
        ("-0.01", "0", ""),  # negative shipping
        ("5", "-1", ""),  # negative discount
        ("5", "40.01", ""),  # discount above the vendor's goods total
        ("5", "0", "x" * 501),  # note too long
        ("NaN", "0", ""),
        ("Infinity", "0", ""),
    ],
)
def test_invalid_vendor_quotes_are_refused(shipping: str, discount: str, note: str) -> None:
    with pytest.raises(engine.InvalidQuote):
        engine.validate_vendor_quote(
            Decimal(shipping), Decimal(discount), note, goods_total=Decimal("40.00")
        )


def test_the_note_may_have_500_characters_and_the_discount_the_whole_goods_total() -> None:
    quote = engine.validate_vendor_quote(
        Decimal("0"), Decimal("40"), "x" * 500, goods_total=Decimal("40.00")
    )
    assert quote.discount == Decimal("40.00")


def test_the_discount_is_split_in_proportion_and_the_remainder_goes_last() -> None:
    shares = engine.split_discount(
        [Decimal("10.00"), Decimal("10.00"), Decimal("10.00")], Decimal("1.00")
    )
    assert shares == [Decimal("0.33"), Decimal("0.33"), Decimal("0.34")]
    assert sum(shares) == Decimal("1.00")


def test_a_split_rounds_half_up_per_line() -> None:
    shares = engine.split_discount([Decimal("1.00"), Decimal("3.00")], Decimal("0.10"))
    assert shares == [Decimal("0.03"), Decimal("0.07")]  # 0.025 rounds up to 0.03


def test_a_zero_discount_and_a_full_discount() -> None:
    assert (
        engine.split_discount([Decimal("5"), Decimal("5")], Decimal("0")) == [Decimal("0.00")] * 2
    )
    assert engine.split_discount([Decimal("5"), Decimal("7")], Decimal("12")) == [
        Decimal("5.00"),
        Decimal("7.00"),
    ]


def test_a_split_never_exceeds_a_line() -> None:
    # 0.01 over three equal lines: the first two round to 0.00, the last takes the cent.
    assert engine.split_discount([Decimal("1")] * 3, Decimal("0.01")) == [
        Decimal("0.00"),
        Decimal("0.00"),
        Decimal("0.01"),
    ]


def test_a_discount_above_the_lines_is_refused() -> None:
    with pytest.raises(engine.InvalidQuote):
        engine.split_discount([Decimal("5")], Decimal("5.01"))


ADDRESS = {"country": "IT", "postcode": "70123", "city": "Bari", "line1": "Via Roma 1"}
LINES = [("SKU-1", 2, Decimal("10.00")), ("SKU-2", 1, Decimal("4.50"))]


def test_the_fingerprint_follows_address_and_lines_not_the_quote() -> None:
    base = engine.quote_fingerprint(ADDRESS, LINES)
    assert base == engine.quote_fingerprint(dict(reversed(ADDRESS.items())), list(reversed(LINES)))
    assert base != engine.quote_fingerprint(ADDRESS | {"postcode": "70124"}, LINES)
    assert base != engine.quote_fingerprint(ADDRESS, [("SKU-1", 3, Decimal("10.00")), LINES[1]])
    assert base != engine.quote_fingerprint(ADDRESS, LINES[:1])
    assert len(base) == 64


@pytest.mark.parametrize(
    ("lines", "discount"),
    [
        # the earlier shares round down: the remainder does not fit on the last line
        (["0.07", "0.07", "0.07", "0.01"], "0.20"),
        # the earlier shares round up: the remainder would be negative
        (["1.00"] * 6, "0.03"),
        (["5.00", "0.00"], "5.00"),
    ],
)
def test_no_share_is_negative_or_above_its_line(lines: list[str], discount: str) -> None:
    totals = [Decimal(line) for line in lines]
    shares = engine.split_discount(totals, Decimal(discount))
    assert sum(shares) == Decimal(discount)
    assert all(0 <= share <= line for share, line in zip(shares, totals, strict=True))
