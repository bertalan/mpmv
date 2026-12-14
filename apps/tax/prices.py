"""TAX.12: consumer prices include VAT (Directive 98/6/EC, national consumer codes; owner
decision MQ-12, 2026-11-08; note wording and "il prezzo reale", 2026-11-16). The public API of
the displayed price.

Every B2C price the shop shows (cards, product pages, variant prices, cart, feeds, JSON-LD) is
the real price the consumer will pay: the net price plus the VAT the TAX.3 engine decides at
checkout for this vendor and destination (`resolve_goods_tax` on the same context as
`build_tax_context` for a consumer). So an OSS vendor's price carries the destination rate, a
domestic-only vendor's price its own country's rate, and an exempt vendor's (forfettario, art. 74
books, other exemptions) carries no VAT: a rate the vendor will not charge is never added.

Before the buyer gives a delivery address the destination is an estimate: the delivery country
(and postcode) remembered from the checkout, else the active language's default country, else
the operator's country (`current_operator()`, never a literal). Under each price the shop writes
the owner's note `PRICE_NOTE`. A business buyer who opted in (`set_business_net_view`) sees the
net amount with "excl. VAT" instead.

The catalog never imports this module (spec 01 graph): its templates load the
`consumer_prices` template tags, and other adapters (SEO.1 JSON-LD) call `consumer_price`.

    from apps.tax.prices import consumer_price

    price = consumer_price(Decimal("12.50"), "standard", vendor=product.vendor, request=request)
    price.gross     # Decimal("15.25") for an Italian visitor of an OSS vendor (22 %)
    price.rate      # Decimal("22.0000")
    price.country   # "IT", the destination (estimated until the buyer gives an address)
    price.estimated # True until the buyer gives a delivery address

`consumer_price` raises `PriceUnavailable` when no decision can be made (a missing rate, an
unknown fiscal category, a vendor without a tax profile, no platform operator): the caller then
shows no amount, never the net price.
"""

import datetime as dt
import enum
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from django.http import HttpRequest
from django.utils import timezone
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _

from apps.core.countries import InvalidCountry, normalize_country
from apps.core.services import current_operator
from apps.core.validity import NoValidRow, OverlappingValidity, VatRateUnavailable
from apps.vendors.models import Vendor

from . import engine
from .models import VendorTaxProfile
from .services import (
    NoVendorTaxProfile,
    current_tax_profiles,
    rate_table,
    territory_rules,
    vendor_tax_snapshot,
    vendor_territory,
)

# The owner's wording (2026-11-16) under every consumer price.
PRICE_NOTE = _("Indicative price. Final amount at checkout.")
NET_NOTE = _("excl. VAT")

# Session keys: the delivery address the buyer gave at checkout, and the business opt-in.
DELIVERY_COUNTRY_KEY = "tax_price_country"
DELIVERY_POSTCODE_KEY = "tax_price_postcode"
BUSINESS_NET_VIEW_KEY = "tax_business_net_view"

_REQUEST_CACHE = "_tax_consumer_price_tables"


class PriceUnavailable(Exception):
    """No consumer price can be decided: the price is not shown (never a net price)."""


@dataclass(frozen=True)
class ConsumerPrice:
    """A price as a buyer sees it.

    `gross` is always what a consumer pays (JSON-LD `Offer.price` with
    `valueAddedTaxIncluded: true`); `amount` is what the page shows: `gross`, or `net` for a
    business buyer who opted in. `rate` is 0 for a vendor that charges no VAT.
    """

    net: Decimal
    gross: Decimal
    rate: Decimal  # a percentage, 4 decimals (22.0000)
    country: str  # the destination (delivery or estimated) country
    estimated: bool  # True until the buyer gives a delivery address
    business_net_view: bool = False

    @property
    def amount(self) -> Decimal:
        return self.net if self.business_net_view else self.gross

    @property
    def vat_included(self) -> bool:
        return not self.business_net_view

    @property
    def note(self) -> str:
        return str(NET_NOTE if self.business_net_view else PRICE_NOTE)


