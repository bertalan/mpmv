"""Pure ledger <-> payment provider matcher for the nightly reconciliation (VEN.8, spec 04 flow 5).

The ledger's `transfer` and `transfer_reversal` entries record the money sent to each vendor's
payout account and taken back from it. The provider reports the same movements (its transfers and
transfer reversals, read through the `PaymentProvider` interface). `reconcile` pairs them by the
provider reference and lists every difference as an `Anomaly`.

It only reads. Nothing here, or in the job built on it, writes or corrects a ledger entry: an
anomaly goes to the report and to staff, who correct the ledger with a new entry if needed.

No ORM, no clock, no provider call. Amounts are compared in minor units (cents; the ledger is in
EUR only), never as `Decimal` text or floats.

The window: the job reconciles what settled in `[window_start, window_end)`. A row on either side
may be missing only when it falls inside the window. The provider list may start a little before
the window, so that a transfer made just before the start and recorded in the ledger just after it
still matches; such an early row is never reported on its own. Rows from `window_end` on are
`pending`: they are still being settled and the next run looks at them.

The caller's contract (the service of slice 3):
- Both lists run a little past `window_end` too, so a movement made just before the end and
  recorded just after it (on either side) still matches.
- The ledger list holds the earlier rows of the lookback as well, so a reference posted again
  inside the window is a duplicate even when its first posting was before the window.
- Whatever their date, the ledger list also holds every row whose (effective) reference appears
  in the provider list, and every row linked in the window (`EntryExternalRef.recorded_at`): a
  retry can succeed days after its line was posted, older than the lookback, and a reference
  posted again after the lookback must still meet its first posting.
- Every reversal still pending at the provider (`reversal_pending`) is passed, whatever its date:
  it is reported every run until the retry succeeds, not only on the night it was posted.
- A ledger row's `ref` is `services.effective_external_ref` (PAY.8): the entry's own provider
  reference, else the one a later successful retry linked to it. Without it, a retried reversal
  shows as `missing_in_ledger` (and `unreferenced_in_ledger` on the night it was posted).

A duplicate in the ledger that also has a provider line is reported once, as
`duplicate_in_ledger`, with the provider's figures; the per-field checks (amount, account,
currency, kind, parent) are not reported as anomalies of their own then, but each of them that
fails for any row of the group is named in the anomaly's `detail`, so nothing hides behind it.
"""

import dataclasses
import datetime as dt
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from .engine import TRANSFER, TRANSFER_REVERSAL

KINDS: Final = (TRANSFER, TRANSFER_REVERSAL)

# The anomaly kinds, in report order.
MISSING_IN_LEDGER: Final = "missing_in_ledger"  # money moved at the provider, no ledger entry
MISSING_AT_PROVIDER: Final = "missing_at_provider"  # a ledger entry the provider does not know
AMOUNT_MISMATCH: Final = "amount_mismatch"
ACCOUNT_MISMATCH: Final = "account_mismatch"  # another payout account than the ledger says
CURRENCY_MISMATCH: Final = "currency_mismatch"
KIND_MISMATCH: Final = "kind_mismatch"  # a transfer on one side, a reversal on the other
REVERSAL_PARENT_MISMATCH: Final = "reversal_parent_mismatch"  # taken back from another transfer
# One side takes back from a transfer more than the transfer sent (the rows passed, so a sum
# over part of the reversals: never a false alarm, but it may miss reversals not passed).
REVERSED_OVER_TRANSFER: Final = "reversed_over_transfer"
DUPLICATE_IN_LEDGER: Final = "duplicate_in_ledger"  # one provider reference on several entries
UNREFERENCED_IN_LEDGER: Final = "unreferenced_in_ledger"  # an entry with no provider reference
# PAY.4: the buyer was refunded but taking the vendor's share back failed and is being retried
# (`Refund.reversal_pending`, already alerted as `ledger.refund_reversal_pending`): the ledger
# counts a reversal the provider has not made yet. Reported under its own name, never hidden.
REVERSAL_PENDING_AT_PROVIDER: Final = "reversal_pending_at_provider"
ANOMALY_KINDS: Final = (
    MISSING_IN_LEDGER,
    MISSING_AT_PROVIDER,
    AMOUNT_MISMATCH,
    ACCOUNT_MISMATCH,
    CURRENCY_MISMATCH,
    KIND_MISMATCH,
    REVERSAL_PARENT_MISMATCH,
    REVERSED_OVER_TRANSFER,
    DUPLICATE_IN_LEDGER,
    UNREFERENCED_IN_LEDGER,
    REVERSAL_PENDING_AT_PROVIDER,
)

