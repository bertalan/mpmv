"""Records of facilitated supplies (CMP.12; pure, no ORM, no I/O).

Article 242a of directive 2006/112/EC and article 54c(2) of implementing regulation (EU)
282/2011: a platform that facilitates supplies keeps, for 10 years, the supplier's name, postal
and electronic address, VAT or tax number and bank account (if available), and for each supply the
description of the goods, their value, the places of dispatch and arrival, the time of supply and
the order number. This is a record, not bookkeeping.

Every row comes from what the order recorded: the current version of the vendor order (ORD.20,
v1 is the placed order), one row per taxed portion of a line or of the shipping. Amounts, rates,
nature codes and tax dates are copied, never recomputed. The time of supply is the portion's
recorded tax date (`tax_on`: the payment date for v1, joint tax and legal opinion 2026-11-16).
"""

import csv
import datetime as dt
import io
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from apps.core.money import CURRENCY, round_line
from apps.ledger.engine import csv_safe
from apps.orders.amendment_engine import VersionPortion, VersionSnapshot

GOODS: Final = "goods"
SHIPPING: Final = "shipping"

COLUMNS: Final = (
    "platform_name",
    "platform_country",
    "platform_vat_number",
    "supplier_name",
    "supplier_trading_name",
    "supplier_postal_address",
    "supplier_electronic_address",
    "supplier_vat_number",
    "supplier_tax_number",
    "supplier_country",
    "supplier_bank_account",
    "supplier_contact_source",
    "order_number",
    "package_ref",
    "package_version",
    "package_state",
    "line_kind",
    "sku",
    "description",
    "quantity",
    "currency",
    "value_net",
    "vat_rate",
    "vat",
    "value_gross",
    "vat_nature_code",
    "time_of_supply",
    "shipped_at",
    "dispatch_country",
    "arrival_country",
    "arrival_postcode",
    "arrival_city",
)
# Numbers stay numbers in the CSV: written by this module from Decimals and ints, never through
# `csv_safe`, which would turn a negative amount such as -5.00 into the text '-5.00.
NUMERIC_COLUMNS: Final = frozenset(
    {"package_version", "quantity", "value_net", "vat_rate", "vat", "value_gross"}
)

# Article 54c(2) item -> the columns that hold it (a test checks every item has its columns).
ARTICLE_54C2: Final[Mapping[str, tuple[str, ...]]] = {
    "supplier name": ("supplier_name", "supplier_trading_name"),
    "supplier postal address": ("supplier_postal_address",),
    "supplier electronic address or website": ("supplier_electronic_address",),
    "supplier VAT or national tax number": ("supplier_vat_number", "supplier_tax_number"),
    "supplier bank account": ("supplier_bank_account",),
    "description of the goods": ("description", "quantity"),
    "value": ("currency", "value_net", "vat_rate", "vat", "value_gross"),
    "place of dispatch": ("dispatch_country",),
    "place of arrival": ("arrival_country", "arrival_postcode", "arrival_city"),
    "time of supply": ("time_of_supply",),
    "order number": ("order_number",),
}


@dataclass(frozen=True)
class Platform:
    """The facilitating platform, from `current_operator()`."""

    name: str
    country: str
    vat_number: str


# Where the supplier's postal and electronic address of a row come from: frozen in the order
# (`vendor_snapshot`, orders built since CMP.12 2a); frozen when a legacy order was imported (the
# VEN.12 profile of the import day, not of the order day); or the VEN.12 profile at export time
# for an older order, whose snapshot is never rewritten. An anonymised order has none: its
# retention is over, the anonymisation dropped the frozen contact, and today's profile would be a
# different (and unretained) record, so the two cells are empty and say so, and so are the tax
# code and the bank account, which are only ever read live.
CONTACT_FROM_ORDER: Final = "order"
CONTACT_FROM_IMPORT: Final = "vendor_profile_at_import"
CONTACT_FROM_PROFILE: Final = "vendor_profile_at_export"
CONTACT_ERASED: Final = "erased_at_anonymisation"


