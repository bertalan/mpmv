"""Proof of intra-EU dispatch (ORD.13, owner decision D-28, spec 07). Pure rules, no ORM.

A reverse-charge intra-EU supply (nature code `N3.2`) is exempt only if the goods really left for
another member state. Implementing Regulation (EU) 282/2011 art. 45a presumes it when the vendor
holds at least two non-contradictory proofs issued by two parties independent of each other, of
the vendor and of the buyer; when the buyer arranges the transport, the buyer's written receipt
declaration is also needed, due by the 10th day of the month following the dispatch. The
declaration is not peremptory: one received after the due date still gives the presumption and is
only flagged late (Commission Explanatory Notes on the 2020 quick fixes, section 5.3.5).

The platform is not the seller (spec 00): it does no bookkeeping for the vendor. These rules only
tell the vendor which evidence it holds and what is missing. Storage of the documents, the upload
screens, the buyer's declaration flow and the reminders come in later ORD.13 slices.
"""

import datetime as dt
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

#: The nature code of an intra-EU supply (art. 138; TAX.3, D-28).
INTRA_EU_NATURE_CODE: Final = "N3.2"

# --- who arranged the transport ---------------------------------------------------------------

VENDOR_ARRANGED: Final = "vendor"  # by or on behalf of the vendor (art. 45a(1)(a))
BUYER_ARRANGED: Final = "buyer"  # by or on behalf of the buyer (art. 45a(1)(b))
ARRANGEMENTS: Final = frozenset({VENDOR_ARRANGED, BUYER_ARRANGED})

# --- proof kinds (spec 07 §Proof of intra-EU dispatch) ----------------------------------------

# Group A: transport documents (art. 45a(3)(a)). The presumption needs at least one of them.
SIGNED_CMR: Final = "signed_cmr"
BILL_OF_LADING: Final = "bill_of_lading"
AIRFREIGHT_INVOICE: Final = "airfreight_invoice"
CARRIER_INVOICE: Final = "carrier_invoice"  # invoice of the carrier or freight forwarder
# Group B: corroborating documents (art. 45a(3)(b)).
TRANSPORT_INSURANCE: Final = "transport_insurance"  # insurance policy for the transport
TRANSPORT_PAYMENT_BANK_DOCUMENT: Final = "transport_payment_bank_document"  # payment of transport
AUTHORITY_ARRIVAL_CONFIRMATION: Final = "authority_arrival_confirmation"  # e.g. a notary
WAREHOUSE_RECEIPT: Final = "warehouse_receipt"  # warehouse keeper in the destination state
# Not listed in the Regulation: online carrier tracking. It is stored as supporting evidence but
# is neither Group A nor Group B: it never counts towards the presumption, alone or with others.
TRACKING_RECORD: Final = "tracking_record"

#: Art. 45a(3)(a): documents relating to the transport itself.
GROUP_A_KINDS: Final = frozenset({SIGNED_CMR, BILL_OF_LADING, AIRFREIGHT_INVOICE, CARRIER_INVOICE})
#: Art. 45a(3)(b): insurance, bank, public authority and warehouse keeper documents.
GROUP_B_KINDS: Final = frozenset(
    {
        TRANSPORT_INSURANCE,
        TRANSPORT_PAYMENT_BANK_DOCUMENT,
        AUTHORITY_ARRIVAL_CONFIRMATION,
        WAREHOUSE_RECEIPT,
    }
)
#: Supporting only: kept and shown, never counted (see `TRACKING_RECORD`).
SUPPORTING_KINDS: Final = frozenset({TRACKING_RECORD})
PROOF_KINDS: Final = GROUP_A_KINDS | GROUP_B_KINDS | SUPPORTING_KINDS
#: The presumption (art. 45a(1)): two Group A documents from two independent parties, or one
#: Group A and one Group B document from independent parties. Two Group B documents never do.
TRANSPORT_DOCUMENTS: Final = GROUP_A_KINDS

# --- issuing parties ---------------------------------------------------------------------------

ISSUER_CARRIER: Final = "carrier"
ISSUER_FREIGHT_FORWARDER: Final = "freight_forwarder"
ISSUER_INSURER: Final = "insurer"
ISSUER_BANK: Final = "bank"
ISSUER_PUBLIC_AUTHORITY: Final = "public_authority"
ISSUER_WAREHOUSE_KEEPER: Final = "warehouse_keeper"
ISSUER_OTHER: Final = "other"
ISSUER_VENDOR: Final = "vendor"
ISSUER_BUYER: Final = "buyer"
ISSUER_KINDS: Final = frozenset(
    {
        ISSUER_CARRIER,
        ISSUER_FREIGHT_FORWARDER,
        ISSUER_INSURER,
        ISSUER_BANK,
        ISSUER_PUBLIC_AUTHORITY,
        ISSUER_WAREHOUSE_KEEPER,
        ISSUER_OTHER,
        ISSUER_VENDOR,
        ISSUER_BUYER,
    }
)
#: Art. 45a(1): the proofs come from parties independent of the vendor and of the buyer.
NOT_INDEPENDENT: Final = frozenset({ISSUER_VENDOR, ISSUER_BUYER})