_BEFORE, _INSIDE, _AFTER = "before", "inside", "after"


@dataclass(frozen=True)
class LedgerMovement:
    """One `transfer` or `transfer_reversal` ledger entry. `amount` is the signed ledger amount:
    negative for a transfer (a debit of the vendor's balance), positive for a reversal.
    `transfer_ref` is, for a reversal, the transfer it takes money back from (when known).
    `reversal_pending` marks a reversal whose provider call is still being retried (PAY.4)."""

    entry_id: str
    kind: str
    ref: str
    account_ref: str
    amount: Decimal
    currency: str
    recorded_at: dt.datetime
    transfer_ref: str = ""
    reversal_pending: bool = False


@dataclass(frozen=True)
class ProviderMovement:
    """One transfer or transfer reversal as the provider reports it; `amount` is positive."""

    ref: str
    kind: str
    account_ref: str
    amount: Decimal
    currency: str
    created_at: dt.datetime
    transfer_ref: str = ""


@dataclass(frozen=True)
class Anomaly:
    kind: str
    ref: str
    ledger_entries: tuple[str, ...] = ()
    account_ref: str = ""  # the ledger's payout account
    provider_account_ref: str = ""
    ledger_minor: int | None = None
    provider_minor: int | None = None
    detail: str = ""


@dataclass(frozen=True)
class Reconciliation:
    """The result of one run. `ledger_net_minor` and `provider_net_minor` are the money sent to
    vendors minus the money taken back, over the rows inside the window on each side; they are
    figures for the report and may differ at the window's edges while every row matches."""

    matched: int
    pending: int
    anomalies: tuple[Anomaly, ...]
    ledger_net_minor: int
    provider_net_minor: int

    @property
    def clean(self) -> bool:
        return not self.anomalies


def to_minor(amount: Decimal) -> int:
    """Whole cents of `amount`. Floats and amounts finer than a cent are refused."""
    if not isinstance(amount, Decimal):
        raise TypeError("amounts must be Decimal")
    scaled = amount * 100
    if scaled != scaled.to_integral_value():
        raise ValueError(f"amount {amount} is finer than a cent")
    return int(scaled)


