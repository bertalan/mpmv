"""CMP.12 2/2: staff download the VAT records of facilitated supplies from the Manager.

Finance and the platform owner (row `platform.tax_reports`) pick a vendor and a period and get
the CSV of `compliance.supply_records`; other roles and vendor members are refused. The download
is the sensitive `export` action (CORE.25) and each one is audited with who, vendor and period.
Tax and privacy code: needs human review.
"""

import datetime as dt

import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts import levels
from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.compliance import supply_records
from apps.compliance import supply_records_engine as engine
from apps.compliance.tests.integration.test_supply_records import MARCH, operator, place  # noqa: F401
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory
from tests.i18n import translated

from .test_shop_owner_passkey import _do_it_once, _enrol_passkey

pytestmark = pytest.mark.django_db

PAGE = "/manager/platform/supply-records/"
ACTION = supply_records.ACTION_EXPORTED


@pytest.fixture
def vendor() -> Vendor:
    return VendorFactory.create(italian_company=True, contact_email="shop@example.com")


def form(vendor: Vendor, first: dt.date = MARCH[0], last: dt.date = MARCH[1]) -> dict[str, str]:
    return {"vendor": str(vendor.public_id), "first": first.isoformat(), "last": last.isoformat()}


def client_for(role: str) -> Client:
    client = Client()
    verified_login(client, UserFactory.create(platform_role=role))
    return client


def downloads() -> list[AuditLog]:
    return list(AuditLog.objects.filter(action=ACTION))


def expected_csv(vendor: Vendor, first: dt.date, last: dt.date) -> str:
    """What the 1/2 engine writes for the same vendor and period (a fresh audit row is fine)."""
    ctx = AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM)
    return engine.to_csv(supply_records.export_supply_records(vendor, first, last, ctx=ctx))


@pytest.mark.parametrize("role", ["finance", "owner"])
def test_finance_and_the_owner_download_the_csv_of_the_1_of_2_engine(
    role: str, vendor: Vendor
) -> None:
    order = place(vendor)
    csv_text = expected_csv(vendor, *MARCH)
    before = len(downloads())  # the audit log is append-only: count from here
    response = client_for(role).post(PAGE, form(vendor))
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    assert response.content.decode() == csv_text
    assert order.number in csv_text
    assert len(downloads()) == before + 1


@pytest.mark.parametrize("role", ["config", "catalog", "support"])
def test_other_staff_roles_get_404_on_the_page_and_the_download(role: str, vendor: Vendor) -> None:
    place(vendor)
    client = client_for(role)
    assert client.get(PAGE).status_code == 404
    assert client.post(PAGE, form(vendor)).status_code == 404
    assert not downloads()


def test_a_vendor_member_and_an_anonymous_visitor_are_refused(vendor: Vendor) -> None:
    place(vendor)
    member = Client()
    verified_login(member, VendorMemberFactory.create(role="owner", vendor=vendor).user)
    assert member.post(PAGE, form(vendor)).status_code in (403, 404)
    assert Client().post(PAGE, form(vendor)).status_code in (302, 403, 404)
    assert not downloads()


def test_the_page_lists_the_vendors_and_exports_nothing(vendor: Vendor) -> None:
    place(vendor)
    page = client_for("finance").get(PAGE)
    assert page.status_code == 200
    assert str(vendor.public_id) in page.content.decode()
    assert not downloads()


def test_a_closed_vendor_is_still_listed_because_the_records_outlive_the_shop() -> None:
    closed = VendorFactory.create(italian_company=True, status=Vendor.Status.CLOSED)
    assert str(closed.public_id) in client_for("owner").get(PAGE).content.decode()


# The export is a sensitive action (CORE.25 group 2, `export`). `verified_login`'s default window
# hides the gate, so these tests sign in as a real login does (no window).


def test_after_a_real_login_the_download_asks_for_a_passkey_and_exports_nothing(
    vendor: Vendor,
) -> None:
    order = place(vendor)
    user = UserFactory.create(platform_role="finance")
    _enrol_passkey(user)
    client = Client()
    verified_login(client, user, level=levels.NO_WINDOW)
    refused = client.post(PAGE, form(vendor))
    assert refused.status_code == 403
    assert refused["Content-Type"].startswith("text/html")
    assert refused.context["action"] == "export"
    assert translated("Do it once") in refused.content.decode()
    assert order.number not in refused.content.decode()
    assert not downloads()


