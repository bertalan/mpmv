"""Tax simulator of API v1 (TAX.9, spec 02 API v1 table): `POST /api/v1/tax/simulate`.

A thin adapter: `apps.cart.tax_simulation` turns product and variant ids into lines and
`apps.tax.simulator.simulate_cart_tax` gives the VAT the checkout would charge. Platform keys
only: the scope `tax:simulate` is not vendor-grantable, so a vendor key is refused (403). A
simulation changes nothing; `dry_run` is declared because API v1 requires it on every POST, and
it has no effect. Invalid input is a 422 problem naming the fields.
"""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Annotated, Literal

from django.core.exceptions import ValidationError
from django.http import HttpRequest
from ninja import Body, Router, Schema
from pydantic import ConfigDict, Field

from apps.cart.tax_simulation import Item, simulation_lines
from apps.tax import engine as tax_engine
from apps.tax import simulator
from apps.vendors.models import Vendor

from .mutations import DryRun
from .security import ApiKey

router = Router(tags=["tax"])

SIMULATE = "tax:simulate"
MAX_LINES = 100
MAX_QUANTITY = 999  # the cart's maximum


class LineIn(Schema):
    model_config = ConfigDict(extra="forbid")

    product: uuid.UUID = Field(description="Product public id.")
    variant: uuid.UUID | None = Field(default=None, description="Variant public id, if any.")
    quantity: int = Field(ge=1, le=MAX_QUANTITY)


class ShippingIn(Schema):
    model_config = ConfigDict(extra="forbid")

    vendor: uuid.UUID = Field(description="Vendor public id.")
    net: Decimal = Field(ge=0, max_digits=12, decimal_places=2, description="Shipping net.")


class SimulateIn(Schema):
    """A cart, its destination and its buyer. Only a `valid` VAT number status of a business
    buyer gives reverse charge, as at checkout; no VIES call is made."""

    model_config = ConfigDict(extra="forbid")

    lines: list[LineIn] = Field(min_length=1, max_length=MAX_LINES)
    country: str = Field(min_length=2, max_length=2, description="Delivery country (ISO).")
    postcode: str = Field(default="", max_length=16, description="For special VAT territories.")
    customer: Literal["consumer", "business"] = "consumer"
    vat_status: Literal["none", "valid", "invalid", "unavailable"] = "none"
    vat_number: str = Field(default="", max_length=32, description="Without the prefix.")
    vat_country: str = Field(default="", max_length=2, description="Default: `country`.")
    on: dt.date | None = Field(
        default=None, description="Simulate at midday of this business date; default now."
    )
    shipping: list[ShippingIn] = Field(
        default_factory=list, description="Shipping net per vendor; default 0.00 (no VAT)."
    )


class DecisionOut(Schema):
    rate: Decimal
    reason: str
    nature_code: str | None
    country_of_taxation: str | None
    legal_note_key: str | None
    intrastat_country: str | None


class LineOut(Schema):
    product: str
    variant: str | None
    quantity: int
    unit_price_net: Decimal
    net: Decimal
    tax: Decimal
    decision: DecisionOut


class PortionOut(Schema):
    net: Decimal
    tax: Decimal
    decision: DecisionOut


class PackageOut(Schema):
    vendor: uuid.UUID
    blocked: bool
    code: str = Field(description="`tax_blocked` when VAT cannot be calculated, else empty.")
    message: str
    lines: list[LineOut]
    shipping_net: Decimal
    shipping: list[PortionOut]
    tax_total: Decimal


class SimulationOut(Schema):
    at: dt.datetime
    customer_tax_status: Literal["b2b", "b2c"]
    packages: list[PackageOut]


def _decision(d: tax_engine.TaxDecision) -> DecisionOut:
    return DecisionOut(
        rate=d.rate,
        reason=d.reason,
        nature_code=d.nature_code,
        country_of_taxation=d.country_of_taxation,
        legal_note_key=d.legal_note_key,
        intrastat_country=d.intrastat_country,
    )


def _package(p: simulator.SimulatedPackage) -> PackageOut:
    return PackageOut(
        vendor=p.vendor.public_id,
        blocked=bool(p.block),
        code=p.block,
        message=p.message,
        lines=[
            LineOut(
                product=s.line.product,
                variant=s.line.variant or None,
                quantity=s.line.quantity,
                unit_price_net=s.line.unit_price_net,
                net=s.net,
                tax=s.tax,
                decision=_decision(s.decision),
            )
            for s in p.lines
        ],
        shipping_net=p.shipping_net,
        shipping=[
            PortionOut(net=s.net, tax=s.tax, decision=_decision(s.decision))
            for s in p.shipping_portions
        ],
        tax_total=p.tax_total,
    )


def _shipping(rows: list[ShippingIn]) -> dict[int, Decimal]:
    vendors = Vendor.objects.in_bulk({row.vendor for row in rows}, field_name="public_id")
    unknown = [str(row.vendor) for row in rows if row.vendor not in vendors]
    if unknown:
        raise ValidationError({"shipping": f"No vendor with id {', '.join(unknown)}."})
    return {vendors[row.vendor].pk: row.net for row in rows}


@router.post(
    "/simulate",
    response=SimulationOut,
    auth=ApiKey(SIMULATE),
    summary="Simulate the VAT of a cart",
    url_name="tax_simulate",
)
def simulate(
    request: HttpRequest,
    payload: Annotated[SimulateIn, Body()],
    dry_run: DryRun = False,
) -> SimulationOut:
    """The VAT the checkout would charge for the cart: per vendor package, each line's rate,
    reason, nature code and VAT, and the shipping VAT split across the goods' rates. A package
    the tax engine refuses is `blocked` with the checkout's message. Changes nothing."""
    lines = simulation_lines(
        [Item(product=i.product, quantity=i.quantity, variant=i.variant) for i in payload.lines]
    )
    result = simulator.simulate_cart_tax(
        lines,
        simulator.Buyer(
            country=payload.country,
            postcode=payload.postcode,
            customer=payload.customer,
            vat_status=payload.vat_status,
            vat_number=payload.vat_number,
            vat_country=payload.vat_country,
        ),
        shipping=_shipping(payload.shipping),
        on=payload.on,
    )
    return SimulationOut(
        at=result.at,
        customer_tax_status=result.customer_tax_status,
        packages=[_package(p) for p in result.packages],
    )
