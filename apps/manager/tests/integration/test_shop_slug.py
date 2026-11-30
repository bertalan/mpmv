"""VEN.37 2/2: the Manager shop page that changes the shop address (owner only, session gate)."""

import pytest
from django.test import Client

from apps.accounts import levels
from apps.accounts.models import User
from apps.accounts.tests.mfa import verified_login
from apps.core.models import AuditLog
from apps.vendors.models import Vendor, VendorSlugHistory
from apps.vendors.services import SLUG_CHANGED
from apps.vendors.tests.factories import VendorMemberFactory, VendorSlugHistoryFactory

from .conftest import PICKER, SHOP

pytestmark = pytest.mark.django_db

URL = f"{SHOP}shop-address/"


def _choose(client: Client, vendor: Vendor) -> None:
    assert client.post(PICKER, {"vendor": str(vendor.public_id)}).status_code == 302


def _signed_in(client: Client, owner: User, vendor: Vendor, **login: object) -> None:
    verified_login(client, owner, **login)  # type: ignore[arg-type]
    _choose(client, vendor)


def test_the_owner_sees_the_current_address(client: Client, owner: User, vendor: Vendor) -> None:
    _signed_in(client, owner, vendor)
    response = client.get(URL)
    assert response.status_code == 200
    assert f"/{vendor.slug}/".encode() in response.content


def test_the_preview_shows_old_and_new_urls_and_changes_nothing(
    client: Client, owner: User, vendor: Vendor
) -> None:
    old = vendor.slug
    _signed_in(client, owner, vendor)
    response = client.get(URL, {"slug": "brand-new-shop"})
    assert response.status_code == 200
    assert f"/{old}/".encode() in response.content
    assert b"/brand-new-shop/" in response.content
    vendor.refresh_from_db()
    assert vendor.slug == old
    assert not VendorSlugHistory.objects.exists()
    assert not AuditLog.objects.filter(action=SLUG_CHANGED).exists()


def test_the_preview_of_a_taken_slug_shows_the_error(
    client: Client, owner: User, vendor: Vendor
) -> None:
    VendorSlugHistoryFactory.create(slug="reserved-one")
    _signed_in(client, owner, vendor)
    response = client.get(URL, {"slug": "reserved-one"})
    assert response.status_code == 200
    assert b"/reserved-one/" not in response.content
    assert response.context["error"]


def test_the_owner_changes_the_slug_with_history_and_audit(
    client: Client, owner: User, vendor: Vendor
) -> None:
    old = vendor.slug
    _signed_in(client, owner, vendor)
    assert client.post(URL, {"slug": "brand-new-shop"}).status_code == 302
    vendor.refresh_from_db()
    assert vendor.slug == "brand-new-shop"
    assert VendorSlugHistory.objects.get(slug=old).vendor == vendor
    assert AuditLog.objects.filter(action=SLUG_CHANGED).count() == 1


def test_a_bad_slug_shows_a_form_error_and_stores_nothing(
    client: Client, owner: User, vendor: Vendor
) -> None:
    _signed_in(client, owner, vendor)
    response = client.post(URL, {"slug": "Not A Slug!"})
    assert response.status_code == 200
    assert not VendorSlugHistory.objects.exists()


def test_without_a_fresh_second_factor_the_post_is_refused(
    client: Client, owner: User, vendor: Vendor
) -> None:
    old = vendor.slug
    _signed_in(client, owner, vendor, level=levels.NO_WINDOW)
    assert client.post(URL, {"slug": "brand-new-shop"}).status_code == 403
    vendor.refresh_from_db()
    assert vendor.slug == old


def test_a_shop_staff_member_gets_404(client: Client, vendor: Vendor) -> None:
    member = VendorMemberFactory.create(vendor=vendor, role="staff").user
    verified_login(client, member)
    _choose(client, vendor)
    assert client.get(URL).status_code == 404
    assert client.post(URL, {"slug": "brand-new-shop"}).status_code == 404


def test_the_page_never_echoes_the_referer(client: Client, owner: User, vendor: Vendor) -> None:
    # The layout's language switcher already carries the page's own path as `next` on every
    # Manager page; this page adds nothing of its own.
    _signed_in(client, owner, vendor)
    response = client.get(URL, headers={"referer": "https://evil.example/r"})
    assert b"evil.example" not in response.content


def test_the_post_needs_a_csrf_token(client: Client, owner: User, vendor: Vendor) -> None:
    old = vendor.slug
    _signed_in(client, owner, vendor)
    client.handler.enforce_csrf_checks = True  # type: ignore[attr-defined]
    assert client.post(URL, {"slug": "brand-new-shop"}).status_code == 403
    vendor.refresh_from_db()
    assert vendor.slug == old


def test_an_anonymous_visitor_cannot_change_the_slug(vendor: Vendor) -> None:
    old = vendor.slug
    response = Client().post(URL, {"slug": "brand-new-shop"})
    assert response.status_code in (302, 403, 404)
    if response.status_code == 302:
        assert response["Location"].startswith("/account/login/")
    vendor.refresh_from_db()
    assert vendor.slug == old
    assert not VendorSlugHistory.objects.exists()


def test_a_user_without_a_membership_cannot_change_the_slug(
    client: Client, customer: User, vendor: Vendor
) -> None:
    old = vendor.slug
    verified_login(client, customer)
    assert client.post(URL, {"slug": "brand-new-shop"}).status_code in (302, 403, 404)
    vendor.refresh_from_db()
    assert vendor.slug == old
    assert not VendorSlugHistory.objects.exists()