def test_do_it_once_downloads_once(vendor: Vendor) -> None:
    place(vendor)
    user = UserFactory.create(platform_role="finance")
    authenticator = _enrol_passkey(user)
    client = Client()
    verified_login(client, user, level=levels.NO_WINDOW)
    refused = client.post(PAGE, form(vendor))
    assert _do_it_once(client, authenticator, refused).status_code == 200
    assert client.post(PAGE, form(vendor)).status_code == 200
    assert client.post(PAGE, form(vendor)).status_code == 403  # once means once
    assert len(downloads()) == 1


def test_each_download_writes_one_audit_row_with_who_vendor_and_period(vendor: Vendor) -> None:
    place(vendor)
    user: User = UserFactory.create(platform_role="owner")
    client = Client()
    verified_login(client, user)
    assert client.post(PAGE, form(vendor)).status_code == 200
    assert client.post(PAGE, form(vendor)).status_code == 200
    first, second = downloads()
    assert first.actor_id == user.pk
    assert first.target_key == str(vendor.public_id)
    assert (first.after or {})["first"] == "2027-03-01"
    assert (first.after or {})["last"] == "2027-03-31"
    assert (first.after or {})["packages"] == 1
    assert second.pk != first.pk
    assert "Brake pads" not in str(first.after)  # counts only, never the contents


def test_only_the_chosen_vendor_and_period_are_in_the_file(vendor: Vendor) -> None:
    mine = place(vendor)
    other = VendorFactory.create(italian_company=True, contact_email="other@example.com")
    theirs = place(other)
    april = place(vendor, paid_at=dt.datetime(2027, 4, 15, 10, 0, tzinfo=dt.UTC))
    client = client_for("finance")
    body = client.post(PAGE, form(vendor)).content.decode()
    assert mine.number in body
    assert theirs.number not in body
    assert april.number not in body
    assert other.legal_name not in body
    assert other.contact_email not in body


def test_an_empty_period_is_the_header_only(vendor: Vendor) -> None:
    place(vendor)
    june = (dt.date(2027, 6, 1), dt.date(2027, 6, 30))
    response = client_for("finance").post(PAGE, form(vendor, *june))
    assert response.status_code == 200
    body = response.content.decode()
    assert body == engine.to_csv([])
    assert len(downloads()) == 1  # an empty answer is still a download, still audited


def test_the_filename_and_headers_are_safe(vendor: Vendor) -> None:
    place(vendor)
    response = client_for("finance").post(PAGE, form(vendor))
    assert response["Content-Disposition"] == (
        f'attachment; filename="supply-records-{vendor.public_id}-2027-03-01_2027-03-31.csv"'
    )
    assert response["Cache-Control"] == "private, no-store"
    assert response["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize(
    "bad",
    [
        {"first": "2027-03-31", "last": "2027-03-01"},  # ends before it starts
        {"first": "not a date", "last": "2027-03-01"},
        {"first": "", "last": ""},
        {"vendor": "00000000-0000-0000-0000-000000000000"},  # no such vendor
        {"vendor": "'; drop table"},
        {"vendor": ""},
        {"first": "0001-01-01"},  # outside the range: no overflow, no 500
        {"last": "9999-12-31"},
    ],
)
def test_a_bad_form_shows_an_error_and_exports_nothing(vendor: Vendor, bad: dict[str, str]) -> None:
    place(vendor)
    response = client_for("finance").post(PAGE, {**form(vendor), **bad})
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/html")
    assert not downloads()


def test_the_download_reads_without_changing_orders(vendor: Vendor) -> None:
    from apps.orders.models import VendorOrder

    place(vendor)
    before = list(VendorOrder.objects.values_list("id", "current_version_id", "state"))
    client_for("finance").post(PAGE, form(vendor))
    assert list(VendorOrder.objects.values_list("id", "current_version_id", "state")) == before


def test_the_route_is_named_and_in_the_platform_space() -> None:
    assert reverse("manager:platform:supply_records") == PAGE
