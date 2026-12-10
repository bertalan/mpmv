"""CMP.12: the records of facilitated supplies (VAT directive art. 242a, Reg. 282/2011 art. 54c(2))
are rows built from what the order recorded, never recomputed."""

import csv
import datetime as dt
import io
from decimal import Decimal
from typing import Any

from apps.compliance import supply_records_engine as engine

PLATFORM = engine.Platform(name="Platform Srl", country="AT", vat_number="ATU00000001")
SUPPLIER = engine.Supplier(
    name="Vendor A Srl",
    trading_name="Vendor A",
    postal_address="Via Example 1, 00100 Rome RM, IT",
    electronic_address="shop@example.com",
    vat_number="IT00000000001",
    tax_number="IT00000000001",
    country="IT",
    bank_account="",
    contact_source=engine.CONTACT_FROM_ORDER,
)
PAID_ON = dt.date(2027, 3, 15)


def portion(
    net: str, tax: str, rate: str, *, on: dt.date = PAID_ON, nature: str | None = None
) -> dict[str, Any]:
    return {
        "net": net,
        "tax": tax,
        "rate": rate,
        "reason": "domestic",
        "tax_on": on.isoformat(),
        "country_of_taxation": None if nature else "IT",
        "legal_note_key": None,
        "nature_code": nature,
    }


SNAPSHOT: dict[str, Any] = {
    "lines": [
        {
            "line_key": "k1",
            "sku": "S1",
            "title": "Brake pads",
            "variant_label": "Front",
            "unit_price_net": "10.00",
            "quantity": 2,
            "discount_net": "0.00",
            "portions": [portion("20.00", "4.40", "22")],
        },
        {
            "line_key": "k2",
            "sku": "S2",
            "title": "=HYPERLINK(1)",
            "unit_price_net": "5.00",
            "quantity": 1,
            "discount_net": "0.00",
            "portions": [portion("5.00", "0.00", "0", nature="N3.2")],
        },
    ],
    "shipping": {
        "net": "8.00",
        "label": "Courier",
        "portions": [portion("6.00", "1.32", "22"), portion("2.00", "0.00", "0", nature="N3.2")],
    },
    "commission": {},
    "destination_country": "DE",
}


def supply(**overrides: object) -> engine.Supply:
    fields: dict[str, object] = {
        "platform": PLATFORM,
        "supplier": SUPPLIER,
        "order_number": "2027-000042",
        "package_ref": "pkg-1",
        "version": 1,
        "state": "completed",
        "snapshot": SNAPSHOT,
        "dispatch_country": "IT",
        "arrival_postcode": "10115",
        "arrival_city": "Berlin",
        "shipped_at": dt.datetime(2027, 3, 16, 9, 0, tzinfo=dt.UTC),
    }
    fields.update(overrides)
    return engine.Supply(**fields)  # type: ignore[arg-type]


def test_every_article_54c2_item_has_a_column() -> None:
    assert set(engine.ARTICLE_54C2) == {
        "supplier name",
        "supplier postal address",
        "supplier electronic address or website",
        "supplier VAT or national tax number",
        "supplier bank account",
        "description of the goods",
        "value",
        "place of dispatch",
        "place of arrival",
        "time of supply",
        "order number",
    }
    for columns in engine.ARTICLE_54C2.values():
        assert set(columns) <= set(engine.COLUMNS)


def test_one_row_per_recorded_portion_with_the_recorded_amounts() -> None:
    rows = engine.rows([supply()])

    assert [(r["line_kind"], r["value_net"], r["vat"], r["vat_rate"]) for r in rows] == [
        ("goods", "20.00", "4.40", "22"),
        ("goods", "5.00", "0.00", "0"),
        ("shipping", "6.00", "1.32", "22"),
        ("shipping", "2.00", "0.00", "0"),
    ]
    assert [r["value_gross"] for r in rows] == ["24.40", "5.00", "7.32", "2.00"]
    assert sum(Decimal(r["value_gross"]) for r in rows) == Decimal("38.72")
    assert rows[1]["vat_nature_code"] == "N3.2"


