"""Pure shipping rules (no ORM) behind the models and constraints (SHP.1, SHP.12, SHP.14).

Zone matching and precedence live here (spec 06 §6.2): a vendor's own zone wins over platform
zones for that vendor, then the lowest priority, then the most specific match (postcode >
province > explicit country > country group), and the rest of the world (`*`) only as a last
resort. SHP.2 checks the legacy regression cases 1-7 against these functions, normalises the
destination country once (`EL` -> `GR`, `UK` -> `GB`) and parses a zone's postcode patterns once,
when its snapshot is built. Special areas (SHP.14) are resolved here too: which area an address
is in and which treatment a method gives it. The quote calculation (SHP.3, `quote_shipping`)
lives here too: one vendor's package in, an outcome out (Rates, IndicativeRates, NeedsQuote or
Blocked), net of VAT; the VAT on shipping is the tax engine's (TAX.4).
"""

import calendar
import hashlib
import json
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import IntEnum, StrEnum
from typing import Final

from apps.core.countries import normalize_country
from apps.core.postcodes import (
    InvalidPostcodePattern,
    PostcodePattern,
    normalize_postcode,
    parse_postcode_pattern,
    split_country_qualifier,
)
from apps.shipping import provinces

# "Rest of the world" in `ShippingZone.countries`: only alone, and only as a last resort.
WORLD: Final = "*"

# Weight above the last band of a method (spec 06, D-06). D-06 is open: a method stores an
# optional policy and no default is chosen. SHP.3 applies the policy, falling back to the
# platform-wide default that D-06 decides when a method has none (`over_max_weight` is empty).
PLATFORM_DEFAULT: Final = ""
LAST_BAND: Final = "last_band"
QUOTE: Final = "quote"
BLOCK: Final = "block"
OVER_MAX_WEIGHT_POLICIES: Final = (LAST_BAND, QUOTE, BLOCK)

# Service level of a shipping method (SHP.12).
STANDARD: Final = "standard"
EXPRESS: Final = "express"
ECONOMY: Final = "economy"
OTHER: Final = "other"
SERVICE_LEVELS: Final = (STANDARD, EXPRESS, ECONOMY, OTHER)

# VAT treatment of a method's shipping charge (SHP.12, TAX.17). Shipping always follows the
# goods (ancillary supply, D-03 decided): the tax engine splits it over the goods' decisions
# (`resolve_shipping_tax`). No other treatment exists.
FOLLOWS_GOODS: Final = "follows_goods"
TAX_TREATMENTS: Final = (FOLLOWS_GOODS,)
DEFAULT_TAX_TREATMENT: Final = FOLLOWS_GOODS

# A weight band as (from_kg, to_kg); to_kg None means unlimited. Bounds are right-inclusive,
# (from_kg, to_kg]: 5.000 kg falls in 0-5 and 5.001 kg in 5-10 (spec 06 rule 3).
Band = tuple[Decimal, Decimal | None]

STATE_MAX_LENGTH: Final = 32
_STATE = re.compile(r"[A-Z0-9]+(-[A-Z0-9]+)*", re.ASCII)


class InvalidState(ValueError):
    """Raised for a province / state code with characters other than letters, digits and '-'."""


class UnqualifiedEntry(ValueError):
    """Raised for a postcode pattern or province without a `CC:` prefix in a zone that does not
    cover exactly one country."""


def normalize_zone_country(raw: str) -> str:
    """ISO 3166-1 alpha-2 code (EL → GR, UK → GB), or WORLD; raises InvalidCountry otherwise."""
    if raw.strip() == WORLD:
        return WORLD
    return normalize_country(raw)


def split_state(raw: str) -> tuple[str, str]:
    """`(country, code)` of a province entry: `IT:SS` -> ("IT", "SS"), `SS` -> ("", "SS")."""
    try:
        country, body = split_country_qualifier(raw)
    except InvalidPostcodePattern as exc:
        raise InvalidState(str(exc)) from exc
    return country, _state_code(body)


def normalize_state(raw: str) -> str:
    """A province / state code as the checkout collects it (`SS`, `CA`, `IT-SS`), upper case,
    optionally qualified by its country (`IT:SS`)."""
    country, code = split_state(raw)
    return f"{country}:{code}" if country else code


def _state_code(raw: str) -> str:
    code = raw.strip().upper()
    if not code or len(code) > STATE_MAX_LENGTH or not _STATE.fullmatch(code):
        raise InvalidState(
            f"{raw!r} is not a province or state code: letters and digits, optionally joined "
            f"by '-', at most {STATE_MAX_LENGTH} characters (e.g. SS, CA, IT-SS)."
        )
    return code


def unqualified_entries(patterns: Iterable[str], states: Iterable[str]) -> list[str]:
    """The postcode patterns and provinces that carry no `CC:` prefix, in order."""
    return [entry for entry in (*patterns, *states) if not split_country_qualifier(entry)[0]]


def single_country(countries: Iterable[str]) -> str:
    """The one country of `countries`, or "" when there are none, several, or the world."""
    found = set(countries)
    return next(iter(found)) if len(found) == 1 and WORLD not in found else ""


def bands_overlap(a: Band, b: Band) -> bool:
    """True when some weight falls in both bands. Same rule as the database constraint."""
    (a_from, a_to), (b_from, b_to) = a, b
    return (b_to is None or a_from < b_to) and (a_to is None or b_from < a_to)


def overlapping_bands(bands: Sequence[Band]) -> list[tuple[int, int]]:
    """Index pairs (i < j) of the bands that overlap, in order."""
    return [
        (i, j)
        for i in range(len(bands))
        for j in range(i + 1, len(bands))
        if bands_overlap(bands[i], bands[j])
    ]


# --- Zone matching and precedence (SHP.12)


class Specificity(IntEnum):
    """Why a zone matches an address; lower is more specific."""

    POSTCODE = 0
    PROVINCE = 1
    COUNTRY = 2
    GROUP = 3
    WORLD = 4


@dataclass(frozen=True)
class Destination:
    """Where a package goes. The country is normalised here, the one place every match goes
    through: an ISO alpha-2 code (`EL` -> `GR`, `UK` -> `GB`), or InvalidCountry. The province is
    compared upper case."""

    country: str
    postcode: str = ""
    state: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "country", normalize_country(self.country))
        object.__setattr__(self, "state", self.state.strip().upper())


