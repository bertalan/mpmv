"""TAX.9: the cart tax simulator (spec 05 §5.4; API v1 `/tax/simulate`, spec 02).

Staff try a cart against the tax engine: lines, a destination, a buyer (consumer or business,
with a VAT number status) and optionally a date. The answer is the VAT the checkout would charge,
because it makes the checkout's calls (`apps.orders.checkout._package`): `build_tax_context` per
vendor, `engine.resolve_goods_tax` per line, each line's net and VAT rounded to the cent
(ROUND_HALF_UP) and the shipping VAT through `engine.resolve_shipping_tax` (TAX.17). There is no
tax rule here. A package the engine refuses (no rate, no tax profile, an unsupported territory) is
blocked with the checkout's message. Reads only: no cart, no order, no VIES call, no row.

The tax app never imports the catalog: the caller gives each line's vendor, fiscal category and
unit net price (`apps.cart.tax_simulation` resolves product and variant ids).
"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal

from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.countries import InvalidCountry, normalize_country
from apps.core.money import round_line
from apps.core.services import business_tz
from apps.vendors.models import Vendor

from . import engine
from .models import VatValidation
from .services import build_tax_context, validated_business

CONSUMER: Final = "consumer"
BUSINESS: Final = "business"
CUSTOMERS: Final = (CONSUMER, BUSINESS)
VAT_NONE: Final = "none"
VAT_STATUSES: Final = (VAT_NONE, engine.VAT_VALID, engine.VAT_INVALID, engine.VAT_UNAVAILABLE)
TAX_BLOCKED: Final = "tax_blocked"  # the checkout's block code for the same refusal
_ZERO = Decimal("0.00")


@dataclass(frozen=True)
class SimLine:
    """One cart line as the tax engine needs it; `product` and `variant` are the caller's ids,
    given back unchanged."""

    vendor: Vendor
    fiscal_category: str
    unit_price_net: Decimal
    quantity: int
    product: str = ""
    variant: str = ""


@dataclass(frozen=True)
class Buyer:
    """The delivery country and postcode, and who buys. A business VAT number status is what a
    VIES answer would say (`valid`, `invalid`, `unavailable`) or `none`; only `valid` makes a
    reverse-charge business, as in the checkout (fail closed)."""

    country: str
    postcode: str = ""
    customer: str = CONSUMER
    vat_status: str = VAT_NONE
    vat_number: str = ""  # without the country prefix
    vat_country: str = ""  # default: the delivery country


@dataclass(frozen=True)
class SimulatedLine:
    line: SimLine
    net: Decimal
    tax: Decimal
    decision: engine.TaxDecision


@dataclass(frozen=True)
class SimulatedPackage:
    vendor: Vendor
    lines: tuple[SimulatedLine, ...]
    shipping_net: Decimal = _ZERO
    shipping_portions: tuple[engine.TaxPortion, ...] = ()
    block: str = ""  # TAX_BLOCKED when the engine refused the package
    message: str = ""

    @property
    def tax_total(self) -> Decimal:
        goods = sum((line.tax for line in self.lines), start=_ZERO)
        return goods + sum((p.tax for p in self.shipping_portions), start=_ZERO)


@dataclass(frozen=True)
class Simulation:
    at: dt.datetime
    customer_tax_status: Literal["b2b", "b2c"]
    packages: tuple[SimulatedPackage, ...]


def simulation_moment(on: dt.date | None) -> dt.datetime:
    """Now, or midday of `on` in the business time zone (clear of any midnight rate change)."""
    if on is None:
        return timezone.now()
    return dt.datetime.combine(on, dt.time(12), tzinfo=business_tz())


def simulated_vat_answer(buyer: Buyer, at: dt.datetime) -> VatValidation | None:
    """The buyer's VIES answer as the checkout would hold it, checked at `at`. Never saved:
    `VatValidation` rows are VIES answers only."""
    if buyer.customer == CONSUMER or buyer.vat_status == VAT_NONE:
        return None
    return VatValidation(
        country=normalize_country(buyer.vat_country or buyer.country),
        vat_number=buyer.vat_number,
        result=buyer.vat_status,
        checked_at=at,
    )


def _check(buyer: Buyer, lines: Sequence[SimLine]) -> Buyer:
    errors: dict[str, str] = {}
    if not lines:
        errors["lines"] = "Add at least one line."
    if any(line.quantity < 1 for line in lines):
        errors["lines"] = "Each quantity must be at least 1."
    try:
        country = normalize_country(buyer.country)
    except InvalidCountry:
        errors["country"] = "Enter an ISO 3166-1 alpha-2 country code."
        country = buyer.country
    if buyer.customer not in CUSTOMERS:
        errors["customer"] = "Choose consumer or business."
    if buyer.vat_status not in VAT_STATUSES:
        errors["vat_status"] = "Choose none, valid, invalid or unavailable."
    elif buyer.customer == BUSINESS and buyer.vat_status != VAT_NONE:
        if not buyer.vat_number.strip():
            errors["vat_number"] = "Enter the VAT number whose status you simulate."
        try:
            normalize_country(buyer.vat_country or country)
        except InvalidCountry:
            errors["vat_country"] = "Enter an ISO 3166-1 alpha-2 country code."
    if errors:
        raise ValidationError(errors)
    return Buyer(
        country=country,
        postcode=buyer.postcode,
        customer=buyer.customer,
        vat_status=buyer.vat_status,
        vat_number=buyer.vat_number.strip(),
        vat_country=buyer.vat_country,
    )


def _package(
    vendor: Vendor,
    lines: Sequence[SimLine],
    *,
    buyer: Buyer,
    customer_vat: VatValidation | None,
    shipping_net: Decimal,
    at: dt.datetime,
) -> SimulatedPackage:
    try:
        ctx = build_tax_context(
            vendor,
            destination_country=buyer.country,
            destination_postcode=buyer.postcode or None,
            customer_vat=customer_vat,
            at=at,
        )
        decisions = [engine.resolve_goods_tax(ctx, line.fiscal_category) for line in lines]
    except (engine.BlockingTaxError, InvalidCountry, LookupError) as error:
        return SimulatedPackage(
            vendor,
            (),
            block=TAX_BLOCKED,
            message=f"VAT cannot be calculated for this package: {error}",
        )
    priced = []
    for line, decision in zip(lines, decisions, strict=True):
        net = round_line(line.unit_price_net * line.quantity)
        priced.append(SimulatedLine(line, net, engine.tax_amount(net, decision.rate), decision))
    portions = engine.resolve_shipping_tax(
        ctx, [(p.net, p.decision) for p in priced], engine.ShippingCharge(net=shipping_net)
    )
    return SimulatedPackage(vendor, tuple(priced), shipping_net, tuple(portions))


def simulate_cart_tax(
    lines: Sequence[SimLine],
    buyer: Buyer,
    *,
    shipping: Mapping[int, Decimal] | None = None,
    on: dt.date | None = None,
) -> Simulation:
    """The VAT of `lines` delivered to `buyer`, one package per vendor in the order the vendors
    first appear. `shipping` maps a vendor id to its shipping net (default 0.00, no shipping
    VAT). Invalid input raises `ValidationError` naming the fields."""
    buyer = _check(buyer, lines)
    for net in (shipping or {}).values():
        if not isinstance(net, Decimal) or net < 0:
            raise ValidationError({"shipping": "A shipping net is a Decimal of at least 0.00."})
    at = simulation_moment(on)
    customer_vat = simulated_vat_answer(buyer, at)
    by_vendor: dict[int, list[SimLine]] = {}
    for line in lines:
        by_vendor.setdefault(line.vendor.pk, []).append(line)
    packages = tuple(
        _package(
            group[0].vendor,
            group,
            buyer=buyer,
            customer_vat=customer_vat,
            shipping_net=round_line((shipping or {}).get(vendor_id, _ZERO)),
            at=at,
        )
        for vendor_id, group in by_vendor.items()
    )
    b2b = validated_business(customer_vat, at=at) is not None
    return Simulation(at=at, customer_tax_status="b2b" if b2b else "b2c", packages=packages)