def test_a_row_holds_the_supplier_the_platform_and_the_places() -> None:
    first = engine.rows([supply()])[0]

    assert first["description"] == "Brake pads - Front"
    assert first["quantity"] == "2"
    assert first["sku"] == "S1"
    assert first["order_number"] == "2027-000042"
    assert first["time_of_supply"] == "2027-03-15"
    assert first["shipped_at"] == "2027-03-16T09:00:00+00:00"
    assert (first["dispatch_country"], first["arrival_country"]) == ("IT", "DE")
    assert (first["arrival_postcode"], first["arrival_city"]) == ("10115", "Berlin")
    assert first["supplier_name"] == "Vendor A Srl"
    assert first["supplier_electronic_address"] == "shop@example.com"
    assert first["supplier_bank_account"] == ""
    assert first["supplier_contact_source"] == "order"
    assert first["platform_vat_number"] == "ATU00000001"
    assert first["currency"] == "EUR"


def test_a_shipping_row_is_described_by_its_method() -> None:
    rows = engine.rows([supply()])

    assert rows[2]["description"] == "Shipping: Courier"
    assert rows[2]["quantity"] == "1"


def test_an_amended_portion_keeps_its_own_tax_date() -> None:
    later = dt.date(2027, 4, 2)
    amended = {**SNAPSHOT["lines"][0], "portions": [portion("20.00", "4.40", "22", on=later)]}
    snapshot = {**SNAPSHOT, "lines": [amended]}

    [goods, *_] = engine.rows([supply(snapshot=snapshot, version=2)])

    assert goods["time_of_supply"] == "2027-04-02"
    assert goods["package_version"] == "2"


def test_the_csv_has_the_header_and_formula_safe_text() -> None:
    text = engine.to_csv(engine.rows([supply()]))

    reader = list(csv.reader(io.StringIO(text)))
    assert tuple(reader[0]) == engine.COLUMNS
    assert len(reader) == 5
    description = reader[2][engine.COLUMNS.index("description")]
    assert description == "'=HYPERLINK(1)"
    assert reader[2][engine.COLUMNS.index("value_net")] == "5.00"


def test_the_csv_keeps_numbers_as_numbers_and_guards_only_text() -> None:
    refund = {
        **SNAPSHOT,
        "lines": [
            {
                **SNAPSHOT["lines"][0],
                "title": "-cmd",
                "portions": [portion("-5.00", "-1.10", "22")],
            }
        ],
        "shipping": {"net": "0.00", "portions": []},
    }
    text = engine.to_csv(engine.rows([supply(snapshot=refund)]))
    [header, goods] = list(csv.reader(io.StringIO(text)))

    cell = dict(zip(header, goods, strict=True))
    assert (cell["value_net"], cell["vat"], cell["value_gross"]) == ("-5.00", "-1.10", "-6.10")
    assert (cell["vat_rate"], cell["quantity"], cell["package_version"]) == ("22", "2", "1")
    assert cell["description"] == "'-cmd - Front"
    assert set(engine.COLUMNS) >= engine.NUMERIC_COLUMNS


def test_amounts_are_rounded_half_up_to_the_cent() -> None:
    half = {
        **SNAPSHOT,
        "lines": [{**SNAPSHOT["lines"][0], "portions": [portion("0.125", "0.025", "20")]}],
        "shipping": {"net": "0.00", "portions": []},
    }
    [goods] = engine.rows([supply(snapshot=half)])

    assert (goods["value_net"], goods["vat"], goods["value_gross"]) == ("0.13", "0.03", "0.15")


def test_no_supply_gives_a_header_only_csv() -> None:
    assert engine.to_csv([]).strip() == ",".join(engine.COLUMNS)
