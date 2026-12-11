"""VEN.8: the pure ledger <-> provider matcher (no database, no provider call).

The nightly reconciliation compares the ledger's `transfer` and `transfer_reversal` entries with
the transfers and transfer reversals the payment provider reports. It only reads: every difference
is an anomaly for the report, nothing is corrected. Amounts are compared in minor units.
"""

import datetime as dt
from decimal import Decimal

import pytest

from apps.ledger import engine as ledger_engine
from apps.ledger import reconciliation_engine as rec
from apps.ledger.reconciliation_engine import LedgerMovement, ProviderMovement

D = Decimal
UTC = dt.UTC
START = dt.datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
END = dt.datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
NOON = dt.datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
TRANSFER = ledger_engine.TRANSFER
REVERSAL = ledger_engine.TRANSFER_REVERSAL


def ledger(
    ref: str,
    amount: str,
    *,
    kind: str = TRANSFER,
    account: str = "acct_v1",
    currency: str = "EUR",
    at: dt.datetime = NOON,
    entry: str = "",
    transfer_ref: str = "",
    reversal_pending: bool = False,
) -> LedgerMovement:
    return LedgerMovement(
        entry_id=entry or f"le-{ref or 'none'}",
        kind=kind,
        ref=ref,
        account_ref=account,
        amount=D(amount),
        currency=currency,
        recorded_at=at,
        transfer_ref=transfer_ref,
        reversal_pending=reversal_pending,
    )


def provider(
    ref: str,
    amount: str,
    *,
    kind: str = TRANSFER,
    account: str = "acct_v1",
    currency: str = "EUR",
    at: dt.datetime = NOON,
    transfer_ref: str = "",
) -> ProviderMovement:
    return ProviderMovement(
        ref=ref,
        kind=kind,
        account_ref=account,
        amount=D(amount),
        currency=currency,
        created_at=at,
        transfer_ref=transfer_ref,
    )


def run(
    ledger_rows: list[LedgerMovement], provider_rows: list[ProviderMovement]
) -> rec.Reconciliation:
    return rec.reconcile(ledger_rows, provider_rows, window_start=START, window_end=END)


def kinds(result: rec.Reconciliation) -> list[str]:
    return [a.kind for a in result.anomalies]


# -- clean runs


def test_matching_transfers_and_reversals_are_clean() -> None:
    result = run(
        [
            ledger("tr_1", "-50.99"),
            ledger("tr_2", "-51.42", account="acct_v2"),
            ledger("trr_1", "10.00", kind=REVERSAL, transfer_ref="tr_1"),
        ],
        [
            provider("tr_1", "50.99"),
            provider("tr_2", "51.42", account="acct_v2"),
            provider("trr_1", "10.00", kind=REVERSAL, transfer_ref="tr_1"),
        ],
    )
    assert result.clean
    assert result.anomalies == ()
    assert result.matched == 3
    # Net money sent to vendors in the window, as minor units, from both sides.
    assert result.ledger_net_minor == result.provider_net_minor == 5099 + 5142 - 1000


def test_no_movement_on_either_side_is_clean() -> None:
    result = run([], [])
    assert result.clean
    assert result.matched == 0


def test_other_ledger_kinds_are_not_reconciled_with_the_provider() -> None:
    sale = ledger("", "120.00", kind=ledger_engine.SALE)
    result = run([sale], [])
    assert result.clean
    assert result.matched == 0


def test_amounts_are_compared_in_minor_units_not_by_decimal_form() -> None:
    result = run([ledger("tr_1", "-50.9")], [provider("tr_1", "50.90")])
    assert result.clean


# -- the anomaly kinds (a simulated discrepancy is always reported, never fixed)


def test_amount_mismatch_reports_both_figures() -> None:
    result = run([ledger("tr_1", "-50.99")], [provider("tr_1", "50.98")])
    assert kinds(result) == [rec.AMOUNT_MISMATCH]
    anomaly = result.anomalies[0]
    assert (anomaly.ref, anomaly.ledger_minor, anomaly.provider_minor) == ("tr_1", 5099, 5098)
    assert anomaly.ledger_entries == ("le-tr_1",)
    assert not result.clean
    assert result.matched == 0


