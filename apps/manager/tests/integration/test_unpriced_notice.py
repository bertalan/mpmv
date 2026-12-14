"""VEN.43: one warning per vendor, on the shop dashboard and the platform dashboard, names why
published products cannot get a consumer price (no operator, no tax profile, no rate) and links to
the page that fixes it. Read only; the assertions use element ids, reason keys and link targets,
not the (translated) text."""

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.catalog.models import Product
from apps.catalog.tests.factories import ProductFactory
from apps.core.models import AuditLog, PlatformOperator
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.tax.models import TaxRate, VendorTaxProfile
from apps.tax.tests.factories import TaxRateFactory, VendorTaxProfileFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorMemberFactory

pytestmark = pytest.mark.django_db

SHOP = "manager:shop:dashboard"
PLATFORM = "manager:platform:dashboard"
ANY = "data-unpriced-notice"


@pytest.fixture(autouse=True)
def pricing_in_place(vendor: Vendor) -> None:
    """Everything a consumer price needs: an operator, a rate and the vendor's profile."""
    vendor.country = "IT"
    vendor.save(update_fields=["country"])
    PlatformOperatorFactory.create(open_ended=True, valid_from=utc(2026, 1, 1), country="IT")
    TaxRateFactory.create(country="IT", rate="22", valid_from=utc(2026, 1, 1), valid_to=None)
    VendorTaxProfileFactory.create(vendor=vendor, valid_from=utc(2026, 1, 1))


def sell(vendor: Vendor, count: int = 1, **fields: object) -> list[Product]:
    fields.setdefault("status", Product.Status.PUBLISHED)
    return [ProductFactory.create(vendor=vendor, **fields) for _ in range(count)]


def page(client: Client, name: str) -> str:
    response = client.get(reverse(name))
    assert response.status_code == 200
    return response.text


def reasons(html: str) -> set[str]:
    return {
        key for key in ("operator", "profile", "location", "rate") if f'data-reason="{key}"' in html
    }


def test_priced_products_show_no_warning(client: Client, owner: User, vendor: Vendor) -> None:
    sell(vendor, 2)
    verified_login(client, owner)
    assert ANY not in page(client, SHOP)


def test_a_vendor_without_a_tax_profile_is_told_and_the_owner_gets_the_link(
    client: Client, owner: User, vendor: Vendor
) -> None:
    VendorTaxProfile.objects.all().delete()
    sell(vendor)
    verified_login(client, owner)
    html = page(client, SHOP)
    assert reasons(html) == {"profile"}
    assert f'href="{reverse("manager:shop:tax_regime")}"' in html


def test_vendor_staff_get_the_warning_without_the_owner_link(
    client: Client, vendor: Vendor
) -> None:
    VendorTaxProfile.objects.all().delete()
    sell(vendor)
    staff = VendorMemberFactory.create(vendor=vendor, role="staff").user
    verified_login(client, staff)
    html = page(client, SHOP)
    assert reasons(html) == {"profile"}
    assert reverse("manager:shop:tax_regime") not in html


def test_a_missing_operator_is_told(client: Client, owner: User, vendor: Vendor) -> None:
    PlatformOperator.objects.all().delete()
    sell(vendor)
    verified_login(client, owner)
    assert reasons(page(client, SHOP)) == {"operator"}


def test_a_blank_vendor_country_is_not_blamed_on_the_operator(
    client: Client, owner: User, vendor: Vendor
) -> None:
    vendor.country = ""
    vendor.save(update_fields=["country"])
    sell(vendor)
    verified_login(client, owner)
    html = page(client, SHOP)
    assert 'data-reason="operator"' not in html
    assert reasons(html) == {"location"}
    assert "href=" not in html.split('data-reason="location"', 1)[1].split("</li>", 1)[0]


def test_a_vendor_in_an_unsupported_territory_is_a_location_gap(
    client: Client, owner: User, vendor: Vendor
) -> None:
    vendor.country = "ES"
    vendor.registered_postal_code = "35001"
    vendor.save(update_fields=["country", "registered_postal_code"])
    TaxRateFactory.create(country="ES", rate="21", valid_from=utc(2026, 1, 1), valid_to=None)
    sell(vendor)
    verified_login(client, owner)
    html = page(client, SHOP)
    assert reasons(html) == {"location"}
    assert "href=" not in html.split('data-reason="location"', 1)[1].split("</li>", 1)[0]


def test_a_missing_rate_is_told(client: Client, owner: User, vendor: Vendor) -> None:
    TaxRate.objects.all().delete()
    sell(vendor)
    verified_login(client, owner)
    assert reasons(page(client, SHOP)) == {"rate"}


def test_only_the_category_without_a_rate_is_named(
    client: Client, owner: User, vendor: Vendor
) -> None:
    sell(vendor, 2)  # standard: priced
    sell(vendor, 1, fiscal_category=Product.FiscalCategory.REDUCED, sku="REDUCED-1")
    verified_login(client, owner)
    html = page(client, SHOP)
    assert reasons(html) == {"rate"}
    assert "REDUCED-1" in html
    assert "SKU-" not in html


def test_one_warning_per_vendor_not_one_per_product(
    client: Client, owner: User, vendor: Vendor
) -> None:
    TaxRate.objects.all().delete()
    sell(vendor, 5)
    verified_login(client, owner)
    assert page(client, SHOP).count(ANY) == 1


