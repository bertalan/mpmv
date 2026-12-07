"""SHP.8: the seven pure checks of the shipping health check."""

from decimal import Decimal as D

from apps.shipping import health
from apps.shipping.health import HealthReport, MethodFacts, ZoneCoverage


def method(
    vendor: str = "Vendor A",
    zone: str = "zone-0",
    key: str = "standard",
    *,
    default: bool = True,
    bands: tuple[tuple[D, D | None], ...] = ((D(0), None),),
) -> MethodFacts:
    return MethodFacts(vendor=vendor, zone=zone, key=key, is_default=default, bands=bands)


def subjects(findings: list[health.Finding]) -> list[str]:
    return [f.subject for f in findings]


def test_there_are_seven_distinct_checks() -> None:
    assert len(health.CHECKS) == 7
    assert len(set(health.CHECKS)) == 7


def test_active_vendors_without_a_method_are_reported() -> None:
    found = health.vendors_without_zones(["Vendor B", "Vendor A", "Vendor C"], {"Vendor A"})
    assert subjects(found) == ["Vendor B", "Vendor C"]
    assert {f.check for f in found} == {health.VENDORS_WITHOUT_ZONES}


def test_uncovered_countries_lists_what_no_zone_covers() -> None:
    zones = [ZoneCoverage(frozenset({"AA", "BB"})), ZoneCoverage(frozenset({"CC"}))]
    assert subjects(health.uncovered_countries(["DD", "AA", "CC"], zones)) == ["DD"]


def test_a_world_zone_covers_every_country() -> None:
    assert health.uncovered_countries(["AA", "BB"], [ZoneCoverage(frozenset({"*"}))]) == []


def test_no_zones_leaves_every_country_uncovered() -> None:
    assert subjects(health.uncovered_countries(["BB", "AA"], [])) == ["AA", "BB"]


def test_a_method_without_bands_is_empty_not_gapped() -> None:
    methods = [method(bands=()), method(key="express")]
    assert subjects(health.empty_bands(methods)) == ["Vendor A / zone-0 / standard"]
    assert health.band_gaps(methods) == []


def test_contiguous_bands_have_no_gap() -> None:
    bands = ((D(0), D(2)), (D(2), D(5)), (D(5), None))
    assert health.band_gaps([method(bands=bands)]) == []


def test_a_last_band_with_a_limit_is_not_a_gap() -> None:
    assert health.band_gaps([method(bands=((D(0), D(5)),))]) == []


def test_a_gap_between_bands_is_reported_with_its_range() -> None:
    found = health.band_gaps([method(bands=((D(0), D(2)), (D(3), D(5))))])
    assert [(f.subject, f.detail) for f in found] == [("Vendor A / zone-0 / standard", "2-3")]


def test_a_first_band_above_zero_is_a_gap_from_zero() -> None:
    found = health.band_gaps([method(bands=((D("0.5"), D(5)),))])
    assert [f.detail for f in found] == ["0-0.5"]


def test_band_order_does_not_matter() -> None:
    assert health.band_gaps([method(bands=((D(2), None), (D(0), D(2))))]) == []


def test_products_without_weight_are_listed_by_sku() -> None:
    found = health.products_without_weight([("Vendor B", "SKU-2"), ("Vendor A", "SKU-1")])
    assert [(f.subject, f.detail) for f in found] == [("SKU-1", "Vendor A"), ("SKU-2", "Vendor B")]


def test_inactive_vendors_with_methods_are_reported_with_their_zones() -> None:
    found = health.inactive_vendor_zones(
        {"Vendor A": {"z1"}, "Vendor B": {"z2", "z1"}}, active_vendors={"Vendor A"}
    )
    assert [(f.subject, f.detail) for f in found] == [("Vendor B", "z1, z2")]


def test_a_zone_without_a_default_method_is_reported_once() -> None:
    methods = [
        method(key="a", default=False),
        method(key="b", default=False),
        method(zone="zone-1", key="c", default=True),
    ]
    assert subjects(health.no_default_method(methods)) == ["Vendor A / zone-0"]


def test_the_report_counts_every_check_even_when_clean() -> None:
    report = HealthReport(())
    assert report.ok
    assert report.counts() == dict.fromkeys(health.CHECKS, 0)


def test_the_report_counts_and_filters_findings() -> None:
    found = health.Finding(health.EMPTY_BANDS, "m")
    report = HealthReport((found,))
    assert not report.ok
    assert report.counts()[health.EMPTY_BANDS] == 1
    assert report.of(health.EMPTY_BANDS) == (found,)
    assert report.of(health.BAND_GAPS) == ()