def test_a_one_cent_difference_on_a_reversal_is_an_anomaly() -> None:
    result = run(
        [ledger("trr_1", "10.00", kind=REVERSAL, transfer_ref="tr_1")],
        [provider("trr_1", "10.01", kind=REVERSAL, transfer_ref="tr_1")],
    )
    assert kinds(result) == [rec.AMOUNT_MISMATCH]


def test_transfer_to_another_account_than_the_ledger_says() -> None:
    # A vendor relinked to a new payout account after the money left (STAGE, 2026-11-14).
    result = run([ledger("tr_1", "-50.99")], [provider("tr_1", "50.99", account="acct_v9")])
    assert kinds(result) == [rec.ACCOUNT_MISMATCH]
    assert result.anomalies[0].account_ref == "acct_v1"
    assert result.anomalies[0].provider_account_ref == "acct_v9"


def test_currency_mismatch() -> None:
    result = run([ledger("tr_1", "-50.99")], [provider("tr_1", "50.99", currency="USD")])
    assert kinds(result) == [rec.CURRENCY_MISMATCH]


def test_kind_mismatch_when_the_same_ref_is_a_transfer_on_one_side_only() -> None:
    result = run([ledger("tr_1", "-50.99")], [provider("tr_1", "50.99", kind=REVERSAL)])
    assert kinds(result) == [rec.KIND_MISMATCH]


def test_reversal_taken_from_another_transfer() -> None:
    result = run(
        [ledger("trr_1", "10.00", kind=REVERSAL, transfer_ref="tr_1")],
        [provider("trr_1", "10.00", kind=REVERSAL, transfer_ref="tr_2")],
    )
    assert kinds(result) == [rec.REVERSAL_PARENT_MISMATCH]


def test_several_differences_on_one_movement_are_each_reported() -> None:
    result = run([ledger("tr_1", "-50.99")], [provider("tr_1", "50.00", account="acct_v9")])
    assert sorted(kinds(result)) == sorted([rec.AMOUNT_MISMATCH, rec.ACCOUNT_MISMATCH])


def test_ledger_transfer_the_provider_does_not_know() -> None:
    result = run([ledger("tr_1", "-50.99")], [])
    assert kinds(result) == [rec.MISSING_AT_PROVIDER]
    assert result.anomalies[0].ledger_minor == 5099
    assert result.anomalies[0].provider_minor is None


def test_provider_transfer_with_no_ledger_entry() -> None:
    # Money left with nothing recorded (the transfer was made but the posting failed), or a
    # second transfer for the same vendor order: either way the vendor got money the ledger
    # does not show.
    result = run([ledger("tr_1", "-50.99")], [provider("tr_1", "50.99"), provider("tr_9", "50.99")])
    assert kinds(result) == [rec.MISSING_IN_LEDGER]
    anomaly = result.anomalies[0]
    assert (anomaly.ref, anomaly.provider_minor, anomaly.ledger_minor) == ("tr_9", 5099, None)
    assert anomaly.provider_account_ref == "acct_v1"
    assert result.matched == 1


def test_provider_reversal_with_no_ledger_entry() -> None:
    result = run([], [provider("trr_1", "10.00", kind=REVERSAL, transfer_ref="tr_1")])
    assert kinds(result) == [rec.MISSING_IN_LEDGER]


def test_ledger_transfer_without_a_provider_reference() -> None:
    result = run([ledger("", "-50.99")], [])
    assert kinds(result) == [rec.UNREFERENCED_IN_LEDGER]
    assert result.anomalies[0].ledger_entries == ("le-none",)


def test_a_reversal_still_pending_at_the_provider_is_labelled_as_such() -> None:
    # PAY.4: the buyer was refunded but taking the vendor's share back failed; the ledger row
    # exists without a provider reference until the retry succeeds. Still reported, not hidden.
    row = ledger("", "10.00", kind=REVERSAL, transfer_ref="tr_1", reversal_pending=True)
    result = run([row], [])
    assert kinds(result) == [rec.REVERSAL_PENDING_AT_PROVIDER]
    assert result.anomalies[0].ledger_minor == 1000