@dataclass(frozen=True)
class Supplier:
    """The vendor: name, VAT number, country, registered office and e-mail from the order
    snapshot (`contact_source` says when an older order lacks the last two); the tax code and the
    bank account from VEN.12, never copied into the order (SEC.3)."""

    name: str
    trading_name: str
    postal_address: str
    electronic_address: str
    vat_number: str
    tax_number: str
    country: str
    bank_account: str
    contact_source: str


@dataclass(frozen=True)
class Supply:
    """One paid vendor order, in its current version."""

    platform: Platform
    supplier: Supplier
    order_number: str
    package_ref: str
    version: int
    state: str
    snapshot: Mapping[str, Any]
    dispatch_country: str
    arrival_postcode: str
    arrival_city: str
    shipped_at: dt.datetime | None


def _row(
    supply: Supply, snapshot: VersionSnapshot, kind: str, portion: VersionPortion, **item: str
) -> dict[str, str]:
    platform, supplier = supply.platform, supply.supplier
    return {
        "platform_name": platform.name,
        "platform_country": platform.country,
        "platform_vat_number": platform.vat_number,
        "supplier_name": supplier.name,
        "supplier_trading_name": supplier.trading_name,
        "supplier_postal_address": supplier.postal_address,
        "supplier_electronic_address": supplier.electronic_address,
        "supplier_vat_number": supplier.vat_number,
        "supplier_tax_number": supplier.tax_number,
        "supplier_country": supplier.country,
        "supplier_bank_account": supplier.bank_account,
        "supplier_contact_source": supplier.contact_source,
        "order_number": supply.order_number,
        "package_ref": supply.package_ref,
        "package_version": str(supply.version),
        "package_state": supply.state,
        "line_kind": kind,
        "sku": item.get("sku", ""),
        "description": item["description"],
        "quantity": item["quantity"],
        "currency": CURRENCY,
        "value_net": str(round_line(portion.net)),
        "vat_rate": f"{portion.rate.normalize():f}",
        "vat": str(round_line(portion.tax)),
        "value_gross": str(round_line(portion.net + portion.tax)),
        "vat_nature_code": portion.nature_code or "",
        "time_of_supply": portion.tax_on.isoformat(),
        "shipped_at": supply.shipped_at.isoformat() if supply.shipped_at else "",
        "dispatch_country": supply.dispatch_country,
        "arrival_country": snapshot.destination_country,
        "arrival_postcode": supply.arrival_postcode,
        "arrival_city": supply.arrival_city,
    }


def supply_rows(supply: Supply) -> list[dict[str, str]]:
    """The rows of one vendor order: each goods portion, then each shipping portion."""
    snapshot = VersionSnapshot.from_json(supply.snapshot)
    records: list[dict[str, str]] = []
    for line in snapshot.lines:
        description = f"{line.title} - {line.variant_label}" if line.variant_label else line.title
        records.extend(
            _row(
                supply,
                snapshot,
                GOODS,
                portion,
                sku=line.sku,
                description=description,
                quantity=str(line.quantity),
            )
            for portion in line.portions
        )
    shipping = f"Shipping: {snapshot.shipping.label}" if snapshot.shipping.label else "Shipping"
    records.extend(
        _row(supply, snapshot, SHIPPING, portion, description=shipping, quantity="1")
        for portion in snapshot.shipping.portions
    )
    return records


def rows(supplies: Iterable[Supply]) -> list[dict[str, str]]:
    return [row for supply in supplies for row in supply_rows(supply)]


def to_csv(records: Iterable[Mapping[str, str]]) -> str:
    """The rows as CSV, header first; every text cell is formula-safe (SEC.5), the numeric ones
    are written as they are."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(COLUMNS)
    for record in records:
        writer.writerow(
            [
                record[column] if column in NUMERIC_COLUMNS else csv_safe(record[column])
                for column in COLUMNS
            ]
        )
    return buffer.getvalue()