def reconcile(
    ledger: Iterable[LedgerMovement],
    provider: Iterable[ProviderMovement],
    *,
    window_start: dt.datetime,
    window_end: dt.datetime,
) -> Reconciliation:
    """Pair ledger and provider movements by provider reference and list the differences.

    Ledger rows of any other kind are ignored. Raises `ValueError` on input that cannot be
    reconciled (a naive datetime, a ledger amount with the wrong sign, an amount finer than a
    cent, two different provider lines with one reference): a broken input, not an anomaly."""
    _aware(window_start)
    _aware(window_end)
    if window_end <= window_start:
        raise ValueError("the window must end after it starts")

    def place(at: dt.datetime) -> str:
        _aware(at)
        if at < window_start:
            return _BEFORE
        return _INSIDE if at < window_end else _AFTER

    rows = [row for row in ledger if row.kind in KINDS]
    by_ref: dict[str, list[LedgerMovement]] = {}
    unreferenced: list[LedgerMovement] = []
    ledger_net = 0
    for row in rows:
        minor = _ledger_minor(row)
        if place(row.recorded_at) == _INSIDE:
            ledger_net += minor if row.kind == TRANSFER else -minor
        (by_ref.setdefault(row.ref, []) if row.ref else unreferenced).append(row)
    remaining = _index(provider)
    provider_net = sum(
        (_signed(p) for p in remaining.values() if place(p.created_at) == _INSIDE), 0
    )

    anomalies: list[Anomaly] = []
    matched = pending = 0
    for row in unreferenced:
        where = place(row.recorded_at)
        if row.reversal_pending and where != _AFTER:  # every run while the retry is pending
            anomalies.append(_ledger_only(REVERSAL_PENDING_AT_PROVIDER, [row]))
        elif where == _INSIDE:
            anomalies.append(_ledger_only(UNREFERENCED_IN_LEDGER, [row]))
        pending += where == _AFTER
    anomalies.extend(_over_reversed_in_ledger(rows, place))
    anomalies.extend(_over_reversed_at_provider(remaining.values(), place))
    for ref, group in by_ref.items():
        other = remaining.pop(ref, None)
        # a second posting inside the window counts, even when the first was before it
        where = _group_place([place(row.recorded_at) for row in group])
        still_pending = other is None and any(row.reversal_pending for row in group)
        if other is None and where != _INSIDE and not (still_pending and where == _BEFORE):
            pending += where == _AFTER
            continue
        if len(group) > 1:
            anomalies.append(_duplicate(group, other))
        elif other is None:
            missing = REVERSAL_PENDING_AT_PROVIDER if group[0].reversal_pending else None
            anomalies.append(_ledger_only(missing or MISSING_AT_PROVIDER, group))
        else:
            differences = _compare(group[0], other)
            anomalies.extend(differences)
            matched += not differences
    for other in remaining.values():
        where = place(other.created_at)
        if where == _INSIDE:
            anomalies.append(
                Anomaly(
                    MISSING_IN_LEDGER,
                    other.ref,
                    provider_account_ref=other.account_ref,
                    provider_minor=to_minor(other.amount),
                )
            )
        pending += where == _AFTER

    anomalies.sort(key=lambda a: (ANOMALY_KINDS.index(a.kind), a.ref, a.ledger_entries))
    return Reconciliation(matched, pending, tuple(anomalies), ledger_net, provider_net)


def _group_place(places: list[str]) -> str:
    """Inside the window when any row is, else after it when any row is, else before it."""
    for where in (_INSIDE, _AFTER):
        if where in places:
            return where
    return _BEFORE


def _over_reversed_in_ledger(
    rows: list[LedgerMovement], place: Callable[[dt.datetime], str]
) -> list[Anomaly]:
    sent = {row.ref: _ledger_minor(row) for row in rows if row.kind == TRANSFER and row.ref}
    taken: dict[str, list[LedgerMovement]] = {}
    for row in rows:
        if row.kind == TRANSFER_REVERSAL and row.transfer_ref in sent:
            taken.setdefault(row.transfer_ref, []).append(row)
    found = []
    for parent, reversals in taken.items():
        total = sum(_ledger_minor(row) for row in reversals)
        tonight = any(place(row.recorded_at) == _INSIDE for row in reversals)
        if total > sent[parent] and tonight:
            first = reversals[0]
            found.append(
                Anomaly(
                    REVERSED_OVER_TRANSFER,
                    parent,
                    tuple(sorted(row.entry_id for row in reversals)),
                    account_ref=first.account_ref,
                    ledger_minor=total,
                    detail=f"ledger: reversals {total} > transfer {sent[parent]}",
                )
            )
    return found


def _over_reversed_at_provider(
    lines: Iterable[ProviderMovement], place: Callable[[dt.datetime], str]
) -> list[Anomaly]:
    rows = list(lines)
    sent = {row.ref: to_minor(row.amount) for row in rows if row.kind == TRANSFER}
    taken: dict[str, list[ProviderMovement]] = {}
    for row in rows:
        if row.kind == TRANSFER_REVERSAL and row.transfer_ref in sent:
            taken.setdefault(row.transfer_ref, []).append(row)
    found = []
    for parent, reversals in taken.items():
        total = sum(to_minor(row.amount) for row in reversals)
        tonight = any(place(row.created_at) == _INSIDE for row in reversals)
        if total > sent[parent] and tonight:
            found.append(
                Anomaly(
                    REVERSED_OVER_TRANSFER,
                    parent,
                    provider_account_ref=reversals[0].account_ref,
                    provider_minor=total,
                    detail=f"provider: reversals {total} > transfer {sent[parent]}",
                )
            )
    return found


