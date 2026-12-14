"""SHP.11: the Merchant export reads the stored shipping tables (platform and vendor zones)."""

import datetime as dt
from decimal import Decimal

import pytest

from apps.core.tests.factories import PlatformOperatorFactory
from apps.shipping.services import merchant_shipping_export
from apps.shipping.tests.factories import (
    ShippingMethodFactory,
    ShippingZoneFactory,
    WeightBandFactory,
)
from apps.vendors.tests.factories import VendorFactory

PAST = dt.datetime(2020, 1, 1, tzinfo=dt.UTC)
pytestmark = pytest.mark.django_db


def test_the_entries_come_from_stored_zones_with_the_platform_country_as_origin() -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=PAST, country="AT")
    vendor = VendorFactory.create()
    platform_zone = ShippingZoneFactory.create(countries=["DE"])
    own_zone = ShippingZoneFactory.create(
        vendor=vendor, countries=["FR"], postcode_patterns=["75*"]
    )
    for zone, price in ((platform_zone, "9.90"), (own_zone, "12.50")):
        method = ShippingMethodFactory.create(vendor=vendor, zone=zone)
        WeightBandFactory.create(method=method, cost_net=Decimal(price))

    result = merchant_shipping_export([vendor], {vendor.pk: [Decimal("1")]})

    by_country = {e.country: e for e in result.entries}
    assert set(by_country) == {"DE", "FR"}
    assert by_country["DE"].price_net == Decimal("9.90")
    assert by_country["FR"].price_net == Decimal("12.50")
    assert by_country["FR"].postal_codes == ("75*",)
    assert {e.ship_from for e in result.entries} == {"AT"}
    assert {e.currency for e in result.entries} == {"EUR"}
    assert result.skipped == ()


def test_a_changed_band_price_changes_the_export() -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=PAST)
    method = ShippingMethodFactory.create()
    band = WeightBandFactory.create(method=method, cost_net=Decimal("5.00"))
    weights = {method.vendor.pk: [Decimal("1")]}
    export = merchant_shipping_export([method.vendor], weights)
    assert export.entries[0].price_net == Decimal("5.00")
    band.cost_net = Decimal("6.00")
    band.save()
    export = merchant_shipping_export([method.vendor], weights)
    assert export.entries[0].price_net == Decimal("6.00")