@dataclass
class _Tables:
    at: dt.datetime
    rates: engine.RateTable
    territories: tuple[engine.TerritoryRule, ...]
    operator_country: str
    profiles: dict[int, VendorTaxProfile] | None = None  # every vendor's, read on first use
    vendors: dict[int, engine.VendorTaxProfileSnapshot | Exception] = field(default_factory=dict)


def _session(request: HttpRequest | None) -> Any:
    return getattr(request, "session", None) if request is not None else None


def remember_delivery_address(request: HttpRequest, country: str, postcode: str = "") -> None:
    """The checkout calls this when the buyer gives a delivery address: from then on the shop's
    prices use that destination (a postcode finds Livigno, Campione, the Canaries and the other
    territories) and are no longer an estimate."""
    request.session[DELIVERY_COUNTRY_KEY] = country
    request.session[DELIVERY_POSTCODE_KEY] = postcode


def set_business_net_view(request: HttpRequest, enabled: bool) -> None:
    """The business buyer's opt-in to net prices (MQ-12). There is no business toggle in the
    shop yet: this is the hook it will call; nothing else turns the net view on."""
    if enabled:
        request.session[BUSINESS_NET_VIEW_KEY] = True
    else:
        request.session.pop(BUSINESS_NET_VIEW_KEY, None)


def business_net_view(request: HttpRequest | None) -> bool:
    session = _session(request)
    return bool(session is not None and session.get(BUSINESS_NET_VIEW_KEY) is True)


def _tables(request: HttpRequest | None, at: dt.datetime | None) -> _Tables:
    cached = getattr(request, _REQUEST_CACHE, None) if request is not None and at is None else None
    if isinstance(cached, _Tables):
        return cached
    if isinstance(cached, PriceUnavailable):  # no operator: asked once per request, not per card
        raise cached
    keep = request is not None and at is None
    when = at or timezone.now()
    try:
        operator_country = current_operator(when).country
    except (NoValidRow, OverlappingValidity) as exc:
        error = PriceUnavailable(str(exc))
        if keep:
            setattr(request, _REQUEST_CACHE, error)
        raise error from exc
    tables = _Tables(when, rate_table(when), tuple(territory_rules()), operator_country)
    if keep:
        setattr(request, _REQUEST_CACHE, tables)
    return tables


PriceTables = _Tables  # the public name for batch callers


def load_tables(at: dt.datetime | None = None) -> PriceTables:
    """The operator, rates, territories and (on first use) vendor profiles, for a batch caller
    with no request (a feed): pass it as `consumer_price(..., tables=...)` so the database is read
    once, not per product. Raises PriceUnavailable when there is no operator."""
    return _tables(None, at)


def _vendor_profile(tables: _Tables, vendor: Vendor) -> engine.VendorTaxProfileSnapshot:
    """The vendor's profile; all profiles are read once per request (a grid of many vendors)."""
    known = tables.vendors.get(vendor.pk)
    if known is None:
        if tables.profiles is None:
            tables.profiles = current_tax_profiles(tables.at)
        profile = tables.profiles.get(vendor.pk)
        try:
            if profile is None:
                raise NoVendorTaxProfile(f"vendor {vendor.public_id} has no valid tax profile")
            known = vendor_tax_snapshot(vendor, tables.at, profile=profile)
        except (NoValidRow, engine.BlockingTaxError) as exc:
            known = exc
        tables.vendors[vendor.pk] = known
    if isinstance(known, Exception):
        raise PriceUnavailable(str(known)) from known
    return known


def estimated_destination(
    request: HttpRequest | None = None, *, at: dt.datetime | None = None
) -> tuple[str, str, bool]:
    """(country, postcode, estimated): the destination a displayed price uses for this visitor."""
    return _estimate(request, _tables(request, at).operator_country)