@dataclass(frozen=True)
class ZoneSnap:
    """A zone as the pure functions see it. `group_countries` are the members of its country
    groups; `vendor_id` is None for a platform zone."""

    code: str
    priority: int
    countries: frozenset[str] = frozenset()
    group_countries: frozenset[str] = frozenset()
    postcode_patterns: tuple[str, ...] = ()
    states: tuple[str, ...] = ()
    vendor_id: int | None = None
    # Parsed once when the snapshot is built, never per address; a malformed pattern is refused
    # here (InvalidPostcodePattern). Derived from `postcode_patterns` and `states`, so not
    # compared. Each pattern and province keeps the country it was written for.
    parsed_patterns: tuple[PostcodePattern, ...] = field(init=False, repr=False, compare=False)
    parsed_states: tuple[tuple[str, str], ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        parsed = tuple(parse_postcode_pattern(raw) for raw in self.postcode_patterns)
        parsed_states = tuple(split_state(raw) for raw in self.states)
        object.__setattr__(self, "parsed_patterns", parsed)
        object.__setattr__(self, "parsed_states", parsed_states)
        loose = unqualified_entries(self.postcode_patterns, self.states)
        if loose and not single_country(self.countries | self.group_countries):
            raise UnqualifiedEntry(
                f"Zone {self.code!r} covers no single country, so {', '.join(map(repr, loose))} "
                "must start with a country code (PT:9000..9999)."
            )

    @property
    def is_world(self) -> bool:
        return WORLD in self.countries


def zone_match(zone: ZoneSnap, dest: Destination) -> Specificity | None:
    """How specifically `zone` matches `dest`, or None when it does not.

    Postcode patterns and provinces narrow a zone inside its countries (spec 06 case 6): the
    address matches when its postcode matches a pattern or its province is listed. A qualified
    entry (`PT:9000..9999`) applies to its own country only (case 20). An address without a
    postcode never matches a postcode-only zone (case 5).
    """
    in_countries = dest.country in zone.countries
    in_groups = dest.country in zone.group_countries
    if not (zone.is_world or in_countries or in_groups):
        return None
    if zone.parsed_patterns or zone.states:
        return _narrowed_match(zone.parsed_patterns, zone.parsed_states, dest)
    if in_countries:
        return Specificity.COUNTRY
    if in_groups:
        return Specificity.GROUP
    return Specificity.WORLD


def resolve_zone(zones: Iterable[ZoneSnap], vendor_id: int, dest: Destination) -> ZoneSnap | None:
    """The zone that applies to `vendor_id`'s package for `dest` (spec 06 §6.2 precedence).

    Candidates are the platform zones and the vendor's own; another vendor's zone never applies.
    Order: `*` zones last; then a vendor zone before any platform zone; then the lowest priority;
    then the most specific match; then the code, so the result never depends on input order.
    """
    candidates = [
        (zone, specificity)
        for zone in zones
        if zone.vendor_id in (None, vendor_id)
        and (specificity := zone_match(zone, dest)) is not None
    ]
    if not candidates:
        return None
    best, _ = min(
        candidates,
        key=lambda item: (
            item[0].is_world,
            item[0].vendor_id is None,
            item[0].priority,
            item[1],
            item[0].code,
        ),
    )
    return best


# --- Special areas (SHP.14)
#
# Islands, remote areas and extra-VAT territories are postcode or province lists (platform data,
# `SpecialArea`). Each shipping method sets the treatment it gives an area; without one, the
# default applies: an indicative cost subject to quote (the buyer sees the estimate and requests a
# quote for the exact price, SHP.3 `IndicativeRates`). This module tells SHP.3 which area an
# address is in and which treatment applies; the quote itself is SHP.3.

ISLAND: Final = "island"
REMOTE: Final = "remote"
EXTRA_VAT: Final = "extra_vat"
# In the order an address in two areas is resolved: the extra-VAT territory first.
AREA_KINDS: Final = (EXTRA_VAT, ISLAND, REMOTE)

INDICATIVE: Final = "indicative"  # an estimate, then a quote for the exact price (the default)
SURCHARGE: Final = "surcharge"  # a rate with a surcharge
QUOTE_ONLY: Final = "quote_only"  # no estimate: the vendor quotes the price
UNAVAILABLE: Final = "unavailable"  # the method is not offered there; others may be
BLOCKED: Final = "blocked"  # the method refuses the area: SHP.3 returns Blocked
TREATMENT_MODES: Final = (INDICATIVE, SURCHARGE, QUOTE_ONLY, UNAVAILABLE, BLOCKED)
DEFAULT_TREATMENT_MODE: Final = INDICATIVE
PRICED_MODES: Final = (INDICATIVE, SURCHARGE)  # the buyer sees a cost (an estimate or a rate)
QUOTE_MODES: Final = (INDICATIVE, QUOTE_ONLY)  # the buyer requests a quote
NO_DAYS_MODES: Final = (UNAVAILABLE, BLOCKED)  # nothing is delivered: no extra days

NO_SURCHARGE: Final = ""
FIXED: Final = "fixed"  # a net amount per package
PERCENT: Final = "percent"  # a percentage of the method's cost
PER_KG: Final = "per_kg"  # a net amount per kg of the package
SURCHARGE_TYPES: Final = (FIXED, PERCENT, PER_KG)

ZERO_AMOUNT: Final = Decimal("0.00")
_CENT: Final = Decimal("0.01")
_HUNDRED: Final = Decimal(100)

# A tax territory code (TAX.1 `Territory.code`): two letters, optionally a dash and a subdivision
# code. Shipping cannot import the tax app (independent siblings), so it keeps its own copy of
# the format; `tests/unit/test_special_area_territory_codes.py` keeps the two identical.
TERRITORY_CODE_MAX_LENGTH: Final = 16
_TERRITORY_CODE = re.compile(r"[A-Z]{2}(-[A-Z0-9]{1,12})?", re.ASCII)


class InvalidTerritoryCode(ValueError):
    """Raised for text that is not a tax territory code."""


def normalize_territory_code(raw: str) -> str:
    """`ES-CN`, `IT-LIVIGNO`, `FI-01`: the code of the TAX.1 territory, upper case."""
    code = raw.strip().upper()
    if not _TERRITORY_CODE.fullmatch(code):
        raise InvalidTerritoryCode(
            f"{raw!r} is not a territory code: two letters, optionally '-' and up to 12 "
            "letters or digits (e.g. ES-CN, IT-LIVIGNO, FI-01)."
        )
    return code


def treatment_errors(
    mode: str, surcharge_type: str, surcharge: Decimal, extra_days: int
) -> dict[str, str]:
    """What is wrong with a treatment, by field (the database constraints say the same).

    A surcharge has a type and an amount; an estimate may carry one too; the other modes show no
    cost. Extra days lengthen a delivery, so a method that does not deliver there has none.
    """
    errors: dict[str, str] = {}
    if mode not in TREATMENT_MODES:
        errors["mode"] = f"Must be one of {', '.join(TREATMENT_MODES)}."
    if surcharge_type not in (NO_SURCHARGE, *SURCHARGE_TYPES):
        errors["surcharge_type"] = f"Must be empty or one of {', '.join(SURCHARGE_TYPES)}."
    elif mode == SURCHARGE and surcharge_type == NO_SURCHARGE:
        errors["surcharge_type"] = "A surcharge needs its type: fixed, percent or per kg."
    elif surcharge_type != NO_SURCHARGE and mode in TREATMENT_MODES and mode not in PRICED_MODES:
        errors["surcharge_type"] = "Only an indicative cost or a surcharge carries a surcharge."
    if surcharge < 0:
        errors["surcharge"] = "Must not be negative."
    elif surcharge_type == NO_SURCHARGE and surcharge != 0 and "surcharge_type" not in errors:
        errors["surcharge"] = "An amount needs a surcharge type."
    if mode in NO_DAYS_MODES and extra_days:
        errors["extra_days"] = "A method that does not deliver to the area has no extra days."
    return errors


@dataclass(frozen=True)
class SpecialAreaSnap:
    """A special area as the pure functions see it: the countries it lies in, narrowed by
    postcode patterns or provinces; `territory_code` names the TAX.1 territory of an extra-VAT
    area."""

    code: str
    kind: str
    countries: frozenset[str]
    postcode_patterns: tuple[str, ...] = ()
    states: tuple[str, ...] = ()
    territory_code: str = ""
    # Parsed once when the snapshot is built (InvalidPostcodePattern, InvalidState otherwise).
    # Each pattern and province keeps the country it was written for (`PT:9000..9999`, `IT:SS`).
    parsed_patterns: tuple[PostcodePattern, ...] = field(init=False, repr=False, compare=False)
    parsed_states: tuple[tuple[str, str], ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        parsed = tuple(parse_postcode_pattern(raw) for raw in self.postcode_patterns)
        object.__setattr__(self, "parsed_patterns", parsed)
        object.__setattr__(self, "parsed_states", tuple(split_state(raw) for raw in self.states))


@dataclass(frozen=True)
class AreaTreatment:
    """What a method does for an address in a special area."""

    mode: str = DEFAULT_TREATMENT_MODE
    surcharge_type: str = NO_SURCHARGE
    surcharge: Decimal = ZERO_AMOUNT
    extra_days: int = 0


DEFAULT_AREA_TREATMENT: Final = AreaTreatment()
# The method's own zone lies inside the area, so its rate already includes it: a surcharge of 0.
PRICED_BY_ZONE_TREATMENT: Final = AreaTreatment(mode=SURCHARGE, surcharge_type=FIXED)


def surcharged_cost(base_net: Decimal, weight_kg: Decimal, treatment: AreaTreatment) -> Decimal:
    """The method's net cost with the treatment's surcharge, rounded half up to cents once.

    Fixed: plus the amount. Percent: plus that share of the method's cost. Per kg: plus the
    amount times the package weight.
    """
    extra = ZERO_AMOUNT
    if treatment.surcharge_type == FIXED:
        extra = treatment.surcharge
    elif treatment.surcharge_type == PERCENT:
        extra = base_net * treatment.surcharge / _HUNDRED
    elif treatment.surcharge_type == PER_KG:
        extra = treatment.surcharge * weight_kg
    return (base_net + extra).quantize(_CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class SpecialAreaDecision:
    """The special area of an address and the treatment one method gives it, for SHP.3.

    `is_default` is true when the method sets no treatment of its own for the area.
    """

    area: SpecialAreaSnap
    treatment: AreaTreatment
    is_default: bool

    @property
    def mode(self) -> str:
        return self.treatment.mode

    @property
    def offers_rate(self) -> bool:
        """The buyer sees a cost: the estimate or the surcharged rate."""
        return self.mode in PRICED_MODES

    @property
    def is_indicative(self) -> bool:
        """The cost is an estimate (SHP.3 `IndicativeRates`)."""
        return self.mode == INDICATIVE

    @property
    def requests_quote(self) -> bool:
        """The buyer requests a quote for the exact price (SHP.9 quote flow)."""
        return self.mode in QUOTE_MODES

    @property
    def is_unavailable(self) -> bool:
        return self.mode == UNAVAILABLE

    @property
    def is_blocked(self) -> bool:
        return self.mode == BLOCKED

    def cost(self, base_net: Decimal, weight_kg: Decimal) -> Decimal | None:
        """The net cost shown for the method's `base_net` cost, or None when none is shown."""
        if not self.offers_rate:
            return None
        return surcharged_cost(base_net, weight_kg, self.treatment)

    def delivery_days(
        self, min_days: int | None, max_days: int | None
    ) -> tuple[int | None, int | None]:
        """The method's indicative delivery time with the area's extra days."""
        extra = self.treatment.extra_days
        return (
            None if min_days is None else min_days + extra,
            None if max_days is None else max_days + extra,
        )


def area_match(area: SpecialAreaSnap, dest: Destination) -> Specificity | None:
    """POSTCODE or PROVINCE when `dest` is in `area`, None otherwise. Same rule as a narrowed
    zone (`zone_match`): an address without a postcode matches only by its province, and a
    qualified entry (`PT:9000..9999`, `IT:SS`) applies to its own country only."""
    if dest.country not in area.countries:
        return None
    return _narrowed_match(area.parsed_patterns, area.parsed_states, dest)


def _narrowed_match(
    patterns: Iterable[PostcodePattern], states: Iterable[tuple[str, str]], dest: Destination
) -> Specificity | None:
    """The one rule of zones and special areas narrowed by postcodes and provinces: POSTCODE when
    the postcode matches a pattern of `dest`'s country, else PROVINCE when the province is listed
    and the postcode does not contradict it (ORD.42), else None. A postcode that matches no
    pattern still lets an agreeing province match (a postcode the platform cannot check, such as
    a malformed one, falls back to the province: never priced as the cheaper mainland)."""
    code = normalize_postcode(dest.postcode)
    if code and any(pattern.matches_normalized(code) for pattern in _patterns_for(patterns, dest)):
        return Specificity.POSTCODE
    if _province_usable(dest) and dest.state in _states_for(states, dest):
        return Specificity.PROVINCE
    return None


def _province_usable(dest: Destination) -> bool:
    """True when `dest` has a province its postcode does not contradict (ORD.42): the shipping
    price follows where the parcel goes, never a province typed against the postcode."""
    return bool(dest.state) and not provinces.contradicts(dest.country, dest.postcode, dest.state)


def _patterns_for(patterns: Iterable[PostcodePattern], dest: Destination) -> list[PostcodePattern]:
    """The patterns that apply in `dest`'s country: its own and the unqualified ones."""
    return [pattern for pattern in patterns if pattern.country in ("", dest.country)]


def _states_for(states: Iterable[tuple[str, str]], dest: Destination) -> set[str]:
    """The province codes that apply in `dest`'s country: its own and the unqualified ones."""
    return {code for country, code in states if country in ("", dest.country)}


def _all_digits(*texts: str) -> bool:
    return all(text.isascii() and text.isdigit() for text in texts)


def _digit_blocks(low: str, high: str) -> list[str] | None:
    """The prefixes that cover exactly the heads LOW..HIGH of a digit range (`07000..09999` ->
    `07`, `08`, `09`), or None when a bound is not all digits."""
    if not _all_digits(low, high):
        return None
    width, start, stop = len(low), int(low), int(high)
    blocks: list[str] = []
    while start <= stop:
        size = 0
        while (
            size < width and start % 10 ** (size + 1) == 0 and start + 10 ** (size + 1) - 1 <= stop
        ):
            size += 1
        blocks.append(str(start).zfill(width)[: width - size])
        start += 10**size
    return blocks


def _prefix_within(prefix: str, outer: PostcodePattern) -> bool:
    """True when every postcode starting with `prefix` matches `outer`."""
    if outer.kind == "prefix":
        return prefix.startswith(outer.low)
    if outer.kind == "range":
        width = len(outer.low)
        if len(prefix) >= width:
            return outer.low <= prefix[:width] <= outer.high
        # A shorter digit prefix (`90` in `9000..9499`): all its digit heads, 9000..9099.
        pad = width - len(prefix)
        return (
            _all_digits(prefix, outer.low, outer.high)
            and outer.low <= prefix + "0" * pad
            and prefix + "9" * pad <= outer.high
        )
    return False  # an exact postcode never holds a whole prefix


def _pattern_within(inner: PostcodePattern, outers: Sequence[PostcodePattern]) -> bool:
    """True when every postcode `inner` matches is matched by one of `outers`."""
    if inner.kind == "exact":
        return any(outer.matches_normalized(inner.low) for outer in outers)
    if inner.kind == "prefix":
        return any(_prefix_within(inner.low, outer) for outer in outers)
    blocks = _digit_blocks(inner.low, inner.high)
    if blocks is not None:
        return all(any(_prefix_within(block, outer) for outer in outers) for block in blocks)
    # A range with letters: proven only when one outer pattern holds both bounds' heads.
    return any(
        (
            outer.kind == "prefix"
            and inner.low.startswith(outer.low)
            and inner.high.startswith(outer.low)
        )
        or (
            outer.kind == "range"
            and len(outer.low) <= len(inner.low)
            and outer.low <= inner.low[: len(outer.low)]
            and inner.high[: len(outer.low)] <= outer.high
        )
        for outer in outers
    )


def zone_within_area(zone: ZoneSnap, area: SpecialAreaSnap, dest: Destination) -> bool:
    """True when the entries through which `zone` matches `dest` all lie inside `area`.

    The zone then prices the area itself (spec 06 cases 2 and 4: a vendor's own islands zone with
    weight bands). A zone that is not narrowed, or that reaches `dest` through a province or a
    prefix wider than the area (a regional zone by province around a postcode-defined island, the
    whole country through `0*`..`9*`), proves nothing: the area keeps its default.
    """
    code = normalize_postcode(dest.postcode)
    matched_patterns = [
        pattern
        for pattern in _patterns_for(zone.parsed_patterns, dest)
        if code and pattern.matches_normalized(code)
    ]
    matched_states = (
        {dest.state} & _states_for(zone.parsed_states, dest) if dest.state else set[str]()
    )
    if not matched_patterns and not matched_states:
        return False
    area_patterns = _patterns_for(area.parsed_patterns, dest)
    return all(_pattern_within(pattern, area_patterns) for pattern in matched_patterns) and (
        matched_states <= _states_for(area.parsed_states, dest)
    )


def resolve_special_area(
    areas: Iterable[SpecialAreaSnap], dest: Destination
) -> SpecialAreaSnap | None:
    """The special area `dest` is in, or None.

    When several match: a postcode match before a province match, then extra-VAT before island
    before remote, then the code, so the result never depends on the order of `areas`.
    """
    candidates = [
        (area, specificity) for area in areas if (specificity := area_match(area, dest)) is not None
    ]
    if not candidates:
        return None
    best, _ = min(candidates, key=lambda item: area_precedence(item[0], item[1]))
    return best


def area_precedence(
    area: SpecialAreaSnap, specificity: Specificity
) -> tuple[Specificity, int, str]:
    """The sort key that decides which area wins a postcode (lowest first). The one place the
    rule lives: `resolve_special_area` and the Merchant export both use it."""
    kind = AREA_KINDS.index(area.kind) if area.kind in AREA_KINDS else len(AREA_KINDS)
    return (specificity, kind, area.code)


def special_area_treatment(
    areas: Iterable[SpecialAreaSnap],
    treatments: Mapping[str, AreaTreatment],
    dest: Destination,
    zone: ZoneSnap | None = None,
) -> SpecialAreaDecision | None:
    """Which special area `dest` is in and the treatment a method gives it (`treatments` by area
    code), or None when `dest` is in no special area. Without a treatment of its own, the method
    gives the default: an indicative cost subject to quote.

    `zone` is the method's zone. When it reaches `dest` only through entries inside the area
    (`zone_within_area`), it already prices the area, so without a treatment of its own the
    method keeps its normal rate: no surcharge, not indicative, no quote. An extra-VAT territory
    always keeps the default: a method that prices one sets a treatment of its own.
    """
    area = resolve_special_area(areas, dest)
    if area is None:
        return None
    treatment = treatments.get(area.code)
    if treatment is not None:
        return SpecialAreaDecision(area, treatment, is_default=False)
    if zone is not None and area.kind != EXTRA_VAT and zone_within_area(zone, area, dest):
        return SpecialAreaDecision(area, PRICED_BY_ZONE_TREATMENT, is_default=False)
    return SpecialAreaDecision(area, DEFAULT_AREA_TREATMENT, is_default=True)


# --- The quote of one vendor's package (SHP.3)

_THOUSANDTH: Final = Decimal("0.001")

# Kinds of rate.
METHOD_RATE: Final = "method"
PICKUP_RATE: Final = "pickup"

# Why a package gets no rate (`NeedsQuote.reason`, `Blocked.reason`).
COUNTRY_NOT_COVERED: Final = "country_not_covered"
OVER_MAX_WEIGHT: Final = "over_max_weight"
NO_WEIGHT: Final = "no_weight"
NO_BAND: Final = "no_band"
AREA_QUOTE_ONLY: Final = "area_quote_only"
AREA_BLOCKED: Final = "area_blocked"
QUOTES_DISABLED: Final = "quotes_disabled"

_MESSAGES: Final = {
    COUNTRY_NOT_COVERED: "This vendor has no shipping rate for the destination.",
    OVER_MAX_WEIGHT: "The package is heavier than the vendor's shipping rates cover.",
    NO_WEIGHT: "The package has no weight, so no shipping rate can be computed.",
    NO_BAND: "The vendor has no shipping rate for the weight of the package.",
    AREA_QUOTE_ONLY: "Shipping to this area is priced on request.",
    AREA_BLOCKED: "The vendor does not ship to this area.",
    QUOTES_DISABLED: "The destination needs a quote, and quotes are not available.",
}


@dataclass(frozen=True)
class PackageLine:
    """A line of a package: unit weight in kg, quantity, the line's net goods value and its
    consumer gross (VAT included, before any coupon), the base of the free-shipping threshold
    (SHP.17)."""

    weight_kg: Decimal
    quantity: int
    net_goods: Decimal
    gross_goods: Decimal


@dataclass(frozen=True)
class VendorPackage:
    """The lines of ONE vendor (the cart is split into one package per vendor, spec rule 1)."""

    vendor_id: int
    lines: tuple[PackageLine, ...]

    @property
    def weight_kg(self) -> Decimal:
        """Sum of weight x quantity, kg to 3 decimals, half up (`unit_weight_kg`, which the feed
        and the export share with checkout)."""
        return unit_weight_kg(
            sum((line.weight_kg * line.quantity for line in self.lines), Decimal(0))
        )

    @property
    def goods_net(self) -> Decimal:
        """Net goods value, VAT excluded."""
        total = sum((line.net_goods for line in self.lines), ZERO_AMOUNT)
        return total.quantize(_CENT, rounding=ROUND_HALF_UP)

    @property
    def goods_gross(self) -> Decimal:
        """Consumer gross goods value (each line at its own rate, summed per line), before any
        coupon: the base of the free-shipping threshold (spec rule 6, SHP.17)."""
        total = sum((line.gross_goods for line in self.lines), ZERO_AMOUNT)
        return total.quantize(_CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class BandSnap:
    """A weight band: (from_kg, to_kg], `to_kg` None meaning unlimited."""

    from_kg: Decimal
    to_kg: Decimal | None
    cost_net: Decimal
    surcharge_net: Decimal = ZERO_AMOUNT

    def holds(self, weight_kg: Decimal) -> bool:
        return self.from_kg < weight_kg and (self.to_kg is None or weight_kg <= self.to_kg)

    @property
    def price(self) -> Decimal:
        return self.cost_net + self.surcharge_net


@dataclass(frozen=True)
class MethodSnap:
    """A shipping method as the quote sees it. `treatments` are its special-area treatments by
    area code; `over_max_weight` empty means the platform default."""

    key: str
    name: str
    vendor_id: int
    zone: ZoneSnap
    carrier_code: str
    bands: tuple[BandSnap, ...]
    carrier_active: bool = True
    service_level: str = STANDARD
    min_delivery_days: int | None = None
    max_delivery_days: int | None = None
    is_default: bool = False
    free_shipping_threshold: Decimal | None = None
    tax_treatment: str = DEFAULT_TAX_TREATMENT
    over_max_weight: str = PLATFORM_DEFAULT
    treatments: Mapping[str, AreaTreatment] = field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class PickupSnap:
    vendor_id: int
    key: str
    label: str
    cost_net: Decimal
    address: str = ""


@dataclass(frozen=True)
class ShippingConfigSnap:
    """Everything `quote_shipping` reads. `default_over_max_weight` is the platform policy for
    methods that set none: D-06 is open and its proposal is a quote."""

    methods: tuple[MethodSnap, ...]
    pickups: tuple[PickupSnap, ...] = ()
    areas: tuple[SpecialAreaSnap, ...] = ()
    quotes_enabled: bool = True
    default_over_max_weight: str = QUOTE


@dataclass(frozen=True)
class ShippingRate:
    """One choice offered to the buyer, net of VAT. `free_shipping` means the band price was
    waived by the method's threshold (a special-area surcharge may still be charged). Besides the
    price it carries what the tax engine needs (`tax_treatment`, `zone_code`, `territory_code`
    of an extra-VAT area)."""

    key: str
    kind: str
    label: str
    net: Decimal
    vendor_id: int
    is_default: bool = False
    is_indicative: bool = False
    free_shipping: bool = False
    min_days: int | None = None
    max_days: int | None = None
    tax_treatment: str = DEFAULT_TAX_TREATMENT
    zone_code: str = ""
    carrier_code: str = ""
    service_level: str = ""
    area_code: str = ""
    territory_code: str = ""
    address: str = ""


@dataclass(frozen=True)
class Rates:
    """Exact rates: the buyer picks one (the default is preselected)."""

    rates: tuple[ShippingRate, ...]


@dataclass(frozen=True)
class IndicativeRates:
    """Estimates subject to quote (special areas, SHP.14). At checkout it behaves like
    NeedsQuote; the quote request starts from the estimate. A pickup rate stays exact."""

    rates: tuple[ShippingRate, ...]


@dataclass(frozen=True)
class NeedsQuote:
    """No rate: the vendor quotes the price (SHP.9). `pickups` stay available."""

    reason: str
    message: str
    pickups: tuple[ShippingRate, ...] = ()


@dataclass(frozen=True)
class Blocked:
    """No rate and no quote: the package cannot be shipped, with a message for the buyer."""

    reason: str
    message: str


type ShippingOutcome = Rates | IndicativeRates | NeedsQuote | Blocked


@dataclass(frozen=True)
class _Priced:
    rate: ShippingRate | None = None
    quote: str = ""
    blocked: str = ""


def _band_for(method: MethodSnap, weight: Decimal, default_policy: str) -> BandSnap | str:
    """The band that prices `weight`, or the reason there is none (OVER_MAX_WEIGHT with the
    policy applied by the caller, NO_BAND for a gap)."""
    for band in method.bands:
        if band.holds(weight):
            return band
    bounded = [band for band in method.bands if band.to_kg is not None]
    if bounded and len(bounded) == len(method.bands):
        last = max(bounded, key=lambda band: band.to_kg or ZERO_AMOUNT)
        if last.to_kg is not None and weight > last.to_kg:
            policy = method.over_max_weight or default_policy
            if policy == LAST_BAND:
                return last
            return BLOCK if policy == BLOCK else QUOTE
    return NO_BAND


def free_shipping_applies(threshold: Decimal | None, goods_gross: Decimal) -> bool:
    """Whether a method's free-shipping threshold is met (SHP.17): the package's consumer gross
    goods total, VAT included and before any coupon, is equal to or above the threshold. The one
    comparison every caller (quote, cart, checkout, feed) shares; a method without a threshold
    is never free."""
    return threshold is not None and goods_gross >= threshold


def _price_method(
    method: MethodSnap, package: VendorPackage, dest: Destination, cfg: ShippingConfigSnap
) -> _Priced:
    weight = package.weight_kg
    decision = special_area_treatment(cfg.areas, method.treatments, dest, method.zone)
    if decision is not None:
        if decision.is_blocked:
            return _Priced(blocked=AREA_BLOCKED)
        if decision.is_unavailable:
            return _Priced()
        if decision.requests_quote and not decision.offers_rate:
            return _Priced(quote=AREA_QUOTE_ONLY)
    band = _band_for(method, weight, cfg.default_over_max_weight)
    if isinstance(band, str):
        if band == BLOCK:
            return _Priced(blocked=OVER_MAX_WEIGHT)
        return _Priced(quote=OVER_MAX_WEIGHT if band == QUOTE else NO_BAND)
    threshold = method.free_shipping_threshold
    free = free_shipping_applies(threshold, package.goods_gross)
    base = ZERO_AMOUNT if free else band.price
    min_days, max_days = method.min_delivery_days, method.max_delivery_days
    indicative = False
    area_code = territory = ""
    net = base.quantize(_CENT, rounding=ROUND_HALF_UP)
    if decision is not None:
        cost = decision.cost(base, weight)
        net = cost if cost is not None else net
        min_days, max_days = decision.delivery_days(min_days, max_days)
        indicative = decision.is_indicative
        area_code, territory = decision.area.code, decision.area.territory_code
    return _Priced(
        rate=ShippingRate(
            key=method.key,
            kind=METHOD_RATE,
            label=method.name,
            net=net,
            vendor_id=method.vendor_id,
            is_default=method.is_default,
            is_indicative=indicative,
            free_shipping=free,
            min_days=min_days,
            max_days=max_days,
            tax_treatment=method.tax_treatment,
            zone_code=method.zone.code,
            carrier_code=method.carrier_code,
            service_level=method.service_level,
            area_code=area_code,
            territory_code=territory,
        )
    )


def _pickup_rates(vendor_id: int, cfg: ShippingConfigSnap) -> tuple[ShippingRate, ...]:
    return tuple(
        ShippingRate(
            key=pickup.key,
            kind=PICKUP_RATE,
            label=pickup.label,
            net=pickup.cost_net.quantize(_CENT, rounding=ROUND_HALF_UP),
            vendor_id=vendor_id,
            address=pickup.address,
        )
        for pickup in sorted(cfg.pickups, key=lambda item: item.key)
        if pickup.vendor_id == vendor_id
    )


def _no_rate(reason: str, cfg: ShippingConfigSnap) -> NeedsQuote | Blocked:
    """A package nobody can price: a quote when quotes are enabled, otherwise blocked."""
    if cfg.quotes_enabled:
        return NeedsQuote(reason, _MESSAGES[reason])
    return Blocked(reason, _MESSAGES[reason])


def quote_shipping(
    package: VendorPackage, dest: Destination, cfg: ShippingConfigSnap
) -> ShippingOutcome:
    """The shipping of ONE vendor's package to `dest`, net of VAT (spec 06 §6.2).

    Rates: one per method of the resolved zone (default first), then pickups.
    IndicativeRates: every priced method is a special-area estimate subject to quote.
    NeedsQuote: no zone, weight 0 or beyond the bands with the "quote" policy, a quote-only area.
    Blocked: quotes are disabled, or the weight policy or the special area blocks the package.
    Never a silent empty list. A pickup is offered only in a covered zone (case 13) and never
    turns a quote into Rates, except when quotes are disabled and it is all that is left.
    """
    own = [m for m in cfg.methods if m.vendor_id == package.vendor_id and m.carrier_active]
    zones = {(m.zone.vendor_id, m.zone.code): m.zone for m in own}
    zone = resolve_zone(zones.values(), package.vendor_id, dest)
    if zone is None:
        return _no_rate(COUNTRY_NOT_COVERED, cfg)
    if package.weight_kg <= 0:
        return _no_rate(NO_WEIGHT, cfg)
    in_zone = [m for m in own if (m.zone.vendor_id, m.zone.code) == (zone.vendor_id, zone.code)]
    priced = [_price_method(m, package, dest, cfg) for m in in_zone]
    rates = [p.rate for p in priced if p.rate is not None]
    pickups = _pickup_rates(package.vendor_id, cfg)

    def order(rate: ShippingRate) -> tuple[bool, Decimal, str]:
        return (not rate.is_default, rate.net, rate.key)

    exact = sorted((r for r in rates if not r.is_indicative), key=order)
    estimates = sorted((r for r in rates if r.is_indicative), key=order)
    if exact:
        return Rates((*exact, *pickups))
    quote = next((p.quote for p in priced if p.quote), "")
    if estimates and cfg.quotes_enabled:
        return IndicativeRates((*estimates, *pickups))
    if not cfg.quotes_enabled and pickups:
        return Rates(pickups)
    if estimates or quote:
        reason = quote or QUOTES_DISABLED
        if cfg.quotes_enabled:
            return NeedsQuote(reason, _MESSAGES[reason], pickups)
        return Blocked(reason if quote else QUOTES_DISABLED, _MESSAGES[reason])
    blocked = next((p.blocked for p in priced if p.blocked), "")
    if blocked:
        if pickups:
            return Rates(pickups)
        return Blocked(blocked, _MESSAGES[blocked])
    return _no_rate(COUNTRY_NOT_COVERED, cfg)


# --- Vendor closures (VEN.20, owner decision Q-73) -------------------------------------------
#
# Calendar dates only: the caller turns "now" into a date in the business time zone (ARC.27)
# before it calls in, so nothing here reads a clock or a zone. Periods are inclusive.


@dataclass(frozen=True)
class ClosureRule:
    """One stored closure range; with `repeats_yearly` it recurs from the year it starts."""

    start: date
    end: date
    repeats_yearly: bool


@dataclass(frozen=True)
class ClosedPeriod:
    """A concrete closed range, first and last day included."""

    start: date
    end: date


def _in_year(year: int, anchor: date) -> date:
    """`anchor`'s month and day in `year`; 29 February becomes 28 February in other years."""
    if anchor.month == 2 and anchor.day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return date(year, anchor.month, anchor.day)


def expand_closures(
    rules: Sequence[ClosureRule], window_start: date, window_end: date
) -> tuple[ClosedPeriod, ...]:
    """The periods of `rules` that touch the window, whole (not cut at its edges), sorted.

    A yearly rule has an instance for every year from its first one; an instance whose end is
    earlier in the calendar than its start runs over the year end. Overlapping periods are kept
    apart: `earliest_dispatch_date` merges them.
    """
    found: set[ClosedPeriod] = set()
    for rule in rules:
        if not rule.repeats_yearly:
            candidates = [ClosedPeriod(rule.start, rule.end)]
        else:
            wraps = (rule.end.month, rule.end.day) < (rule.start.month, rule.start.day)
            candidates = [
                ClosedPeriod(_in_year(year, rule.start), _in_year(year + wraps, rule.end))
                for year in range(max(rule.start.year, window_start.year - 1), window_end.year + 1)
            ]
        found.update(c for c in candidates if c.end >= window_start and c.start <= window_end)
    return tuple(sorted(found, key=lambda c: (c.start, c.end)))


def merge_periods(closed: Sequence[ClosedPeriod]) -> list[ClosedPeriod]:
    """Overlapping and adjacent periods (next start no later than the day after the current
    end) as one, sorted."""
    merged: list[ClosedPeriod] = []
    for period in sorted(closed, key=lambda c: (c.start, c.end)):
        if merged and period.start <= merged[-1].end + timedelta(days=1):
            if period.end > merged[-1].end:
                merged[-1] = ClosedPeriod(merged[-1].start, period.end)
        else:
            merged.append(period)
    return merged


def earliest_dispatch_date(ordered_on: date, closed: Sequence[ClosedPeriod]) -> date:
    """`ordered_on`, or the day after the closure it falls in.

    Overlapping and adjacent periods count as one closure, so 1-15 and 16-31 August leave on
    1 September.
    """
    for period in merge_periods(closed):
        if period.start <= ordered_on <= period.end:
            return period.end + timedelta(days=1)
    return ordered_on


@dataclass(frozen=True)
class ClosureNotice:
    """What the neutral notice says: the merged closed period and the first dispatch day."""

    start: date
    end: date
    dispatch_on: date


# A notice starts at most 60 days ahead (`notice_days`), and later periods may chain onto the
# one shown, so the notice looks this far ahead for periods to merge.
NOTICE_LOOKAHEAD_DAYS = 730


def closure_notice_for(
    rules: Sequence[tuple[ClosureRule, int]], today: date
) -> ClosureNotice | None:
    """The notice to show on `today` for `(rule, notice_days)` pairs, or None.

    A period shows from `notice_days` before its start until its end. Periods that overlap or
    touch show as one merged period, visible while any of its parts is; the first such period
    that has not ended is the one shown.
    """
    window_end = today + timedelta(days=NOTICE_LOOKAHEAD_DAYS)
    parts: list[tuple[ClosedPeriod, int]] = [
        (period, days)
        for rule, days in rules
        for period in expand_closures([rule], today, window_end)
    ]
    for merged in merge_periods([period for period, _ in parts]):
        if merged.end < today:
            continue
        visible = any(
            period.start - timedelta(days=days) <= today <= period.end
            for period, days in parts
            if merged.start <= period.start and period.end <= merged.end
        )
        if visible:
            return ClosureNotice(merged.start, merged.end, merged.end + timedelta(days=1))
    return None


def delivery_window(dispatch_on: date, min_days: int, max_days: int) -> tuple[date, date]:
    """The earliest and latest delivery date for a method that takes `min_days` to `max_days`
    counted from the dispatch date."""
    if min_days < 0 or max_days < min_days:
        raise ValueError("delivery days must satisfy 0 <= min_days <= max_days")
    return dispatch_on + timedelta(days=min_days), dispatch_on + timedelta(days=max_days)


# Google Merchant rate export (SHP.11). The feed (SEO.3) reads these entries instead of rates of
# its own. Left out on purpose, and reported in `MerchantExport.skipped` (with the country) rather
# than dropped silently: a weight no band prices (above the last band under the quote or block
# policy, D-06, or in a gap) and the special areas the postal-code groups cannot express (below).
# Owner decision 2026-12-07: the feed shows what checkout charges. The caller passes the weights of
# the vendors' products (`weights`, kg, variant override else product weight); each gets entries
# priced like `quote_shipping` for that package alone (the band that holds the weight, an area's
# surcharge at the weight itself), so for a product and a destination the feed value is the
# checkout value (never the top of the band).
# Special areas (SHP.14, owner rule "never below checkout"): checkout adds an area's surcharge or
# turns the area into a quote, so each country entry is completed by what checkout does there.
# A surcharged area is its own entry, with the area's postal codes and the surcharged net price
# (the band's cost, then `surcharged_cost` at the weight); free shipping is not offered there, as
# checkout still charges the surcharge. An area the method does not offer (unavailable, blocked,
# quote-only) gives no price: quote-only, unavailable, blocked, and also INDICATIVE, explicit or
# the default of an area without a treatment (checkout stops on a quote there). Its postal codes
# are listed as `not_deliverable_postal_codes` of the country entry, and an entry that lies wholly
# inside such an area is not exported. The one exception mirrors `special_area_treatment`: a zone
# wholly inside an area that is not extra-VAT already prices it, at the normal rate; so does a zone
# of several patterns when the patterns that reach the area lie inside it (zone `41*`+`42*`, area
# `41*`).
# A zone wholly inside several surcharged areas takes the area that `area_precedence` ranks first,
# as checkout does. An area written by province only, a priced area that shares postcodes with any
# other area of the country are skipped for that method and country: a price Merchant cannot show
# faithfully is no price.
# These entries are NET, like every band: Merchant wants what the consumer pays, VAT included,
# and that VAT is the tax engine's (D-03, TAX.17). `shipping` never imports `tax` (spec 01 graph,
# same layer), so `apps.seo.merchant_shipping` turns these entries into the gross feed prices.
SKIP_WORLD: Final = "world_zone"
SKIP_PROVINCES: Final = "province_zone"
SKIP_CARRIER_INACTIVE: Final = "carrier_inactive"
SKIP_NO_BANDS: Final = "no_bands"
SKIP_AREA_PROVINCE: Final = "area_province"  # an area by province only has no postal codes
SKIP_WEIGHT_NOT_PRICED: Final = "weight_not_priced"  # a weight with no band price (quote, gap)
SKIP_AREA_OVERLAP: Final = "area_overlap"  # a priced area overlaps another area or the zone
SKIP_AREA_NOT_OFFERED: Final = "area_not_offered"  # the whole entry lies in an area not offered


@dataclass(frozen=True)
class MerchantShipping:
    """One Merchant `shipping` entry: a price for a country (and postal-code groups) and a weight
    band of one method. `postal_codes` use Merchant's forms (`12345`, `12345-12399`, `123*`);
    empty means the whole country. `not_deliverable_postal_codes` are the codes of the country
    the method does not serve (an area it refuses or quotes); `area_code` names the special area
    of a surcharged entry, empty for a normal one."""

    vendor_id: int
    method_key: str
    country: str
    postal_codes: tuple[str, ...]
    service: str
    price_net: Decimal  # what checkout charges for `weight_kg` alone, net of VAT; never publish it
    currency: str
    min_weight_kg: Decimal
    max_weight_kg: Decimal | None
    weight_kg: Decimal  # the weight priced (a product's), inside the band above
    min_transit_days: int | None
    max_transit_days: int | None
    free_above: (
        Decimal | None
    )  # the gross threshold, as stored and as checkout compares it (SHP.17)
    ship_from: str
    not_deliverable_postal_codes: tuple[str, ...] = ()
    area_code: str = ""
    # The parsed form of `postal_codes`, same order, so the feed adapter never re-parses Merchant's
    # text (a range and a postcode with a dash look alike there).
    patterns: tuple[PostcodePattern, ...] = field(default=(), compare=False)
    # The method's free-shipping threshold, the gross one of SHP.17 (area entries too, unlike
    # `free_above`) and what checkout charges, net, once a package reaches it
    # (`free_shipping_applies`): 0.00, or in a surcharged area the surcharge on a base of 0.00.
    # Both None for a method without a threshold. The feed prices an item with them (SEO.3).
    goods_threshold: Decimal | None = None
    price_net_free: Decimal | None = None


@dataclass(frozen=True)
class SkippedMethod:
    """A method (or one country of it, when `country` is set) left out of the export."""

    vendor_id: int
    method_key: str
    reason: str
    country: str = ""
    detail: str = ""  # what else is left out with it, e.g. the product without a weight


@dataclass(frozen=True)
class MerchantExport:
    entries: tuple[MerchantShipping, ...]
    skipped: tuple[SkippedMethod, ...] = ()


def _merchant_postcode(pattern: PostcodePattern) -> str:
    if pattern.kind == "range":
        return f"{pattern.low}-{pattern.high}"
    return f"{pattern.low}*" if pattern.kind == "prefix" else pattern.low


def _skip_reason(method: MethodSnap) -> str:
    if not method.carrier_active:
        return SKIP_CARRIER_INACTIVE
    if not method.bands:
        return SKIP_NO_BANDS
    if method.zone.is_world:
        return SKIP_WORLD
    if method.zone.states:
        return SKIP_PROVINCES
    return ""


def _interval(pattern: PostcodePattern) -> tuple[str, str]:
    """The span of normalised postcodes a pattern can match, as a string interval (a bit wider
    than the pattern, never narrower)."""
    top = "\U0010ffff"
    if pattern.kind == "exact":
        return pattern.low, pattern.low
    return pattern.low, (pattern.high or pattern.low) + top


def patterns_may_overlap(left: Sequence[PostcodePattern], right: Sequence[PostcodePattern]) -> bool:
    """True when some postcode may match a pattern of both lists (conservative: a false alarm is
    possible, a miss is not)."""
    for first in left:
        for second in right:
            (a_low, a_high), (b_low, b_high) = _interval(first), _interval(second)
            if a_low <= b_high and b_low <= a_high:
                return True
    return False


@dataclass(frozen=True)
class _AreaEntry:
    area: SpecialAreaSnap
    treatment: AreaTreatment
    patterns: tuple[PostcodePattern, ...]


@dataclass(frozen=True)
class _AreaPlan:
    """What the special areas do to one method's entries of one country."""

    reason: str = ""  # the whole country is skipped for this reason
    not_deliverable: tuple[PostcodePattern, ...] = ()
    whole: AreaTreatment | None = None  # the zone lies inside a surcharged area
    area_entries: tuple[_AreaEntry, ...] = ()


def _band_extra_cost(band: BandSnap, treatment: AreaTreatment) -> Decimal:
    """The surcharged net price of a band for a package of no weight: what the surcharge adds
    whatever the weight. A per-kg surcharge adds its amount per kg at every weight above 0."""
    return surcharged_cost(band.price, ZERO_AMOUNT, treatment)


def _surcharge_is_free(treatment: AreaTreatment, bands: Iterable[BandSnap]) -> bool:
    """True when the area's surcharge adds nothing to any band at any weight."""
    if treatment.surcharge_type == PER_KG and treatment.surcharge:
        return False
    return all(_band_extra_cost(band, treatment) == band.price for band in bands)


def _zone_prices_area_itself(
    zone_patterns: Sequence[PostcodePattern], area_patterns: Sequence[PostcodePattern]
) -> bool:
    """True when every zone postcode in the area is matched only by zone patterns inside the area:
    checkout (`zone_within_area` looks at the patterns that match the address) then prices the area
    at the normal rate, whatever the zone's other patterns are. A zone pattern that is not inside
    but may overlap the area keeps the default (a quote), as does a zone with no pattern."""
    inside = [p for p in zone_patterns if _pattern_within(p, area_patterns)]
    rest = [p for p in zone_patterns if p not in inside]
    return bool(inside) and not patterns_may_overlap(rest, area_patterns)


def _area_plan(
    method: MethodSnap,
    country: str,
    zone_patterns: Sequence[PostcodePattern],
    areas: Sequence[SpecialAreaSnap],
) -> _AreaPlan:
    not_deliverable: list[PostcodePattern] = []
    priced: list[_AreaEntry] = []
    whole_areas: dict[str, AreaTreatment] = {}  # surcharged areas that hold the whole zone
    inside_areas: list[SpecialAreaSnap] = []  # every area that holds the whole zone
    for area in sorted(areas, key=lambda a: a.code):
        if country not in area.countries:
            continue
        patterns = tuple(p for p in area.parsed_patterns if p.country in ("", country))
        inside = bool(zone_patterns) and all(_pattern_within(p, patterns) for p in zone_patterns)
        if (
            zone_patterns
            and patterns
            and not inside
            and not patterns_may_overlap(zone_patterns, patterns)
        ):
            continue  # the zone never reaches this area: it cannot change the country's entries
        if inside:
            inside_areas.append(area)
        treatment = method.treatments.get(area.code)
        if treatment is None:
            if area.kind != EXTRA_VAT and _zone_prices_area_itself(zone_patterns, patterns):
                continue  # the zone prices the area itself (`special_area_treatment`): normal rate
            treatment = DEFAULT_AREA_TREATMENT  # an indicative cost subject to quote
        if treatment.mode != SURCHARGE:  # only a surcharged rate is a price checkout honours
            if not patterns:
                return _AreaPlan(reason=SKIP_AREA_PROVINCE)
            if inside:
                return _AreaPlan(reason=SKIP_AREA_NOT_OFFERED)
            not_deliverable.extend(patterns)
            continue
        if not treatment.extra_days and _surcharge_is_free(treatment, method.bands):
            continue  # the same price and the same transit days as the method's own
        if not patterns:
            return _AreaPlan(reason=SKIP_AREA_PROVINCE)
        if zone_patterns and not inside:
            return _AreaPlan(reason=SKIP_AREA_OVERLAP)  # disjoint areas were skipped above
        if inside:
            whole_areas[area.code] = treatment
            continue
        priced.append(_AreaEntry(area, treatment, patterns))
    whole: AreaTreatment | None = None
    if whole_areas:
        # Every inside area holds every postcode of the zone, so checkout gives them all to the
        # same area: the one with the best precedence (`area_precedence`), no probe needed.
        winner = min(inside_areas, key=lambda a: area_precedence(a, Specificity.POSTCODE))
        whole = whole_areas.get(winner.code)
    for entry in priced:
        # Checkout gives a postcode to one area (`resolve_special_area`), whatever its treatment:
        # a priced area that shares postcodes with any other area of the country is not faithful.
        for other in areas:
            if other.code == entry.area.code or country not in other.countries:
                continue
            other_patterns = tuple(p for p in other.parsed_patterns if p.country in ("", country))
            if patterns_may_overlap(entry.patterns, other_patterns):
                return _AreaPlan(reason=SKIP_AREA_OVERLAP)
    return _AreaPlan(
        not_deliverable=tuple(not_deliverable), whole=whole, area_entries=tuple(priced)
    )


def unit_weight_kg(weight_kg: Decimal) -> Decimal:
    """The weight of a package of one unit as checkout sees it (`VendorPackage.weight_kg`): kg to
    3 decimals, half up. The feed and the export both go through it, so they agree on the key."""
    return weight_kg.quantize(_THOUSANDTH, rounding=ROUND_HALF_UP)


def merchant_shipping(
    methods: Iterable[MethodSnap],
    *,
    currency: str,
    ship_from: str,
    areas: Iterable[SpecialAreaSnap] = (),
    weights: Mapping[int, Iterable[Decimal]] | None = None,
    default_over_max_weight: str = QUOTE,
) -> MerchantExport:
    """The Merchant `shipping` entries of `methods`: per country of the method's zone (its
    countries and its groups' members), the zone's postal-code groups for that country, and one
    entry per product weight (`weights`: vendor id to the weights of its products, kg) at what
    `quote_shipping` charges for that package alone (net of VAT: the gross step is
    `apps.seo.merchant_shipping`), completed by the special `areas` (see the notes above). A
    weight of 0 or less, or one no band prices, gets no entry and the country is reported.
    `ship_from` is the platform country (`current_operator()`), passed by the caller; this stays
    pure. Deterministic whatever the order of `methods` and `areas`."""
    area_list = list(areas)
    by_vendor = {
        vendor: sorted({unit_weight_kg(w) for w in values})
        for vendor, values in (weights or {}).items()
    }
    entries: list[MerchantShipping] = []
    skipped: list[SkippedMethod] = []
    for method in sorted(methods, key=lambda m: (m.vendor_id, m.key)):
        reason = _skip_reason(method)
        if reason:
            skipped.append(SkippedMethod(method.vendor_id, method.key, reason))
            continue
        zone = method.zone
        priced: list[tuple[Decimal, BandSnap]] = []
        unpriced = False
        for weight in by_vendor.get(method.vendor_id, []):
            band = _band_for(method, weight, default_over_max_weight) if weight > 0 else NO_BAND
            if isinstance(band, BandSnap):
                priced.append((weight, band))
            else:
                unpriced = True
        for country in sorted(zone.countries | zone.group_countries):
            patterns = tuple(p for p in zone.parsed_patterns if p.country in ("", country))
            if zone.parsed_patterns and not patterns:
                continue
            plan = _area_plan(method, country, patterns, area_list)
            if plan.reason:
                skipped.append(SkippedMethod(method.vendor_id, method.key, plan.reason, country))
                continue
            if unpriced:
                skipped.append(
                    SkippedMethod(method.vendor_id, method.key, SKIP_WEIGHT_NOT_PRICED, country)
                )
            blocked = tuple(_merchant_postcode(p) for p in plan.not_deliverable)

            def entry(
                weight: Decimal,
                band: BandSnap,
                *,
                postal_patterns: tuple[PostcodePattern, ...],
                treatment: AreaTreatment | None,
                area_code: str = "",
                method: MethodSnap = method,
                country: str = country,
                blocked: tuple[str, ...] = (),
            ) -> MerchantShipping:
                price, low, high = band.price, method.min_delivery_days, method.max_delivery_days
                threshold = goods_threshold = method.free_shipping_threshold
                free: Decimal | None = None
                if goods_threshold is not None:  # as `_price_method`: a base of 0.00
                    free = ZERO_AMOUNT
                    if treatment is not None:
                        free = surcharged_cost(ZERO_AMOUNT, weight, treatment)
                if treatment is not None:
                    price = surcharged_cost(band.price, weight, treatment)
                    low = None if low is None else low + treatment.extra_days
                    high = None if high is None else high + treatment.extra_days
                    threshold = None  # checkout still charges the surcharge when goods are free
                return MerchantShipping(
                    vendor_id=method.vendor_id,
                    method_key=method.key,
                    country=country,
                    postal_codes=tuple(_merchant_postcode(p) for p in postal_patterns),
                    patterns=postal_patterns,
                    service=method.key,
                    price_net=price.quantize(_CENT, rounding=ROUND_HALF_UP),
                    currency=currency,
                    min_weight_kg=band.from_kg,
                    max_weight_kg=band.to_kg,
                    weight_kg=weight,
                    min_transit_days=low,
                    max_transit_days=high,
                    free_above=threshold,
                    ship_from=ship_from,
                    not_deliverable_postal_codes=blocked,
                    area_code=area_code,
                    goods_threshold=goods_threshold,
                    price_net_free=free,
                )

            entries.extend(
                entry(weight, band, postal_patterns=patterns, treatment=plan.whole, blocked=blocked)
                for weight, band in priced
            )
            for area_entry in plan.area_entries:
                entries.extend(
                    entry(
                        weight,
                        band,
                        postal_patterns=area_entry.patterns,
                        treatment=area_entry.treatment,
                        area_code=area_entry.area.code,
                    )
                    for weight, band in priced
                )
    return MerchantExport(tuple(entries), tuple(skipped))


# A chain of closures may run past the first look-ahead: the dispatch date follows it this far at
# most (two yearly ranges that cover the whole year would never end).
MAX_DISPATCH_LOOKAHEAD_DAYS = 3660


def dispatch_date_for(rules: Sequence[ClosureRule], ordered_on: date) -> date:
    """`earliest_dispatch_date` over the periods of `rules`, looking further ahead while the
    closure that holds `ordered_on` reaches the end of the window, up to the cap."""
    window_end = ordered_on + timedelta(days=NOTICE_LOOKAHEAD_DAYS)
    limit = ordered_on + timedelta(days=MAX_DISPATCH_LOOKAHEAD_DAYS)
    while True:
        periods = expand_closures(rules, ordered_on, window_end)
        dispatch = earliest_dispatch_date(ordered_on, periods)
        # Ending before the window does, the chain is whole: a touching period starts in it.
        if dispatch <= window_end or window_end >= limit:
            return dispatch
        window_end = min(limit, dispatch + timedelta(days=NOTICE_LOOKAHEAD_DAYS))


@dataclass(frozen=True)
class ClosureOutlook:
    """A vendor's schedule seen on one day: the notice to show and the first dispatch day."""

    notice: ClosureNotice | None
    dispatch_on: date


def closure_outlook(rules: Sequence[tuple[ClosureRule, int]], today: date) -> ClosureOutlook:
    """The notice and the dispatch date from the same `(rule, notice_days)` pairs, so the page
    and the checkout never disagree. The notice's period runs to the end of its whole chain."""
    bare = [rule for rule, _ in rules]
    notice = closure_notice_for(rules, today)
    if notice is not None:
        leaves = dispatch_date_for(bare, notice.start)
        notice = ClosureNotice(notice.start, leaves - timedelta(days=1), leaves)
    return ClosureOutlook(notice, dispatch_date_for(bare, today))


# --- Quotes (SHP.9): states, expiry, vendor input, discount split, fingerprint ------------------
# Pure rules of spec 06 §Quotes. The models and the services that use them live in `apps.orders`,
# because a quote hangs on an order and shipping never imports orders.


class QuoteState(StrEnum):
    REQUESTED = "quote_requested"
    PARTIAL = "quote_partial"
    READY = "quote_ready"
    REVISION = "quote_revision"
    AWAITING_PAYMENT = "awaiting_payment"
    PAID = "paid"
    EXPIRED = "expired"


QUOTE_TRANSITIONS: Final[Mapping[QuoteState, frozenset[QuoteState]]] = {
    QuoteState.REQUESTED: frozenset({QuoteState.PARTIAL, QuoteState.READY, QuoteState.EXPIRED}),
    QuoteState.PARTIAL: frozenset({QuoteState.READY, QuoteState.EXPIRED}),
    QuoteState.READY: frozenset(
        {QuoteState.REVISION, QuoteState.AWAITING_PAYMENT, QuoteState.EXPIRED}
    ),
    QuoteState.REVISION: frozenset({QuoteState.READY, QuoteState.EXPIRED}),
    QuoteState.AWAITING_PAYMENT: frozenset({QuoteState.PAID}),
    QuoteState.PAID: frozenset(),
    QuoteState.EXPIRED: frozenset(),
}
# The states a quote can still run out in. The spec diagram draws the arrow from requested and
# ready; partial and revision are the same waiting, so they expire too (flagged for the owner).
QUOTE_OPEN_STATES: Final = frozenset(
    {QuoteState.REQUESTED, QuoteState.PARTIAL, QuoteState.READY, QuoteState.REVISION}
)
QUOTE_EXPIRY_HOURS: Final = 168
QUOTE_NOTE_MAX: Final = 500


class IllegalQuoteTransition(ValueError):
    """A quote state change the diagram has no arrow for."""


class InvalidQuote(ValueError):
    """A vendor quote or an expiry that breaks a rule of the quote flow."""


def check_quote_transition(source: QuoteState, target: QuoteState) -> None:
    if target not in QUOTE_TRANSITIONS[source]:
        raise IllegalQuoteTransition(f"a quote cannot go from {source.value!r} to {target.value!r}")


def state_after_quote(state: QuoteState, *, quoted: int, vendors: int) -> QuoteState:
    """The state once a vendor has saved a quote: `quoted` of `vendors` packages now have one.
    A quote after sending is a revision; before, the request is partial until every vendor has
    quoted. An unquoted request is never payable: only `ready` leads to payment."""
    if state is QuoteState.READY:
        target = QuoteState.REVISION
    elif state is QuoteState.REVISION:
        # every package already has a quote: only sending leads back to ready (new token,
        # revision +1), so an edit in a revision never makes the old link valid again
        target = QuoteState.REVISION
    elif state in (QuoteState.REQUESTED, QuoteState.PARTIAL):
        target = QuoteState.READY if quoted >= vendors else QuoteState.PARTIAL
    else:
        raise IllegalQuoteTransition(f"a quote cannot be entered in state {state.value!r}")
    if target is not state:
        check_quote_transition(state, target)
    return target


def quote_expiry(start: datetime, hours: int = QUOTE_EXPIRY_HOURS) -> datetime:
    if hours <= 0:
        raise InvalidQuote("a quote link must stay valid for at least one hour")
    return start + timedelta(hours=hours)


def quote_expired(state: QuoteState, expires_at: datetime, now: datetime) -> bool:
    """True when an open quote has reached its expiry instant. Paid and closed ones never do."""
    return state in QUOTE_OPEN_STATES and now >= expires_at


def link_is_valid(
    state: QuoteState,
    *,
    link_revision: int,
    current_revision: int,
    expires_at: datetime,
    used: bool,
    now: datetime,
) -> bool:
    """The state half of `open_quote_link`: a link opens a `ready` quote, once, at its own
    revision, before it expires. An edit after sending (`revision`) invalidates the old link."""
    return (
        state is QuoteState.READY
        and not used
        and link_revision == current_revision
        and now < expires_at
    )


@dataclass(frozen=True)
class VendorQuote:
    shipping: Decimal
    discount: Decimal
    note: str


def _money(value: Decimal) -> Decimal:
    if not value.is_finite():
        raise InvalidQuote("an amount must be a finite number")
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def validate_vendor_quote(
    shipping: Decimal, discount: Decimal, note: str, *, goods_total: Decimal
) -> VendorQuote:
    """A vendor quotes its own package: shipping net >= 0, discount between 0 and the vendor's
    goods total, note up to 500 characters. Amounts round half up to the cent."""
    ship, disc = _money(shipping), _money(discount)
    text = note.strip()
    if ship < 0:
        raise InvalidQuote("the shipping cannot be negative")
    if disc < 0:
        raise InvalidQuote("the discount cannot be negative")
    if disc > _money(goods_total):
        raise InvalidQuote("the discount cannot be above the goods total of the package")
    if len(text) > QUOTE_NOTE_MAX:
        raise InvalidQuote(f"the note can have at most {QUOTE_NOTE_MAX} characters")
    return VendorQuote(ship, disc, text)


def split_discount(line_totals: Sequence[Decimal], discount: Decimal) -> list[Decimal]:
    """The discount shared over the lines in proportion to their totals, each share rounded half
    up; the rounding remainder goes on the last line. Shares add up to the discount, and none is
    negative or above its line: what the last line cannot take (or would have to give back) is
    moved to the earlier ones, the nearest first."""
    total = sum(line_totals, Decimal(0))
    disc = _money(discount)
    if disc < 0 or disc > total:
        raise InvalidQuote("the discount must be between zero and the lines total")
    if not line_totals:
        return []
    if total == 0:
        return [Decimal("0.00")] * len(line_totals)
    shares = [_money(disc * line / total) for line in line_totals[:-1]] + [Decimal("0.00")]
    left = disc - sum(shares, Decimal(0))
    for i in reversed(range(len(shares))):
        move = min(max(left, -shares[i]), line_totals[i] - shares[i])
        shares[i] += move
        left -= move
    if left:  # amounts finer than a cent: never share out less or more than the discount
        raise InvalidQuote("the discount cannot be shared over the lines")
    return shares


def quote_fingerprint(address: Mapping[str, str], lines: Iterable[tuple[str, int, Decimal]]) -> str:
    """A hash of the delivery address and the lines `(sku, quantity, unit net)`. If either changes
    the request cannot be paid; the quoted shipping and discount are not part of it."""
    payload = {
        "address": {str(k): str(v).strip() for k, v in sorted(address.items())},
        "lines": sorted([sku, int(qty), str(_money(unit))] for sku, qty, unit in lines),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


# --- The daily health check (SHP.8): seven pure checks over plain facts ------------------------
#
# The services read the configuration and hand ids and names to these functions; each returns its
# findings in a stable order. Everything is keyed on database ids (`Finding.ref`), never on names:
# two vendors with the same display name stay two findings. Names are for display only and a
# finding never carries personal data.
#
# 1. vendors_without_zones: active vendors with no shipping method in any zone;
# 2. uncovered_countries: required (EU) countries no zone with a method covers;
# 3. empty_bands: methods without a single weight band;
# 4. band_gaps: methods whose weight bands leave a gap between them or below the first;
# 5. products_without_weight: published products with no weight (no rate is possible);
# 6. inactive_vendor_zones: vendors that are not active but still have methods;
# 7. no_default_method: a vendor and zone with methods and none marked as the default.

VENDORS_WITHOUT_ZONES: Final = "vendors_without_zones"
UNCOVERED_COUNTRIES: Final = "uncovered_countries"
EMPTY_BANDS: Final = "empty_bands"
BAND_GAPS: Final = "band_gaps"
PRODUCTS_WITHOUT_WEIGHT: Final = "products_without_weight"
INACTIVE_VENDOR_ZONES: Final = "inactive_vendor_zones"
NO_DEFAULT_METHOD: Final = "no_default_method"

#: The seven checks, in the order of the report.
HEALTH_CHECKS: Final = (
    VENDORS_WITHOUT_ZONES,
    UNCOVERED_COUNTRIES,
    EMPTY_BANDS,
    BAND_GAPS,
    PRODUCTS_WITHOUT_WEIGHT,
    INACTIVE_VENDOR_ZONES,
    NO_DEFAULT_METHOD,
)


@dataclass(frozen=True)
class Finding:
    """One problem: the check, a stable `ref` built from ids (`vendor:12`, `method:5`,
    `country:XX`), the name to show and an optional detail."""

    check: str
    ref: str
    subject: str
    detail: str = ""


@dataclass(frozen=True)
class VendorRef:
    pk: int
    name: str


@dataclass(frozen=True)
class ProductRef:
    pk: int
    sku: str
    vendor_name: str


@dataclass(frozen=True)
class MethodFacts:
    """A shipping method as the checks see it. `bands` are (from_kg, to_kg) pairs, `to_kg` None
    for no upper limit."""

    pk: int
    vendor_id: int
    vendor_name: str
    zone_id: int
    zone_code: str
    key: str
    is_default: bool
    bands: tuple[tuple[Decimal, Decimal | None], ...] = ()

    @property
    def label(self) -> str:
        return f"{self.vendor_name} / {self.zone_code} / {self.key}"


@dataclass(frozen=True)
class ZoneCoverage:
    """The countries a zone with at least one method covers whole (no postcode or province
    narrowing), groups expanded; `*` (the world) covers every country."""

    countries: frozenset[str]

    @property
    def is_world(self) -> bool:
        return WORLD in self.countries


@dataclass(frozen=True)
class HealthReport:
    findings: tuple[Finding, ...]

    @property
    def ok(self) -> bool:
        return not self.findings

    def counts(self) -> dict[str, int]:
        """Findings per check, every check present (0 when clean)."""
        counts = dict.fromkeys(HEALTH_CHECKS, 0)
        for finding in self.findings:
            counts[finding.check] += 1
        return counts

    def of(self, check: str) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.check == check)


def vendors_without_zones(
    active_vendors: Iterable[VendorRef], vendor_ids_with_methods: Collection[int]
) -> list[Finding]:
    """Check 1: active vendors that own no method."""
    return [
        Finding(VENDORS_WITHOUT_ZONES, f"vendor:{v.pk}", v.name)
        for v in sorted(active_vendors, key=lambda v: (v.name, v.pk))
        if v.pk not in vendor_ids_with_methods
    ]


def uncovered_countries(required: Iterable[str], coverage: Iterable[ZoneCoverage]) -> list[Finding]:
    """Check 2: each `required` country (the EU-27) that no zone covers."""
    zones = list(coverage)
    if any(zone.is_world for zone in zones):
        return []
    covered: frozenset[str] = frozenset().union(*(zone.countries for zone in zones))
    return [
        Finding(UNCOVERED_COUNTRIES, f"country:{code}", code)
        for code in sorted(set(required) - covered)
    ]


def _method_order(method: MethodFacts) -> tuple[str, int]:
    return method.label, method.pk


def empty_bands(methods: Iterable[MethodFacts]) -> list[Finding]:
    """Check 3: methods with no weight band at all."""
    return [
        Finding(EMPTY_BANDS, f"method:{m.pk}", m.label)
        for m in sorted(methods, key=_method_order)
        if not m.bands
    ]


def band_gap_ranges(
    bands: Sequence[tuple[Decimal, Decimal | None]],
) -> list[tuple[Decimal, Decimal | None]]:
    """The weight ranges (low, high) no band covers, from 0 up to the end of the last band.
    Bands are (from, to], so equal bounds are contiguous."""
    gaps: list[tuple[Decimal, Decimal | None]] = []
    reach = Decimal(0)  # everything up to here is covered
    for low, high in sorted(bands, key=lambda band: band[0]):
        if low > reach:
            gaps.append((reach, low))
        if high is None:
            return gaps
        reach = max(reach, high)
    return gaps


def _plain(weight: Decimal | None) -> str:
    """A weight without trailing zeros and without an exponent: `2.000` -> `2`."""
    return "" if weight is None else format(weight.normalize(), "f")


def band_gaps(methods: Iterable[MethodFacts]) -> list[Finding]:
    """Check 4: methods whose bands leave uncovered weights: the first band must start at 0 and
    each band must start where the previous one ends. A last band with an upper limit is not a
    gap (the over-band policy handles it). A method without bands is check 3's."""
    findings = []
    for method in sorted(methods, key=_method_order):
        gaps = band_gap_ranges(method.bands)
        if gaps:
            detail = ", ".join(f"{_plain(low)}-{_plain(high)}" for low, high in gaps)
            findings.append(Finding(BAND_GAPS, f"method:{method.pk}", method.label, detail))
    return findings


def products_without_weight(products: Iterable[ProductRef]) -> list[Finding]:
    """Check 5: published products whose weight is missing or zero."""
    return [
        Finding(PRODUCTS_WITHOUT_WEIGHT, f"product:{p.pk}", p.sku, p.vendor_name)
        for p in sorted(products, key=lambda p: (p.vendor_name, p.sku, p.pk))
    ]


def inactive_vendor_zones(
    methods: Iterable[MethodFacts], active_vendor_ids: Collection[int]
) -> list[Finding]:
    """Check 6: vendors with methods that are not active; the detail lists their zones."""
    zones: dict[int, set[str]] = {}
    names: dict[int, str] = {}
    for method in methods:
        if method.vendor_id not in active_vendor_ids:
            zones.setdefault(method.vendor_id, set()).add(method.zone_code)
            names[method.vendor_id] = method.vendor_name
    return [
        Finding(INACTIVE_VENDOR_ZONES, f"vendor:{pk}", names[pk], ", ".join(sorted(codes)))
        for pk, codes in sorted(zones.items(), key=lambda item: (names[item[0]], item[0]))
    ]


def no_default_method(methods: Iterable[MethodFacts]) -> list[Finding]:
    """Check 7: each vendor and zone with methods where none is the default. (The database
    allows at most one; "exactly one" is checked here.)"""
    pairs: dict[tuple[int, int], list[MethodFacts]] = {}
    for method in methods:
        pairs.setdefault((method.vendor_id, method.zone_id), []).append(method)
    missing = [group[0] for group in pairs.values() if not any(m.is_default for m in group)]
    return [
        Finding(
            NO_DEFAULT_METHOD,
            f"vendor-zone:{m.vendor_id}:{m.zone_id}",
            f"{m.vendor_name} / {m.zone_code}",
        )
        for m in sorted(missing, key=lambda m: (m.vendor_name, m.zone_code, m.vendor_id, m.zone_id))
    ]