def test_a_reversal_pending_since_an_earlier_night_is_reported_every_night() -> None:
    # PAY.4 alerts once; the report keeps showing the gap for as long as the retry is pending,
    # not only on the night the reversal was posted. The service passes every pending row.
    posted = START - dt.timedelta(days=3)
    row = ledger("", "10.00", kind=REVERSAL, at=posted, transfer_ref="tr_1", reversal_pending=True)
    assert kinds(run([row], [])) == [rec.REVERSAL_PENDING_AT_PROVIDER]
    # one with a reference too (it does not happen today, but it is no less pending)
    with_ref = ledger("trr_1", "10.00", kind=REVERSAL, at=posted, reversal_pending=True)
    assert kinds(run([with_ref], [])) == [rec.REVERSAL_PENDING_AT_PROVIDER]
    # one posted after the window is the next run's
    late = ledger("", "10.00", kind=REVERSAL, at=END, reversal_pending=True)
    assert run([late], []).clean
    assert run([late], []).pending == 1


def test_a_retried_reversal_without_its_late_reference_is_missing_in_the_ledger() -> None:
    # PAY.4: the first reversal failed, so the line was posted without a reference; the retry
    # succeeded later and the provider reports the reversal tonight. Without the reference the
    # retry linked (PAY.8, `services.effective_external_ref`), the pair cannot be matched.
    posted = START - dt.timedelta(days=1)
    line = ledger("", "10.00", kind=REVERSAL, at=posted, transfer_ref="tr_1")
    reversal = provider("trr_1", "10.00", kind=REVERSAL, transfer_ref="tr_1")
    result = run([line], [reversal])
    assert kinds(result) == [rec.MISSING_IN_LEDGER]
    assert result.anomalies[0].ref == "trr_1"
    # posted inside the window, the line is unreferenced as well
    inside = ledger("", "10.00", kind=REVERSAL, transfer_ref="tr_1")
    assert kinds(run([inside], [reversal])) == [rec.MISSING_IN_LEDGER, rec.UNREFERENCED_IN_LEDGER]


def test_a_retried_reversal_with_its_late_reference_matches() -> None:
    # Slice 3 fills `ref` with `services.effective_external_ref` (PAY.8): the linked reference.
    posted = START - dt.timedelta(days=1)
    line = ledger("trr_1", "10.00", kind=REVERSAL, at=posted, transfer_ref="tr_1")
    result = run([line], [provider("trr_1", "10.00", kind=REVERSAL, transfer_ref="tr_1")])
    assert result.clean
    assert result.matched == 1


def test_the_pending_label_applies_to_reversals_only() -> None:
    with pytest.raises(ValueError, match="pending"):
        run([ledger("", "-50.99", reversal_pending=True)], [])


def test_the_same_provider_reference_twice_in_the_ledger() -> None:
    result = run(
        [ledger("tr_1", "-50.99", entry="le-a"), ledger("tr_1", "-50.99", entry="le-b")],
        [provider("tr_1", "50.99")],
    )
    assert kinds(result) == [rec.DUPLICATE_IN_LEDGER]
    assert result.anomalies[0].ledger_entries == ("le-a", "le-b")
    assert result.anomalies[0].ledger_minor == 10198
    assert result.matched == 0


def test_a_reference_posted_again_tonight_is_a_duplicate_even_if_first_posted_before() -> None:
    # The service passes earlier ledger rows (the lookback): a second posting inside the window
    # of a reference first posted before it is a duplicate, with or without the provider line.
    first = ledger("tr_1", "-50.99", at=START - dt.timedelta(days=2), entry="le-a")
    again = ledger("tr_1", "-50.99", entry="le-b")
    for provider_rows in ([], [provider("tr_1", "50.99", at=START - dt.timedelta(days=2))]):
        result = run([first, again], provider_rows)
        assert kinds(result) == [rec.DUPLICATE_IN_LEDGER]
        assert result.anomalies[0].ledger_entries == ("le-a", "le-b")


