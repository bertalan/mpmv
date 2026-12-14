"""ORD.13 slice 1: the art. 45a dispatch-proof rules (owner decision D-28), pure, no database.

Cases from the ORD.13 "Done when" in spec 07 and the §Proof of intra-EU dispatch text.
"""

import datetime as dt

import pytest

from apps.orders import dispatch_proof_engine as dpe

SHIPPED = dt.date(2027, 3, 18)
DUE = dt.date(2027, 4, 10)


def facts(arrangement: str = dpe.VENDOR_ARRANGED, **kw: object) -> dpe.DispatchFacts:
    values: dict[str, object] = {
        "arrangement": arrangement,
        "departure_country": "IT",
        "destination_country": "DE",
        "dispatched_on": SHIPPED,
    }
    values.update(kw)
    return dpe.DispatchFacts(**values)  # type: ignore[arg-type]


def proof(
    kind: str = dpe.SIGNED_CMR,
    issuer: str = "Carrier One GmbH",
    issuer_kind: str = dpe.ISSUER_CARRIER,
    country: str = "DE",
    on: dt.date | None = SHIPPED,
) -> dpe.DispatchProof:
    return dpe.DispatchProof(
        kind=kind,
        issuer_kind=issuer_kind,
        issuer_id=issuer,
        destination_country=country,
        dispatched_on=on,
    )


CMR = proof()
INSURANCE = proof(dpe.TRANSPORT_INSURANCE, "Insurer Two SpA", dpe.ISSUER_INSURER)
TODAY = dt.date(2027, 3, 25)


def assess(
    proofs: list[dpe.DispatchProof],
    *,
    order: dpe.DispatchFacts | None = None,
    declaration: dpe.ReceiptDeclaration | None = None,
    today: dt.date = TODAY,
) -> dpe.ProofAssessment:
    return dpe.assess_dispatch_proof(order or facts(), proofs, declaration=declaration, today=today)


# --- does the vendor order need proof at all --------------------------------------------------


def test_a_reverse_charge_vendor_order_needs_proof() -> None:
    assert dpe.needs_dispatch_proof(["N3.2", "N3.2"], shipping_nature_code="N3.2")


@pytest.mark.parametrize(
    ("lines", "shipping"),
    [
        (["", ""], ""),  # domestic or VAT-charged: no nature code
        (["N3.1"], "N3.1"),  # export
        (["N2.2"], ""),  # flat-rate vendor
        ([], ""),
    ],
)
def test_a_domestic_or_vat_charged_order_needs_none(lines: list[str], shipping: str) -> None:
    assert not dpe.needs_dispatch_proof(lines, shipping_nature_code=shipping)


def test_one_reverse_charge_line_is_enough_to_need_proof() -> None:
    assert dpe.needs_dispatch_proof(["", " N3.2 "], shipping_nature_code="")


# --- proof status -----------------------------------------------------------------------------


def test_no_proof_is_proof_missing() -> None:
    result = assess([])
    assert result.status == dpe.PROOF_MISSING
    assert not result.presumption_met
    assert dpe.MISSING_TWO_INDEPENDENT_PARTIES in result.missing
    assert dpe.MISSING_TRANSPORT_DOCUMENT in result.missing


def test_one_proof_is_proof_partial() -> None:
    result = assess([CMR])
    assert result.status == dpe.PROOF_PARTIAL
    assert result.missing == (dpe.MISSING_TWO_INDEPENDENT_PARTIES,)
    assert not result.presumption_met


def test_two_proofs_from_the_same_party_count_as_one() -> None:
    invoice = proof(dpe.CARRIER_INVOICE, issuer=" carrier one gmbh ")
    result = assess([CMR, invoice])
    assert result.status == dpe.PROOF_PARTIAL
    assert result.independent_parties == ("carrier one gmbh",)


def test_two_independent_consistent_proofs_are_complete() -> None:
    result = assess([CMR, INSURANCE])
    assert result.status == dpe.PROOF_COMPLETE
    assert result.proof_status == dpe.PROOF_COMPLETE
    assert result.presumption_met
    assert result.missing == ()
    assert result.contradictions == ()
    assert result.declaration_status is None