# --- statuses (spec 07, vendor-visible) --------------------------------------------------------

PROOF_MISSING: Final = "proof_missing"
PROOF_PARTIAL: Final = "proof_partial"
PROOF_COMPLETE: Final = "proof_complete"
DECLARATION_PENDING: Final = "declaration_pending"
DECLARATION_OVERDUE: Final = "declaration_overdue"
DECLARATION_RECEIVED: Final = "declaration_received"  # only in `declaration_status`

# --- what is missing, what contradicts ----------------------------------------------------------

MISSING_TWO_INDEPENDENT_PARTIES: Final = "two_independent_parties"
MISSING_TRANSPORT_DOCUMENT: Final = "transport_document"
MISSING_BUYER_DECLARATION: Final = "buyer_declaration"

FIELD_DESTINATION: Final = "destination_country"
FIELD_DISPATCH_DATE: Final = "dispatched_on"
FIELD_RECEIPT_DATE: Final = "goods_received_on"

_COUNTRY = re.compile(r"[A-Z]{2}")
_SPACES = re.compile(r"\s+")


def _check_country(value: str, what: str) -> None:
    if not _COUNTRY.fullmatch(value):
        raise ValueError(f"{what}: country must be an ISO 3166 alpha-2 code, got {value!r}")


def party_key(issuer_id: str) -> str:
    """The identity used to tell parties apart: trimmed, single-spaced, case-folded."""
    return _SPACES.sub(" ", issuer_id.strip()).casefold()


@dataclass(frozen=True)
class DispatchFacts:
    """The vendor order's side: who arranged the transport, from where, to where, and when the
    package was marked shipped (None while it has not been)."""

    arrangement: str
    departure_country: str
    destination_country: str
    dispatched_on: dt.date | None

    def __post_init__(self) -> None:
        if self.arrangement not in ARRANGEMENTS:
            raise ValueError(f"unknown transport arrangement {self.arrangement!r}")
        _check_country(self.departure_country, "departure")
        _check_country(self.destination_country, "destination")
        if self.departure_country == self.destination_country:
            raise ValueError("an intra-EU supply goes to another member state than the departure")


@dataclass(frozen=True)
class DispatchProof:
    """One document and the facts read from it. `issuer_id` names the issuing party (its VAT
    number or legal name); two proofs with the same `issuer_id` come from the same party."""

    kind: str
    issuer_kind: str
    issuer_id: str
    destination_country: str
    dispatched_on: dt.date | None = None

    def __post_init__(self) -> None:
        if self.kind not in PROOF_KINDS:
            raise ValueError(f"unknown proof kind {self.kind!r}")
        if self.issuer_kind not in ISSUER_KINDS:
            raise ValueError(f"unknown issuer kind {self.issuer_kind!r}")
        if not party_key(self.issuer_id):
            raise ValueError("a proof needs an identified issuer")
        _check_country(self.destination_country, "proof destination")


@dataclass(frozen=True)
class ReceiptDeclaration:
    """The buyer's written receipt declaration (buyer-arranged transport only)."""

    received_on: dt.date  # when the vendor (through the platform) got it
    goods_received_on: dt.date
    destination_country: str

    def __post_init__(self) -> None:
        _check_country(self.destination_country, "declaration destination")


@dataclass(frozen=True)
class Contradiction:
    """Two facts that disagree. `sources` names them: `order`, `proof:<index>`, `declaration`."""

    field: str
    sources: tuple[str, ...]
    values: tuple[str, ...]


@dataclass(frozen=True)
class ProofAssessment:
    status: str  # the vendor-visible status
    proof_status: str  # proof_missing | proof_partial | proof_complete
    declaration_status: str | None  # None when the vendor arranged the transport
    declaration_due_on: dt.date | None
    declaration_late: bool
    independent_parties: tuple[str, ...]  # the parties whose proofs count, by party_key
    missing: tuple[str, ...]
    contradictions: tuple[Contradiction, ...]

    @property
    def presumption_met(self) -> bool:
        """True when art. 45a presumes the goods left for another member state."""
        return self.status == PROOF_COMPLETE


def needs_dispatch_proof(line_nature_codes: Iterable[str], *, shipping_nature_code: str) -> bool:
    """A vendor order needs proof when any of its lines, or its shipping, was snapshotted as an
    intra-EU supply (`N3.2`). Domestic, VAT-charged, export and other exempt orders need none."""
    codes = [*line_nature_codes, shipping_nature_code]
    return any(code.strip() == INTRA_EU_NATURE_CODE for code in codes)


def declaration_due_on(dispatched_on: dt.date) -> dt.date:
    """The 10th day of the month following the dispatch (art. 45a(1)(b)(i))."""
    if dispatched_on.month == 12:
        return dt.date(dispatched_on.year + 1, 1, 10)
    return dt.date(dispatched_on.year, dispatched_on.month + 1, 10)