def test_a_duplicate_with_a_provider_line_names_what_else_differs() -> None:
    # Reported once as a duplicate; a mismatch with the provider line is named in the detail.
    rows = [
        ledger("tr_1", "-50.99", entry="le-a"),
        ledger("tr_1", "-50.00", account="acct_v2", entry="le-b"),
    ]
    result = run(rows, [provider("tr_1", "50.99")])
    assert kinds(result) == [rec.DUPLICATE_IN_LEDGER]
    duplicate = result.anomalies[0]
    assert (duplicate.provider_account_ref, duplicate.provider_minor) == ("acct_v1", 5099)
    assert (
        duplicate.detail == "also differs from the provider line: amount_mismatch, account_mismatch"
    )
    # identical postings: nothing else to name
    same = run(
        [ledger("tr_1", "-50.99", entry="le-a"), ledger("tr_1", "-50.99", entry="le-b")],
        [provider("tr_1", "50.99")],
    )
    assert same.anomalies[0].detail == ""


def test_a_duplicate_is_reported_on_the_night_its_second_posting_falls_in() -> None:
    first = ledger("tr_1", "-50.99", at=START - dt.timedelta(days=2), entry="le-a")
    both_before = ledger("tr_1", "-50.99", at=START - dt.timedelta(days=1), entry="le-b")
    assert run([first, both_before], []).clean  # an earlier night reported it
    after = ledger("tr_1", "-50.99", at=END, entry="le-b")
    result = run([first, after], [])
    assert result.clean
    assert result.pending == 1  # the next night reports it


# -- the window: only what is settled inside it can be missing


def test_a_provider_movement_before_the_window_only_serves_matching() -> None:
    # The provider list starts a little before the window so that a transfer made just before
    # midnight and recorded just after it still matches; on its own it is not reported.
    early = START - dt.timedelta(minutes=5)
    result = run([ledger("tr_1", "-50.99", at=START)], [provider("tr_1", "50.99", at=early)])
    assert result.clean
    assert result.matched == 1
    assert run([], [provider("tr_2", "50.99", at=early)]).clean


def test_rows_from_the_window_end_on_are_pending_not_missing() -> None:
    late = END + dt.timedelta(seconds=1)
    result = run([ledger("tr_1", "-50.99", at=late)], [provider("tr_2", "51.42", at=END)])
    assert result.clean
    assert result.pending == 2


def test_rows_just_across_the_window_end_match_when_both_lists_run_past_it() -> None:
    # The service's contract: both lists run a little past `window_end`, as the provider list
    # starts a little before `window_start`, so a movement made at end-1s and recorded at
    # end+1s (or the other way round) still matches.
    just_before, just_after = END - dt.timedelta(seconds=1), END + dt.timedelta(seconds=1)
    result = run(
        [ledger("tr_1", "-50.99", at=just_after), ledger("tr_2", "-12.00", at=just_before)],
        [provider("tr_1", "50.99", at=just_before), provider("tr_2", "12.00", at=just_after)],
    )
    assert result.clean
    assert result.matched == 2
    # a list cut at `window_end` would report them missing
    cut = run(
        [ledger("tr_2", "-12.00", at=just_before)], [provider("tr_1", "50.99", at=just_before)]
    )
    assert kinds(cut) == [rec.MISSING_IN_LEDGER, rec.MISSING_AT_PROVIDER]


def test_a_ledger_row_before_the_window_is_not_reported_missing() -> None:
    early = START - dt.timedelta(days=2)
    assert run([ledger("tr_1", "-50.99", at=early)], []).clean


def test_a_mismatch_is_reported_even_when_one_side_is_outside_the_window() -> None:
    early = START - dt.timedelta(minutes=5)
    result = run([ledger("tr_1", "-50.99")], [provider("tr_1", "50.00", at=early)])
    assert kinds(result) == [rec.AMOUNT_MISMATCH]


