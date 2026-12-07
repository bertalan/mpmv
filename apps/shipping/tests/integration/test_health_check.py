"""SHP.8: the health check reads the real shipping configuration."""

from decimal import Decimal

import pytest

from apps.core.countries import EU_MEMBER_STATES
from apps.shipping import engine as health
from apps.shipping.models import ShippingMethod
from apps.shipping.services import run_health_check
from apps.shipping.tests.factories import (
    CarrierFactory,
    CountryGroupFactory,
    ShippingMethodFactory,
    ShippingZoneFactory,
    WeightBandFactory,
)
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

EU = sorted(EU_MEMBER_STATES)


def active_vendor() -> Vendor:
    return VendorFactory.create(status=Vendor.Status.ACTIVE)


def healthy_method(vendor: Vendor, countries: list[str] | None = None) -> ShippingMethod:
    zone = ShippingZoneFactory.create(countries=countries or EU)
    method = ShippingMethodFactory.create(vendor=vendor, zone=zone, is_default=True)
    WeightBandFactory.create(method=method, from_kg=Decimal(0), to_kg=None)
    return method


def test_a_healthy_configuration_has_no_findings() -> None:
    healthy_method(active_vendor())
    assert run_health_check().ok


def test_an_active_vendor_without_methods_is_reported() -> None:
    healthy_method(active_vendor())
    lonely = active_vendor()
    report = run_health_check()
    assert [f.subject for f in report.of(health.VENDORS_WITHOUT_ZONES)] == [lonely.display_name]


def test_vendors_that_are_not_active_are_not_asked_for_zones() -> None:
    healthy_method(active_vendor())
    VendorFactory.create(status=Vendor.Status.SUSPENDED)
    assert run_health_check().of(health.VENDORS_WITHOUT_ZONES) == ()


def test_countries_covered_through_a_group_count() -> None:
    CountryGroupFactory.create(code="eu-test", countries=EU)
    vendor = active_vendor()
    zone = ShippingZoneFactory.create(countries=[], country_groups=["eu-test"])
    method = ShippingMethodFactory.create(vendor=vendor, zone=zone, is_default=True)
    WeightBandFactory.create(method=method, from_kg=Decimal(0), to_kg=None)
    assert run_health_check().of(health.UNCOVERED_COUNTRIES) == ()


def test_eu_countries_missing_from_every_zone_are_reported() -> None:
    healthy_method(active_vendor(), countries=EU[1:])
    assert [f.subject for f in run_health_check().of(health.UNCOVERED_COUNTRIES)] == [EU[0]]


def test_a_zone_narrowed_by_postcode_covers_no_whole_country() -> None:
    healthy_method(active_vendor(), countries=EU[:1])
    zone = ShippingZoneFactory.create(countries=EU[1:], postcode_patterns=["1*"])
    method = ShippingMethodFactory.create(vendor=Vendor.objects.get(), zone=zone, is_default=True)
    WeightBandFactory.create(method=method, from_kg=Decimal(0), to_kg=None)
    assert {f.subject for f in run_health_check().of(health.UNCOVERED_COUNTRIES)} == set(EU[1:])


def test_a_zone_of_an_inactive_carrier_covers_nothing() -> None:
    vendor = active_vendor()
    zone = ShippingZoneFactory.create(countries=EU)
    method = ShippingMethodFactory.create(
        vendor=vendor, zone=zone, is_default=True, carrier=CarrierFactory.create(is_active=False)
    )
    WeightBandFactory.create(method=method, from_kg=Decimal(0), to_kg=None)
    assert len(run_health_check().of(health.UNCOVERED_COUNTRIES)) == len(EU)


def test_a_method_without_bands_and_one_with_a_gap_are_reported() -> None:
    vendor = active_vendor()
    zone = ShippingZoneFactory.create(countries=EU)
    empty = ShippingMethodFactory.create(vendor=vendor, zone=zone, key="empty", is_default=True)
    gapped = ShippingMethodFactory.create(vendor=vendor, zone=zone, key="gapped")
    WeightBandFactory.create(method=gapped, from_kg=Decimal(0), to_kg=Decimal(2))
    WeightBandFactory.create(method=gapped, from_kg=Decimal(3), to_kg=None)
    report = run_health_check()
    assert [f.subject.rsplit("/", 1)[1].strip() for f in report.of(health.EMPTY_BANDS)] == [
        empty.key
    ]
    assert [f.detail for f in report.of(health.BAND_GAPS)] == ["2.000-3.000"]


def test_a_vendor_that_is_not_active_but_has_methods_is_reported() -> None:
    healthy_method(active_vendor())
    gone = VendorFactory.create(status=Vendor.Status.CLOSED)
    healthy_method(gone)
    assert [f.subject for f in run_health_check().of(health.INACTIVE_VENDOR_ZONES)] == [
        gone.display_name
    ]


def test_a_zone_without_a_default_method_is_reported() -> None:
    vendor = active_vendor()
    zone = ShippingZoneFactory.create(countries=EU)
    method = ShippingMethodFactory.create(vendor=vendor, zone=zone, is_default=False)
    WeightBandFactory.create(method=method, from_kg=Decimal(0), to_kg=None)
    assert len(run_health_check().of(health.NO_DEFAULT_METHOD)) == 1


def test_products_without_weight_are_passed_through() -> None:
    healthy_method(active_vendor())
    report = run_health_check([health.ProductRef(1, "SKU-1", "Vendor A")])
    assert [f.subject for f in report.of(health.PRODUCTS_WITHOUT_WEIGHT)] == ["SKU-1"]


def test_vendors_with_the_same_display_name_are_told_apart() -> None:
    served = VendorFactory.create(status=Vendor.Status.ACTIVE, display_name="Same Name")
    lonely = VendorFactory.create(status=Vendor.Status.ACTIVE, display_name="Same Name")
    healthy_method(served)
    report = run_health_check()
    assert [f.ref for f in report.of(health.VENDORS_WITHOUT_ZONES)] == [f"vendor:{lonely.pk}"]
