"""SHP.8: the seven pure checks of the shipping health check."""

from decimal import Decimal as D

from apps.shipping import engine as health
from apps.shipping.engine import (
    HealthReport,
    MethodFacts,
    ProductRef,
    VendorRef,
    ZoneCoverage,
)


def method(
    pk: int = 1,
    vendor_id: int = 1,
    zone_id: int = 1,
    key: str = "standard",
    *,
    vendor: str = "Vendor A",
    default: bool = True,
    bands: tuple[tuple[D, D | None], ...] = ((D(0), None),),
) -> MethodFacts:
    return MethodFacts(
        pk=pk,
        vendor_id=vendor_id,
        vendor_name=vendor,
        zone_id=zone_id,
        zone_code=f"zone-{zone_id}",
        key=key,
        is_default=default,
        bands=bands,
    )


def refs(findings: list[health.Finding]) -> list[str]:
    return [f.ref for f in findings]


def test_there_are_seven_distinct_checks() -> None:
    assert len(health.HEALTH_CHECKS) == 7
    assert len(set(health.HEALTH_CHECKS)) == 7


def test_active_vendors_without_a_method_are_reported() -> None:
    active = [VendorRef(2, "Vendor B"), VendorRef(1, "Vendor A"), VendorRef(3, "Vendor C")]
    found = health.vendors_without_zones(active, {1})
    assert refs(found) == ["vendor:2", "vendor:3"]
    assert [f.subject for f in found] == ["Vendor B", "Vendor C"]


def test_two_vendors_with_the_same_name_stay_two_findings() -> None:
    active = [VendorRef(1, "Same"), VendorRef(2, "Same"), VendorRef(3, "Same")]
    found = health.vendors_without_zones(active, {2})
    assert refs(found) == ["vendor:1", "vendor:3"]


def test_a_vendor_with_a_method_is_not_masked_by_a_namesake_without() -> None:
    methods = [method(vendor_id=2, vendor="Same")]
    found = health.inactive_vendor_zones(methods, active_vendor_ids=set())
    assert refs(found) == ["vendor:2"]


def test_uncovered_countries_lists_what_no_zone_covers() -> None:
    zones = [ZoneCoverage(frozenset({"AA", "BB"})), ZoneCoverage(frozenset({"CC"}))]
    assert refs(health.uncovered_countries(["DD", "AA", "CC"], zones)) == ["country:DD"]


def test_a_world_zone_covers_every_country() -> None:
    assert health.uncovered_countries(["AA", "BB"], [ZoneCoverage(frozenset({"*"}))]) == []


def test_no_zones_leaves_every_country_uncovered() -> None:
    assert refs(health.uncovered_countries(["BB", "AA"], [])) == ["country:AA", "country:BB"]


def test_a_method_without_bands_is_empty_not_gapped() -> None:
    methods = [method(1, bands=()), method(2, key="express")]
    assert refs(health.empty_bands(methods)) == ["method:1"]
    assert health.band_gaps(methods) == []


def test_two_methods_with_the_same_label_are_both_reported() -> None:
    methods = [method(1, bands=()), method(2, bands=())]
    assert refs(health.empty_bands(methods)) == ["method:1", "method:2"]


def test_contiguous_bands_have_no_gap() -> None:
    bands = ((D(0), D(2)), (D(2), D(5)), (D(5), None))
    assert health.band_gaps([method(bands=bands)]) == []


def test_a_last_band_with_a_limit_is_not_a_gap() -> None:
    assert health.band_gaps([method(bands=((D(0), D(5)),))]) == []


def test_a_gap_between_bands_is_reported_with_its_range() -> None:
    found = health.band_gaps([method(bands=((D(0), D(2)), (D(3), D(5))))])
    assert [(f.ref, f.detail) for f in found] == [("method:1", "2-3")]


def test_a_first_band_above_zero_is_a_gap_from_zero() -> None:
    found = health.band_gaps([method(bands=((D("0.5"), D(5)),))])
    assert [f.detail for f in found] == ["0-0.5"]


def test_the_gap_text_has_no_trailing_zeros_or_exponent() -> None:
    bands = ((D("0.000"), D("2.000")), (D("100.000"), D("200.500")), (D("300.000"), None))
    found = health.band_gaps([method(bands=bands)])
    assert [f.detail for f in found] == ["2-100, 200.5-300"]


def test_band_order_does_not_matter() -> None:
    assert health.band_gaps([method(bands=((D(2), None), (D(0), D(2))))]) == []


def test_products_without_weight_are_keyed_on_the_product() -> None:
    found = health.products_without_weight(
        [ProductRef(7, "SKU-2", "Vendor B"), ProductRef(5, "SKU-1", "Vendor A")]
    )
    assert [(f.ref, f.subject, f.detail) for f in found] == [
        ("product:5", "SKU-1", "Vendor A"),
        ("product:7", "SKU-2", "Vendor B"),
    ]


def test_inactive_vendors_with_methods_are_reported_with_their_zones() -> None:
    methods = [
        method(1, vendor_id=1, zone_id=1),
        method(2, vendor_id=2, zone_id=2, vendor="Vendor B"),
        method(3, vendor_id=2, zone_id=1, vendor="Vendor B"),
    ]
    found = health.inactive_vendor_zones(methods, active_vendor_ids={1})
    assert [(f.ref, f.detail) for f in found] == [("vendor:2", "zone-1, zone-2")]


def test_a_zone_without_a_default_method_is_reported_once() -> None:
    methods = [
        method(1, key="a", default=False),
        method(2, key="b", default=False),
        method(3, zone_id=2, key="c", default=True),
    ]
    assert refs(health.no_default_method(methods)) == ["vendor-zone:1:1"]


def test_the_same_zone_of_two_namesake_vendors_is_checked_apart() -> None:
    methods = [
        method(1, vendor_id=1, vendor="Same", default=False),
        method(2, vendor_id=2, vendor="Same", default=True),
    ]
    assert refs(health.no_default_method(methods)) == ["vendor-zone:1:1"]


def test_the_report_counts_every_check_even_when_clean() -> None:
    report = HealthReport(())
    assert report.ok
    assert report.counts() == dict.fromkeys(health.HEALTH_CHECKS, 0)


def test_the_report_counts_and_filters_findings() -> None:
    found = health.Finding(health.EMPTY_BANDS, "method:1", "m")
    report = HealthReport((found,))
    assert not report.ok
    assert report.counts()[health.EMPTY_BANDS] == 1
    assert report.of(health.EMPTY_BANDS) == (found,)
    assert report.of(health.BAND_GAPS) == ()