def _estimate(request: HttpRequest | None, operator_country: str) -> tuple[str, str, bool]:
    session = _session(request)
    remembered = session.get(DELIVERY_COUNTRY_KEY, "") if session is not None else ""
    country, estimated = engine.estimate_price_country(
        delivery_country=remembered if isinstance(remembered, str) else "",
        language=get_language() or "",
        operator_country=operator_country,
    )
    postcode: object = ""
    if session is not None and not estimated:
        postcode = session.get(DELIVERY_POSTCODE_KEY, "")
    return country, postcode if isinstance(postcode, str) else "", estimated


def estimated_country(
    request: HttpRequest | None = None, *, at: dt.datetime | None = None
) -> tuple[str, bool]:
    """The country a displayed price uses for this visitor, and whether it is an estimate."""
    country, _postcode, estimated = estimated_destination(request, at=at)
    return country, estimated


def consumer_price(
    net: Decimal,
    fiscal_category: str,
    *,
    vendor: Vendor,
    request: HttpRequest | None = None,
    country: str | None = None,
    postcode: str | None = None,
    at: dt.datetime | None = None,
    tables: _Tables | None = None,
) -> ConsumerPrice:
    """The price of one unit (or one line) of `vendor`'s product for a consumer: `net` plus the
    VAT checkout will charge for this vendor and destination, ROUND_HALF_UP to the cent.

    `country` (and `postcode`) force the destination (not an estimate); without it the
    destination comes from `request` (`estimated_destination`). With a `request`, a business
    buyer who opted in gets `business_net_view` (the page shows the net amount); `gross` stays
    the consumer price for machine-readable prices. Rates, territories and vendor profiles are
    read once per request.
    """
    if not isinstance(net, Decimal):
        raise TypeError("net must be a Decimal")
    tables = tables or _tables(request, at)
    if country is not None:
        chosen, where, estimated = country, postcode or "", False
    else:
        chosen, where, estimated = estimated_destination(request, at=at)
    decision, destination = _decide(tables, fiscal_category, vendor, chosen, where)
    if engine.is_northern_ireland(destination, where):
        destination = engine.NORTHERN_IRELAND_CODE
    return ConsumerPrice(
        net=net,
        gross=engine.gross_amount(net, decision.rate),
        rate=decision.rate,
        country=destination,
        estimated=estimated,
        business_net_view=business_net_view(request),
    )


def _decide(
    tables: _Tables, fiscal_category: str, vendor: Vendor, country: str, postcode: str
) -> tuple[engine.TaxDecision, str]:
    """The tax engine's decision for a consumer of `vendor` in `country`, and that country
    normalized; PriceUnavailable when none can be made."""
    profile = _vendor_profile(tables, vendor)
    try:
        ctx = engine.consumer_context(
            vendor.country,
            profile,
            destination_country=country,
            destination_postcode=postcode or None,
            rates=tables.rates,
            on=tables.at.date(),
            platform_country=tables.operator_country,
            territories=tables.territories,
            vendor_territory=vendor_territory(vendor, tables.territories),
        )
        return engine.resolve_goods_tax(ctx, fiscal_category), normalize_country(country)
    except (engine.BlockingTaxError, InvalidCountry, ValueError) as exc:
        raise PriceUnavailable(str(exc)) from exc


class PriceCheck:
    """Whether a consumer price can be decided for items of any vendor at one destination
    (#757: an item without one cannot go in a cart). The operator, rates, territories and vendor
    profiles are read once for all the items. The destination is `country` (and `postcode`), else
    the one a displayed price uses for `request` (`estimated_destination`)."""

    def __init__(
        self,
        request: HttpRequest | None = None,
        *,
        country: str | None = None,
        postcode: str | None = None,
    ) -> None:
        self._tables: _Tables | None = None
        self._country, self._postcode = "", ""
        try:
            self._tables = _tables(request, None)
        except PriceUnavailable:  # no platform operator: no price can be decided
            return
        if country:
            self._country, self._postcode = country, postcode or ""
        else:
            self._country, self._postcode, _ = _estimate(request, self._tables.operator_country)

    def priced(self, net: Decimal | None, fiscal_category: str, vendor: Vendor) -> bool:
        if self._tables is None or net is None:
            return False
        try:
            _decide(self._tables, fiscal_category, vendor, self._country, self._postcode)
        except PriceUnavailable:
            return False
        return True


