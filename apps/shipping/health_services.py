"""SHP.8: reads the shipping configuration and runs the pure checks of `health`.

Read-only. The published-products check needs the catalog, which `shipping` never imports, so the
caller (the `cart` integration layer) passes the products without a weight in.
"""

from collections.abc import Iterable

from django.db.models import Q

from apps.core.countries import EU_MEMBER_STATES
from apps.vendors.models import Vendor

from . import health
from .models import CountryGroup, ShippingMethod, ShippingZone


def _vendor_name(vendor: Vendor | None) -> str:
    return "platform" if vendor is None else vendor.display_name


def run_health_check(
    products_without_weight: Iterable[tuple[str, str]] = (),
) -> health.HealthReport:
    """Run the seven checks. `products_without_weight` is (vendor name, SKU) of each published
    product with no weight; check 5 reports exactly those."""
    active = {v.pk: v.display_name for v in Vendor.objects.filter(status=Vendor.Status.ACTIVE)}
    methods = list(
        ShippingMethod.objects.select_related("vendor", "zone")
        .prefetch_related("bands")
        .order_by("vendor__display_name", "zone__code", "key")
    )
    facts = [
        health.MethodFacts(
            vendor=method.vendor.display_name,
            zone=method.zone.code,
            key=method.key,
            is_default=method.is_default,
            bands=tuple((b.from_kg, b.to_kg) for b in method.bands.all()),
        )
        for method in methods
    ]
    active_names = set(active.values())
    with_methods: dict[str, set[str]] = {}
    for method in methods:
        with_methods.setdefault(method.vendor.display_name, set()).add(method.zone.code)

    findings = [
        *health.vendors_without_zones(active_names, with_methods),
        *health.uncovered_countries(EU_MEMBER_STATES, _zone_coverage()),
        *health.empty_bands(facts),
        *health.band_gaps(facts),
        *health.products_without_weight(products_without_weight),
        *health.inactive_vendor_zones(with_methods, active_names),
        *health.no_default_method(facts),
    ]
    return health.HealthReport(tuple(findings))


def _zone_coverage() -> list[health.ZoneCoverage]:
    """Zones with a method of an active carrier, narrowed ones left out (they cover part of a
    country only)."""
    zones = list(
        ShippingZone.objects.filter(
            Q(methods__carrier__is_active=True), postcode_patterns=[], states=[]
        ).distinct()
    )
    codes = {code for zone in zones for code in zone.country_groups}
    members = {g.code: frozenset(g.countries) for g in CountryGroup.objects.filter(code__in=codes)}
    return [
        health.ZoneCoverage(
            frozenset(zone.countries).union(
                *(members.get(code, frozenset()) for code in zone.country_groups)
            )
        )
        for zone in zones
    ]