def test_two_transport_documents_from_two_carriers_are_complete() -> None:
    invoice = proof(dpe.CARRIER_INVOICE, issuer="Carrier Two Sarl")
    assert assess([CMR, invoice]).status == dpe.PROOF_COMPLETE


def test_two_group_b_proofs_without_a_transport_document_are_partial() -> None:
    bank = proof(dpe.TRANSPORT_PAYMENT_BANK_DOCUMENT, "Bank Three SA", dpe.ISSUER_BANK)
    result = assess([INSURANCE, bank])
    assert result.status == dpe.PROOF_PARTIAL
    assert result.missing == (dpe.MISSING_TRANSPORT_DOCUMENT,)
    assert not result.presumption_met


@pytest.mark.parametrize("kind", sorted(dpe.GROUP_A_KINDS), ids=lambda kind: f"group_a_{kind}")
def test_every_group_a_kind_with_another_party_group_a_is_complete(kind: str) -> None:
    first = proof(kind, "Party One")
    second = proof(dpe.SIGNED_CMR, "Party Two")
    assert assess([first, second]).status == dpe.PROOF_COMPLETE


@pytest.mark.parametrize(
    ("kind", "issuer_kind"),
    [
        (dpe.TRANSPORT_INSURANCE, dpe.ISSUER_INSURER),
        (dpe.TRANSPORT_PAYMENT_BANK_DOCUMENT, dpe.ISSUER_BANK),
        (dpe.AUTHORITY_ARRIVAL_CONFIRMATION, dpe.ISSUER_PUBLIC_AUTHORITY),
        (dpe.WAREHOUSE_RECEIPT, dpe.ISSUER_WAREHOUSE_KEEPER),
    ],
)
def test_a_group_a_and_a_group_b_proof_from_independent_parties_are_complete(
    kind: str, issuer_kind: str
) -> None:
    result = assess([CMR, proof(kind, "Party Two", issuer_kind)])
    assert result.status == dpe.PROOF_COMPLETE
    assert result.presumption_met


def test_group_a_and_group_b_from_the_same_party_count_as_one() -> None:
    same = proof(dpe.TRANSPORT_INSURANCE, "Carrier One GmbH", dpe.ISSUER_INSURER)
    assert assess([CMR, same]).status == dpe.PROOF_PARTIAL


def test_two_group_a_documents_from_the_same_party_are_partial() -> None:
    lading = proof(dpe.BILL_OF_LADING, "Carrier One GmbH")
    assert assess([CMR, lading]).status == dpe.PROOF_PARTIAL


def test_tracking_alone_never_gives_the_presumption() -> None:
    tracking = proof(dpe.TRACKING_RECORD, "Carrier One GmbH")
    result = assess([tracking])
    assert result.status == dpe.PROOF_MISSING
    assert not result.presumption_met


def test_tracking_is_supporting_only_and_counts_as_neither_group() -> None:
    tracking = proof(dpe.TRACKING_RECORD, "Carrier Two Sarl")
    with_a = assess([CMR, tracking])  # a Group A plus tracking: not two proofs
    assert with_a.status == dpe.PROOF_PARTIAL
    assert with_a.independent_parties == ("carrier one gmbh",)
    with_b = assess([INSURANCE, tracking])  # a Group B plus tracking: no Group A either
    assert with_b.status == dpe.PROOF_PARTIAL
    assert with_b.missing == (
        dpe.MISSING_TWO_INDEPENDENT_PARTIES,
        dpe.MISSING_TRANSPORT_DOCUMENT,
    )


def test_tracking_does_not_help_a_complete_set_nor_hurt_it() -> None:
    tracking = proof(dpe.TRACKING_RECORD, "Carrier Three Ltd")
    assert assess([CMR, INSURANCE, tracking]).status == dpe.PROOF_COMPLETE