class PricingGap(enum.StrEnum):
    """The piece missing when a vendor's product cannot get a consumer price (VEN.43)."""

    OPERATOR = "operator"  # no platform operator in force, so no platform country or tax position
    PROFILE = "profile"  # the vendor has no usable tax profile
    LOCATION = "location"  # the vendor's country or territory cannot be taxed yet
    RATE = "rate"  # no VAT rate for the operator's country and the product's category


# Order matters: UnresolvedTerritory is a BlockingTaxError, and both a blank or invalid country and
# an unresolved territory are the vendor's location, not its tax profile (a regime request fixes
# neither). The operator has already loaded here, so none of these blames the operator.
_GAP_OF_CAUSE: tuple[tuple[type[Exception], PricingGap], ...] = (
    (engine.MissingTaxRate, PricingGap.RATE),
    (InvalidCountry, PricingGap.LOCATION),
    (engine.UnresolvedTerritory, PricingGap.LOCATION),
    (engine.BlockingTaxError, PricingGap.PROFILE),  # an incomplete profile
)


def _gap_of(exc: PriceUnavailable) -> PricingGap:
    cause = exc.__cause__
    return next((g for kind, g in _GAP_OF_CAUSE if isinstance(cause, kind)), PricingGap.PROFILE)


def pricing_gaps(
    vendors: Iterable[Vendor],
    categories: Mapping[int, Iterable[str]],
    *,
    at: dt.datetime | None = None,
) -> dict[int, dict[PricingGap, frozenset[str]]]:
    """Why some of the fiscal `categories` (by vendor id) of each vendor cannot get a consumer
    price, as the reasons and the categories each one blocks (VEN.43). A vendor with no gap is
    absent. Read only: the same decision as `consumer_price`, taken for a consumer in the
    operator's country; rates, territories and profiles are read once for all vendors."""
    found: dict[int, dict[PricingGap, frozenset[str]]] = {}
    try:
        tables = _tables(None, at)
    except PriceUnavailable:
        tables = None
    for vendor in vendors:
        wanted = frozenset(categories.get(vendor.pk, ()))
        if not wanted:
            continue
        if tables is None:
            found[vendor.pk] = {PricingGap.OPERATOR: wanted}
            continue
        blocked: dict[PricingGap, set[str]] = {}
        try:
            _vendor_profile(tables, vendor)
        except PriceUnavailable as exc:
            found[vendor.pk] = {_gap_of(exc): wanted}
            continue
        for category in sorted(wanted):
            try:
                _decide(tables, category, vendor, tables.operator_country, "")
            except PriceUnavailable as exc:
                blocked.setdefault(_gap_of(exc), set()).add(category)
        if blocked:
            found[vendor.pk] = {gap: frozenset(cats) for gap, cats in blocked.items()}
    return found


class _SoldItem(Protocol):
    """What the rate needs from a catalog product (tax never imports the catalog)."""

    fiscal_category: str
    vendor: Vendor


def supplier_vat_rate(product: _SoldItem, at: dt.datetime) -> Decimal:
    """The VAT rate, as a fraction (0.22), inside a supplier's gross price of `product` at `at`
    (ING.8; the ingest app names this function in `INGEST_VAT_RATE_RESOLVER`).

    The supplier prices in the vendor's own country: the rate is what the tax engine applies to the
    product's fiscal category and the vendor's tax position there (`consumer_price` with the
    destination forced to that country). Raises `VatRateUnavailable` when there is no rate, profile
    or operator: never a guess."""
    try:
        quote = consumer_price(
            Decimal("100.00"),
            product.fiscal_category,
            vendor=product.vendor,
            country=str(product.vendor.country),
            at=at,
        )
    except PriceUnavailable as exc:
        raise VatRateUnavailable(str(exc)) from exc
    return quote.rate / 100
