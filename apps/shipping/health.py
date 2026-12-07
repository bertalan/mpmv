"""SHP.8: the seven checks of the daily shipping health check, as pure functions (no ORM).

The services read the shipping configuration (`health_services`) and hand plain values to these
functions; each returns the findings it makes, in a stable order. A finding never carries
personal data: vendors and products are named by display name and SKU only.

The seven checks (spec 06 "Management tools", plus the default-method rule the SHP.12 database
constraint cannot enforce):

1. `vendors_without_zones`: active vendors with no shipping method in any zone;
2. `uncovered_countries`: EU countries no zone with a method covers;
3. `empty_bands`: methods without a single weight band;
4. `band_gaps`: methods whose weight bands leave a gap between them or below the first;
5. `products_without_weight`: published products with no weight (no shipping rate possible);
6. `inactive_vendor_zones`: vendors that are not active but still have methods in a zone;
7. `no_default_method`: a vendor and zone with methods and none marked as the default.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

VENDORS_WITHOUT_ZONES: Final = "vendors_without_zones"
UNCOVERED_COUNTRIES: Final = "uncovered_countries"
EMPTY_BANDS: Final = "empty_bands"
BAND_GAPS: Final = "band_gaps"
PRODUCTS_WITHOUT_WEIGHT: Final = "products_without_weight"
INACTIVE_VENDOR_ZONES: Final = "inactive_vendor_zones"
NO_DEFAULT_METHOD: Final = "no_default_method"

#: The seven checks, in the order of the report.
CHECKS: Final = (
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
    """One problem: the check that found it, what it is about and the detail (may be empty)."""

    check: str
    subject: str
    detail: str = ""


@dataclass(frozen=True)
class MethodFacts:
    """A shipping method as the checks see it. `bands` are (from_kg, to_kg) pairs, `to_kg` None
    for no upper limit."""

    vendor: str
    zone: str
    key: str
    is_default: bool
    bands: tuple[tuple[Decimal, Decimal | None], ...] = ()

    @property
    def label(self) -> str:
        return f"{self.vendor} / {self.zone} / {self.key}"


@dataclass(frozen=True)
class ZoneCoverage:
    """The countries a zone with at least one method covers whole (no postcode or province
    narrowing), groups expanded; `*` (the world) covers every country."""

    countries: frozenset[str]

    @property
    def is_world(self) -> bool:
        return "*" in self.countries


@dataclass(frozen=True)
class HealthReport:
    findings: tuple[Finding, ...]

    @property
    def ok(self) -> bool:
        return not self.findings

    def counts(self) -> dict[str, int]:
        """Findings per check, every check present (0 when clean)."""
        counts = dict.fromkeys(CHECKS, 0)
        for finding in self.findings:
            counts[finding.check] += 1
        return counts

    def of(self, check: str) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.check == check)


def vendors_without_zones(
    active_vendors: Iterable[str], vendors_with_methods: Collection[str]
) -> list[Finding]:
    """Check 1: active vendors (by name) that appear in no method."""
    return [
        Finding(VENDORS_WITHOUT_ZONES, name)
        for name in sorted(set(active_vendors) - set(vendors_with_methods))
    ]


def uncovered_countries(required: Iterable[str], coverage: Iterable[ZoneCoverage]) -> list[Finding]:
    """Check 2: each `required` country (the EU-27) that no zone covers."""
    zones = list(coverage)
    if any(zone.is_world for zone in zones):
        return []
    covered = frozenset().union(*(zone.countries for zone in zones))
    return [Finding(UNCOVERED_COUNTRIES, code) for code in sorted(set(required) - covered)]


def empty_bands(methods: Iterable[MethodFacts]) -> list[Finding]:
    """Check 3: methods with no weight band at all."""
    return [Finding(EMPTY_BANDS, m.label) for m in sorted(methods, key=_label) if not m.bands]


def band_gaps(methods: Iterable[MethodFacts]) -> list[Finding]:
    """Check 4: methods whose bands leave uncovered weights: the first band must start at 0 and
    each band must start where the previous one ends (bands are (from, to], so equal bounds are
    contiguous). A last band with an upper limit is not a gap: the over-band policy handles it.
    A method without bands is check 3's, not reported here."""
    findings = []
    for method in sorted(methods, key=_label):
        gaps = band_gap_ranges(method.bands)
        if gaps:
            detail = ", ".join(
                f"{low}-{high}" if high is not None else f"{low}+" for low, high in gaps
            )
            findings.append(Finding(BAND_GAPS, method.label, detail))
    return findings


def band_gap_ranges(
    bands: Sequence[tuple[Decimal, Decimal | None]],
) -> list[tuple[Decimal, Decimal | None]]:
    """The weight ranges (low, high) no band covers, from 0 up to the end of the last band."""
    gaps: list[tuple[Decimal, Decimal | None]] = []
    reach = Decimal(0)  # everything up to here is covered
    for low, high in sorted(bands, key=lambda band: band[0]):
        if low > reach:
            gaps.append((reach, low))
        if high is None:
            return gaps
        reach = max(reach, high)
    return gaps


def products_without_weight(products: Iterable[tuple[str, str]]) -> list[Finding]:
    """Check 5: published products as (vendor name, SKU) whose weight is missing or zero."""
    return [Finding(PRODUCTS_WITHOUT_WEIGHT, sku, vendor) for vendor, sku in sorted(products)]


def inactive_vendor_zones(
    vendors_with_methods: Mapping[str, Collection[str]], active_vendors: Collection[str]
) -> list[Finding]:
    """Check 6: vendors with methods that are not active; detail lists their zones."""
    return [
        Finding(INACTIVE_VENDOR_ZONES, vendor, ", ".join(sorted(set(zones))))
        for vendor, zones in sorted(vendors_with_methods.items())
        if vendor not in active_vendors
    ]


def no_default_method(methods: Iterable[MethodFacts]) -> list[Finding]:
    """Check 7: each vendor and zone with methods where none is the default. (The database
    allows at most one; "exactly one" is checked here.)"""
    by_pair: dict[tuple[str, str], list[MethodFacts]] = {}
    for method in methods:
        by_pair.setdefault((method.vendor, method.zone), []).append(method)
    return [
        Finding(NO_DEFAULT_METHOD, f"{vendor} / {zone}")
        for (vendor, zone), group in sorted(by_pair.items())
        if not any(m.is_default for m in group)
    ]


def _label(method: MethodFacts) -> str:
    return method.label