def test_the_warning_goes_away_once_prices_compute(
    client: Client, owner: User, vendor: Vendor
) -> None:
    TaxRate.objects.all().delete()
    sell(vendor)
    verified_login(client, owner)
    assert ANY in page(client, SHOP)
    TaxRateFactory.create(country="IT", rate="22", valid_from=utc(2026, 1, 1), valid_to=None)
    assert ANY not in page(client, SHOP)


def test_products_that_are_not_for_sale_do_not_count(
    client: Client, owner: User, vendor: Vendor
) -> None:
    TaxRate.objects.all().delete()
    sell(vendor, status=Product.Status.DRAFT)
    sell(vendor, status=Product.Status.RETIRED)
    sell(vendor, sales_mode=Product.SalesMode.ON_REQUEST)
    sell(vendor, sales_mode=Product.SalesMode.CATALOG_ONLY)
    verified_login(client, owner)
    assert ANY not in page(client, SHOP)


def test_another_vendors_products_are_not_listed(
    client: Client, owner: User, other_vendor: Vendor
) -> None:
    sell(other_vendor)  # no tax profile either, but not the selected vendor
    verified_login(client, owner)
    assert ANY not in page(client, SHOP)


def test_the_check_writes_nothing(client: Client, owner: User, vendor: Vendor) -> None:
    TaxRate.objects.all().delete()
    sell(vendor)
    verified_login(client, owner)
    audits, rates = AuditLog.objects.count(), TaxRate.objects.count()
    page(client, SHOP)
    assert (AuditLog.objects.count(), TaxRate.objects.count()) == (audits, rates)


def test_the_query_count_does_not_grow_with_the_products(
    client: Client, owner: User, vendor: Vendor
) -> None:
    TaxRate.objects.all().delete()
    sell(vendor, 2)
    verified_login(client, owner)
    page(client, SHOP)  # warm the session and the caches
    with CaptureQueriesContext(connection) as few:
        page(client, SHOP)
    sell(vendor, 30)
    with CaptureQueriesContext(connection) as many:
        page(client, SHOP)
    assert len(many) == len(few)


def platform_user(role: str) -> User:
    return UserFactory.create(platform_role=role)


@pytest.mark.parametrize("role", ["owner", "catalog", "finance", "support"])
def test_platform_users_who_see_all_vendors_get_one_warning_per_vendor(
    client: Client, role: str, vendor: Vendor, other_vendor: Vendor
) -> None:
    TaxRate.objects.all().delete()
    sell(vendor, 3)
    sell(other_vendor, 2)
    verified_login(client, platform_user(role))
    html = page(client, PLATFORM)
    assert html.count(ANY) == 2
    assert reasons(html) >= {"rate"}
    assert vendor.display_name in html
    assert other_vendor.display_name in html


def test_a_missing_operator_has_no_link_because_the_owner_cannot_fix_it(
    client: Client, vendor: Vendor
) -> None:
    PlatformOperator.objects.all().delete()
    sell(vendor)
    verified_login(client, platform_user("owner"))
    html = page(client, PLATFORM)
    assert reasons(html) == {"operator"}
    line = html.split('data-reason="operator"', 1)[1].split("</li>", 1)[0]
    assert "href=" not in line  # the owner only reads the config page: no link to it


def test_a_missing_rate_has_no_link_because_no_manager_page_edits_rates(
    client: Client, vendor: Vendor
) -> None:
    TaxRate.objects.all().delete()
    sell(vendor)
    verified_login(client, platform_user("owner"))
    html = page(client, PLATFORM)
    assert reasons(html) == {"rate"}
    rate_line = html.split('data-reason="rate"', 1)[1].split("</li>", 1)[0]
    assert "href=" not in rate_line  # the sidebar still links the config page; the warning does not


def test_the_config_role_sees_no_vendor_names_counts_or_reasons(
    client: Client, vendor: Vendor, other_vendor: Vendor
) -> None:
    TaxRate.objects.all().delete()
    PlatformOperator.objects.all().delete()
    sell(vendor, 3)
    sell(other_vendor, 2)
    verified_login(client, platform_user("config"))
    html = page(client, PLATFORM)
    assert ANY not in html
    assert reasons(html) == set()
    assert vendor.display_name not in html
    assert other_vendor.display_name not in html


def test_platform_dashboard_is_clean_when_everything_prices(client: Client, vendor: Vendor) -> None:
    sell(vendor)
    verified_login(client, platform_user("owner"))
    assert ANY not in page(client, PLATFORM)


def test_the_platform_query_count_does_not_grow_with_the_products(
    client: Client, vendor: Vendor, other_vendor: Vendor
) -> None:
    TaxRate.objects.all().delete()
    sell(vendor, 2)
    sell(other_vendor, 2)
    verified_login(client, platform_user("owner"))
    page(client, PLATFORM)  # warm the session and the caches
    with CaptureQueriesContext(connection) as few:
        page(client, PLATFORM)
    sell(vendor, 30)
    sell(other_vendor, 30)
    with CaptureQueriesContext(connection) as many:
        page(client, PLATFORM)
    assert len(many) == len(few)