def _proof_contradictions(
    order: DispatchFacts, proofs: Sequence[DispatchProof]
) -> list[Contradiction]:
    found: list[Contradiction] = []
    for i, p in enumerate(proofs):
        if p.destination_country != order.destination_country:
            found.append(
                Contradiction(
                    FIELD_DESTINATION,
                    ("order", f"proof:{i}"),
                    (order.destination_country, p.destination_country),
                )
            )
    dated = [(i, p.dispatched_on) for i, p in enumerate(proofs) if p.dispatched_on is not None]
    for (i, first), (j, second) in ((dated[0], other) for other in dated[1:]):
        if first != second:
            found.append(
                Contradiction(
                    FIELD_DISPATCH_DATE,
                    (f"proof:{i}", f"proof:{j}"),
                    (first.isoformat(), second.isoformat()),
                )
            )
    return found


def _declaration_contradictions(
    order: DispatchFacts, proofs: Sequence[DispatchProof], declaration: ReceiptDeclaration
) -> list[Contradiction]:
    found: list[Contradiction] = []
    if declaration.destination_country != order.destination_country:
        found.append(
            Contradiction(
                FIELD_DESTINATION,
                ("order", "declaration"),
                (order.destination_country, declaration.destination_country),
            )
        )
    shipped = [("order", order.dispatched_on)] + [
        (f"proof:{i}", p.dispatched_on) for i, p in enumerate(proofs)
    ]
    for source, on in shipped:
        if on is not None and declaration.goods_received_on < on:
            found.append(
                Contradiction(
                    FIELD_RECEIPT_DATE,
                    (source, "declaration"),
                    (on.isoformat(), declaration.goods_received_on.isoformat()),
                )
            )
            break
    return found


def _proof_status(proofs: Sequence[DispatchProof]) -> tuple[str, tuple[str, ...], list[str]]:
    """(status, counted parties, missing) for proofs that do not contradict each other.

    Only Group A and Group B documents count; tracking records are supporting only."""
    kinds_by_party: dict[str, set[str]] = {}
    for p in proofs:
        if p.issuer_kind in NOT_INDEPENDENT or p.kind in SUPPORTING_KINDS:
            continue
        kinds_by_party.setdefault(party_key(p.issuer_id), set()).add(p.kind)
    parties = tuple(kinds_by_party)
    missing: list[str] = []
    if len(parties) < 2:
        missing.append(MISSING_TWO_INDEPENDENT_PARTIES)
    if not any(kinds & TRANSPORT_DOCUMENTS for kinds in kinds_by_party.values()):
        missing.append(MISSING_TRANSPORT_DOCUMENT)
    if not parties:
        return PROOF_MISSING, parties, missing
    return (PROOF_PARTIAL if missing else PROOF_COMPLETE), parties, missing


def assess_dispatch_proof(
    order: DispatchFacts,
    proofs: Sequence[DispatchProof],
    *,
    declaration: ReceiptDeclaration | None,
    today: dt.date,
) -> ProofAssessment:
    """The art. 45a status of one reverse-charge vendor order.

    Any contradiction among the proofs (or with the order's destination) voids them all: the
    status is `proof_missing` until the vendor removes or corrects the wrong document. When the
    buyer arranged the transport, an overdue declaration shows first; otherwise incomplete proofs
    show first, then a pending declaration.
    """
    contradictions = _proof_contradictions(order, proofs)
    if contradictions:
        proof_status = PROOF_MISSING
        parties: tuple[str, ...] = ()
        missing = [MISSING_TWO_INDEPENDENT_PARTIES, MISSING_TRANSPORT_DOCUMENT]
    else:
        proof_status, parties, missing = _proof_status(proofs)

    declaration_status: str | None = None
    due_on: dt.date | None = None
    late = False
    if order.arrangement == BUYER_ARRANGED:
        due_on = declaration_due_on(order.dispatched_on) if order.dispatched_on else None
        found = _declaration_contradictions(order, proofs, declaration) if declaration else []
        contradictions.extend(found)
        if declaration is not None and not found:
            declaration_status = DECLARATION_RECEIVED
            # Not peremptory (Explanatory Notes on the 2020 quick fixes, 5.3.5): a late declaration
            # still counts; it is only flagged.
            late = due_on is not None and declaration.received_on > due_on
        else:
            overdue = due_on is not None and today > due_on
            declaration_status = DECLARATION_OVERDUE if overdue else DECLARATION_PENDING
            missing.append(MISSING_BUYER_DECLARATION)

    if declaration_status == DECLARATION_OVERDUE:
        status = DECLARATION_OVERDUE
    elif proof_status != PROOF_COMPLETE:
        status = proof_status
    elif declaration_status == DECLARATION_PENDING:
        status = DECLARATION_PENDING
    else:
        status = PROOF_COMPLETE

    return ProofAssessment(
        status=status,
        proof_status=proof_status,
        declaration_status=declaration_status,
        declaration_due_on=due_on,
        declaration_late=late,
        independent_parties=parties,
        missing=tuple(missing),
        contradictions=tuple(contradictions),
    )
