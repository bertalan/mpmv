"""CORE.9 part 1: the shop dashboard shows the selected vendor's essential KPIs, to owner and
staff alike, and never another vendor's numbers (CORE.3, spec 02 §2.2)."""

import re
from datetime import UTC, datetime

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from apps.accounts.models import User
from apps.accounts.tests.mfa import verified_login
from apps.catalog.tests.factories import ProductFactory
from apps.core.tests.factories import PlatformOperatorFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorMemberFactory
from tests.i18n import translated

from .conftest import SHOP

pytestmark = pytest.mark.django_db


def _kpi(page: str, key: str) -> int:
    """The number shown for KPI `key` (`data-kpi="<key>"` on its value element)."""
    found = re.search(rf'data-kpi="{key}"[^>]*>\s*(\d+)\s*<', page)
    assert found, f"KPI {key} not on the page"
    return int(found.group(1))


def _products(vendor: Vendor) -> None:
    ProductFactory.create(vendor=vendor, status="published")
    ProductFactory.create(vendor=vendor, status="published", stock_status="out_of_stock")
    ProductFactory.create(vendor=vendor, status="draft")


def test_the_owner_sees_the_product_kpis_of_their_vendor(
    client: Client, owner: User, vendor: Vendor
) -> None:
    _products(vendor)
    verified_login(client, owner)
    page = client.get(SHOP).text
    assert _kpi(page, "products-published") == 2
    assert _kpi(page, "products-draft") == 1
    assert _kpi(page, "products-out-of-stock") == 1


def test_vendor_staff_see_the_same_dashboard(client: Client, vendor: Vendor) -> None:
    _products(vendor)
    staff = VendorMemberFactory.create(vendor=vendor, role="staff").user
    verified_login(client, staff)
    response = client.get(SHOP)
    assert response.status_code == 200
    assert _kpi(response.text, "products-published") == 2


def test_another_vendors_products_are_not_counted(
    client: Client, owner: User, vendor: Vendor, other_vendor: Vendor
) -> None:
    _products(other_vendor)
    ProductFactory.create(vendor=other_vendor, status="retired")
    verified_login(client, owner)
    page = client.get(SHOP).text
    assert _kpi(page, "products-published") == 0
    assert _kpi(page, "products-draft") == 0
    assert _kpi(page, "products-out-of-stock") == 0


def test_a_member_of_two_vendors_sees_only_the_selected_vendors_numbers(
    client: Client, owner: User, vendor: Vendor, other_vendor: Vendor
) -> None:
    _products(other_vendor)
    ProductFactory.create(vendor=vendor, status="published")
    VendorMemberFactory.create(vendor=other_vendor, user=owner, role="staff")
    verified_login(client, owner)
    client.post("/manager/shop/vendor/", {"vendor": str(vendor.public_id)})
    assert _kpi(client.get(SHOP).text, "products-published") == 1
    client.post("/manager/shop/vendor/", {"vendor": str(other_vendor.public_id)})
    assert _kpi(client.get(SHOP).text, "products-published") == 2


def test_the_kpi_block_is_labelled_and_has_no_inline_script_or_style(
    client: Client, owner: User
) -> None:
    verified_login(client, owner)
    page = client.get(SHOP).text
    assert 'aria-labelledby="kpi-heading"' in page
    assert 'id="kpi-heading"' in page
    _, _, content = page.partition('class="manager-page"')
    assert content, "the page has no manager-page block"
    assert "<script" not in content
    assert 'style="' not in page


def _dashboard_queries(client: Client) -> int:
    with CaptureQueriesContext(connection) as queries:
        assert client.get(SHOP).status_code == 200
    return len(queries)


def test_the_dashboard_query_count_does_not_grow_with_the_products(
    client: Client, owner: User, vendor: Vendor
) -> None:
    ProductFactory.create(vendor=vendor, status="published")
    verified_login(client, owner)
    client.get(SHOP)  # settle the session and the vendor choice
    few = _dashboard_queries(client)
    for _ in range(8):
        ProductFactory.create(vendor=vendor, status="published", stock_status="out_of_stock")
    assert _dashboard_queries(client) == few


# CMP.41 follow-up (owner decision 2026-11-19): a seller to consumers without a phone is told.


def test_a_seller_without_a_phone_sees_a_notice_on_the_dashboard(
    client: Client, owner: User, vendor: Vendor
) -> None:
    Vendor.objects.filter(pk=vendor.pk).update(status=Vendor.Status.ACTIVE, phone="")
    PlatformOperatorFactory.create(
        open_ended=True,
        valid_from=datetime(2020, 1, 1, tzinfo=UTC),
        support_email="help@example.com",
    )
    verified_login(client, owner)
    page = client.get(SHOP).text
    assert 'id="consumer-phone-notice"' in page
    assert (
        translated(
            "Your shop has no phone number. Sellers who sell to consumers must give one: buyers "
            "see it in the withdrawal information and the order confirmation. Please send it to "
            "%(support_email)s; until then you cannot publish products."
        )
        % {"support_email": "help@example.com"}
        in page
    )
    assert "help@example.com" in page  # the operator's support address, never a literal


def test_a_seller_with_a_phone_sees_no_phone_notice(
    client: Client, owner: User, vendor: Vendor
) -> None:
    Vendor.objects.filter(pk=vendor.pk).update(phone="+44 20 7946 0123")
    verified_login(client, owner)
    assert 'id="consumer-phone-notice"' not in client.get(SHOP).text