@pytest.mark.parametrize("issuer_kind", [dpe.ISSUER_VENDOR, dpe.ISSUER_BUYER])
def test_a_proof_issued_by_the_vendor_or_the_buyer_is_not_independent(issuer_kind: str) -> None:
    own = proof(dpe.CARRIER_INVOICE, issuer="Some party", issuer_kind=issuer_kind)
    result = assess([CMR, own])
    assert result.status == dpe.PROOF_PARTIAL
    assert result.independent_parties == ("carrier one gmbh",)


def test_only_non_independent_proofs_are_missing() -> None:
    own = proof(dpe.CARRIER_INVOICE, issuer="The vendor", issuer_kind=dpe.ISSUER_VENDOR)
    assert assess([own]).status == dpe.PROOF_MISSING


# --- contradictions ---------------------------------------------------------------------------


def test_two_proofs_disagreeing_on_destination_count_as_none() -> None:
    other = proof(dpe.TRANSPORT_INSURANCE, "Insurer Two SpA", dpe.ISSUER_INSURER, country="AT")
    result = assess([CMR, other])
    assert result.status == dpe.PROOF_MISSING
    assert not result.presumption_met
    assert [c.field for c in result.contradictions] == [dpe.FIELD_DESTINATION]


def test_two_proofs_disagreeing_on_the_dispatch_date_count_as_none() -> None:
    other = proof(
        dpe.TRANSPORT_INSURANCE,
        "Insurer Two SpA",
        dpe.ISSUER_INSURER,
        on=dt.date(2027, 3, 20),
    )
    result = assess([CMR, other])
    assert result.status == dpe.PROOF_MISSING
    assert [c.field for c in result.contradictions] == [dpe.FIELD_DISPATCH_DATE]


def test_a_proof_without_a_date_does_not_contradict_a_dated_one() -> None:
    undated = proof(dpe.TRANSPORT_INSURANCE, "Insurer Two SpA", dpe.ISSUER_INSURER, on=None)
    assert assess([CMR, undated]).status == dpe.PROOF_COMPLETE


def test_one_proof_for_another_destination_than_the_order_is_a_contradiction() -> None:
    result = assess([proof(country="FR")])
    assert result.status == dpe.PROOF_MISSING
    assert [c.field for c in result.contradictions] == [dpe.FIELD_DESTINATION]


def test_a_contradicting_proof_voids_otherwise_complete_proofs() -> None:
    wrong = proof(dpe.CARRIER_INVOICE, "Carrier Two Sarl", country="FR")
    result = assess([CMR, INSURANCE, wrong])
    assert result.status == dpe.PROOF_MISSING
    assert result.independent_parties == ()


# --- buyer-arranged transport: the written receipt declaration -------------------------------


def declaration(**kw: object) -> dpe.ReceiptDeclaration:
    values: dict[str, object] = {
        "received_on": dt.date(2027, 4, 2),
        "goods_received_on": dt.date(2027, 3, 21),
        "destination_country": "DE",
    }
    values.update(kw)
    return dpe.ReceiptDeclaration(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("shipped", "due"),
    [
        (dt.date(2027, 3, 18), dt.date(2027, 4, 10)),
        (dt.date(2027, 3, 1), dt.date(2027, 4, 10)),
        (dt.date(2027, 12, 31), dt.date(2028, 1, 10)),
    ],
)
def test_the_declaration_is_due_on_the_10th_of_the_next_month(
    shipped: dt.date, due: dt.date
) -> None:
    assert dpe.declaration_due_on(shipped) == due


def test_buyer_arranged_without_declaration_is_pending() -> None:
    result = assess([CMR, INSURANCE], order=facts(dpe.BUYER_ARRANGED))
    assert result.status == dpe.DECLARATION_PENDING
    assert result.proof_status == dpe.PROOF_COMPLETE
    assert result.declaration_status == dpe.DECLARATION_PENDING
    assert result.declaration_due_on == DUE
    assert result.missing == (dpe.MISSING_BUYER_DECLARATION,)
    assert not result.presumption_met