def _compare(row: LedgerMovement, other: ProviderMovement) -> list[Anomaly]:
    ledger_minor, provider_minor = _ledger_minor(row), to_minor(other.amount)

    def anomaly(kind: str, detail: str = "") -> Anomaly:
        return Anomaly(
            kind,
            row.ref,
            (row.entry_id,),
            row.account_ref,
            other.account_ref,
            ledger_minor,
            provider_minor,
            detail,
        )

    if row.kind != other.kind:  # nothing else is comparable
        return [anomaly(KIND_MISMATCH, f"ledger {row.kind}, provider {other.kind}")]
    found = []
    if ledger_minor != provider_minor:
        found.append(anomaly(AMOUNT_MISMATCH))
    if row.account_ref != other.account_ref:
        found.append(anomaly(ACCOUNT_MISMATCH))
    if row.currency.upper() != other.currency.upper():
        detail = f"ledger {row.currency}, provider {other.currency}"
        found.append(anomaly(CURRENCY_MISMATCH, detail))
    parent = row.transfer_ref
    if row.kind == TRANSFER_REVERSAL and parent and parent != other.transfer_ref:
        detail = f"ledger {row.transfer_ref}, provider {other.transfer_ref or '-'}"
        found.append(anomaly(REVERSAL_PARENT_MISMATCH, detail))
    return found


def _duplicate(group: list[LedgerMovement], other: ProviderMovement | None) -> Anomaly:
    found = _ledger_only(DUPLICATE_IN_LEDGER, group, other)
    if other is None:
        return found
    failed = {difference.kind for row in group for difference in _compare(row, other)}
    if not failed:
        return found
    named = ", ".join(kind for kind in ANOMALY_KINDS if kind in failed)
    return dataclasses.replace(found, detail=f"also differs from the provider line: {named}")


def _ledger_only(
    kind: str, group: list[LedgerMovement], other: ProviderMovement | None = None
) -> Anomaly:
    first = group[0]
    return Anomaly(
        kind,
        first.ref,
        tuple(sorted(row.entry_id for row in group)),
        first.account_ref,
        other.account_ref if other else "",
        sum(_ledger_minor(row) for row in group),
        to_minor(other.amount) if other else None,
    )


def _ledger_minor(row: LedgerMovement) -> int:
    """The size of a ledger movement in cents, after checking its sign for its kind."""
    if row.reversal_pending and row.kind != TRANSFER_REVERSAL:
        raise ValueError(f"ledger entry {row.entry_id}: only a reversal can be pending")
    minor = to_minor(row.amount)
    if (row.kind == TRANSFER and minor >= 0) or (row.kind == TRANSFER_REVERSAL and minor <= 0):
        raise ValueError(f"ledger entry {row.entry_id}: wrong sign for a {row.kind}")
    return abs(minor)


def _signed(row: ProviderMovement) -> int:
    minor = to_minor(row.amount)
    return minor if row.kind == TRANSFER else -minor


def _index(provider: Iterable[ProviderMovement]) -> dict[str, ProviderMovement]:
    """The provider lines by reference. A line listed twice (overlapping pages) counts once; two
    different lines with one reference mean a broken adapter and are refused."""
    index: dict[str, ProviderMovement] = {}
    for row in provider:
        if row.kind not in KINDS:
            raise ValueError(f"provider line {row.ref}: unknown kind {row.kind!r}")
        if not row.ref:
            raise ValueError("a provider line has no reference")
        if to_minor(row.amount) <= 0:
            raise ValueError(f"provider line {row.ref}: the amount must be positive")
        _aware(row.created_at)
        seen = index.setdefault(row.ref, row)
        if seen != row:
            raise ValueError(f"provider reference {row.ref} is listed twice with different data")
    return index


def _aware(moment: dt.datetime) -> None:
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("datetimes must carry a timezone")