# -- a transfer is never taken back beyond what it sent


def test_reversals_beyond_their_transfer_in_the_ledger() -> None:
    early = START - dt.timedelta(days=2)
    rows = [
        ledger("tr_1", "-50.00", at=early),
        ledger("trr_1", "30.00", kind=REVERSAL, at=early, transfer_ref="tr_1", entry="le-r1"),
        ledger("trr_2", "20.01", kind=REVERSAL, transfer_ref="tr_1", entry="le-r2"),
    ]
    lines = [
        provider("trr_1", "30.00", kind=REVERSAL, at=early, transfer_ref="tr_1"),
        provider("trr_2", "20.01", kind=REVERSAL, transfer_ref="tr_1"),
    ]
    result = run(rows, lines)
    assert kinds(result) == [rec.REVERSED_OVER_TRANSFER]
    over = result.anomalies[0]
    assert (over.ref, over.ledger_entries, over.ledger_minor) == ("tr_1", ("le-r1", "le-r2"), 5001)
    assert over.detail == "ledger: reversals 5001 > transfer 5000"
    # exactly the transfer is fine
    rows[2] = ledger("trr_2", "20.00", kind=REVERSAL, transfer_ref="tr_1", entry="le-r2")
    lines[1] = provider("trr_2", "20.00", kind=REVERSAL, transfer_ref="tr_1")
    assert run(rows, lines).clean


def test_reversals_beyond_their_transfer_at_the_provider() -> None:
    early = START - dt.timedelta(days=2)
    result = run(
        [],
        [
            provider("tr_1", "50.00", at=early),
            provider("trr_1", "50.01", kind=REVERSAL, at=early, transfer_ref="tr_1"),
            provider("trr_2", "1.00", kind=REVERSAL, at=early, transfer_ref="tr_1"),
        ],
    )
    assert result.clean  # all before the window: an earlier night reported it
    result = run(
        [],
        [provider("tr_1", "50.00"), provider("trr_1", "50.01", kind=REVERSAL, transfer_ref="tr_1")],
    )
    assert rec.REVERSED_OVER_TRANSFER in kinds(result)
    over = next(a for a in result.anomalies if a.kind == rec.REVERSED_OVER_TRANSFER)
    assert (over.ref, over.provider_minor) == ("tr_1", 5001)
    assert over.detail == "provider: reversals 5001 > transfer 5000"


# -- the report is stable and the inputs are checked


def test_anomalies_come_in_a_stable_order() -> None:
    rows = [ledger("tr_3", "-1.00"), ledger("tr_1", "-1.00"), ledger("", "-1.00")]
    first = run(rows, [provider("tr_2", "1.00")])
    second = run(list(reversed(rows)), [provider("tr_2", "1.00")])
    assert first.anomalies == second.anomalies
    assert [a.ref for a in first.anomalies if a.kind == rec.MISSING_AT_PROVIDER] == [
        "tr_1",
        "tr_3",
    ]


def test_the_same_provider_line_listed_twice_counts_once() -> None:
    line = provider("tr_1", "50.99")
    result = run([ledger("tr_1", "-50.99")], [line, line])
    assert result.clean
    assert result.matched == 1


def test_two_different_provider_lines_with_one_reference_are_refused() -> None:
    with pytest.raises(ValueError, match="tr_1"):
        run([], [provider("tr_1", "50.99"), provider("tr_1", "50.98")])


def test_a_ledger_movement_with_the_wrong_sign_is_refused() -> None:
    with pytest.raises(ValueError, match="sign"):
        run([ledger("tr_1", "50.99")], [])


def test_sub_cent_and_float_amounts_are_refused() -> None:
    with pytest.raises(ValueError, match="cent"):
        run([], [provider("tr_1", "50.991")])
    with pytest.raises(TypeError):
        rec.to_minor(50.99)  # type: ignore[arg-type]


def test_naive_datetimes_are_refused() -> None:
    with pytest.raises(ValueError, match="timezone"):
        rec.reconcile([], [], window_start=dt.datetime(2026, 12, 1), window_end=END)