def test_buyer_arranged_on_the_10th_is_still_pending() -> None:
    result = assess([CMR, INSURANCE], order=facts(dpe.BUYER_ARRANGED), today=DUE)
    assert result.status == dpe.DECLARATION_PENDING


def test_buyer_arranged_after_the_10th_is_overdue() -> None:
    result = assess(
        [CMR, INSURANCE], order=facts(dpe.BUYER_ARRANGED), today=DUE + dt.timedelta(days=1)
    )
    assert result.status == dpe.DECLARATION_OVERDUE
    assert result.declaration_status == dpe.DECLARATION_OVERDUE


def test_an_overdue_declaration_shows_even_with_partial_proof() -> None:
    result = assess([CMR], order=facts(dpe.BUYER_ARRANGED), today=dt.date(2027, 5, 1))
    assert result.status == dpe.DECLARATION_OVERDUE
    assert result.proof_status == dpe.PROOF_PARTIAL


def test_not_yet_dispatched_buyer_arranged_order_has_no_due_date() -> None:
    result = assess([], order=facts(dpe.BUYER_ARRANGED, dispatched_on=None))
    assert result.declaration_due_on is None
    assert result.declaration_status == dpe.DECLARATION_PENDING
    assert result.status == dpe.PROOF_MISSING


def test_buyer_arranged_with_declaration_and_proofs_is_complete() -> None:
    result = assess([CMR, INSURANCE], order=facts(dpe.BUYER_ARRANGED), declaration=declaration())
    assert result.status == dpe.PROOF_COMPLETE
    assert result.declaration_status == dpe.DECLARATION_RECEIVED
    assert result.presumption_met
    assert not result.declaration_late


def test_a_late_declaration_counts_but_is_marked_late() -> None:
    late = declaration(received_on=dt.date(2027, 4, 20))
    result = assess(
        [CMR, INSURANCE],
        order=facts(dpe.BUYER_ARRANGED),
        declaration=late,
        today=dt.date(2027, 4, 21),
    )
    assert result.status == dpe.PROOF_COMPLETE
    assert result.declaration_late


def test_a_declaration_for_another_destination_is_a_contradiction() -> None:
    result = assess(
        [CMR, INSURANCE],
        order=facts(dpe.BUYER_ARRANGED),
        declaration=declaration(destination_country="AT"),
    )
    assert result.declaration_status == dpe.DECLARATION_PENDING
    assert result.status == dpe.DECLARATION_PENDING
    assert [c.field for c in result.contradictions] == [dpe.FIELD_DESTINATION]


def test_a_declaration_of_receipt_before_dispatch_is_a_contradiction() -> None:
    result = assess(
        [CMR, INSURANCE],
        order=facts(dpe.BUYER_ARRANGED),
        declaration=declaration(goods_received_on=dt.date(2027, 3, 10)),
    )
    assert result.declaration_status == dpe.DECLARATION_PENDING
    assert [c.field for c in result.contradictions] == [dpe.FIELD_RECEIPT_DATE]


def test_a_vendor_arranged_order_ignores_a_declaration() -> None:
    result = assess([CMR, INSURANCE], declaration=declaration())
    assert result.declaration_status is None
    assert result.status == dpe.PROOF_COMPLETE


# --- input validation -------------------------------------------------------------------------


def test_an_unknown_proof_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="kind"):
        proof(kind="selfie")


def test_an_unidentified_issuing_party_is_refused() -> None:
    with pytest.raises(ValueError, match="issuer"):
        proof(issuer="  ")


def test_a_bad_country_code_is_refused() -> None:
    with pytest.raises(ValueError, match="country"):
        proof(country="Germany")


def test_an_unknown_arrangement_is_refused() -> None:
    with pytest.raises(ValueError, match="arrangement"):
        facts("platform")


def test_a_destination_in_the_departure_country_is_not_intra_eu() -> None:
    with pytest.raises(ValueError, match="another member state"):
        facts(destination_country="IT")
