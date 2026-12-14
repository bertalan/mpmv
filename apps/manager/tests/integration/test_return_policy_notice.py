"""VEN.45: a vendor without an approved return policy is told, on its dashboard and on its shop
configuration page, that it pays the return shipping; the notice goes away once a policy is
approved. The assertions use element ids and link targets, not the (translated) text."""

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext

from apps.accounts.models import User
from apps.accounts.tests.mfa import verified_login
from apps.vendors.models import Vendor
from apps.vendors.return_services import RETURN_POLICY_NOTICE
from apps.vendors.tests.factories import ReturnPolicyVersionFactory, VendorMemberFactory

pytestmark = pytest.mark.django_db

NOTICE_ID = 'id="return-policy-notice"'
PAGES = ("manager:shop:dashboard", "manager:shop:profile")


def _page(client: Client, name: str) -> str:
    response = client.get(reverse(name))
    assert response.status_code == 200
    return response.text


@pytest.mark.parametrize("name", PAGES)
def test_no_policy_shows_the_notice_with_the_link(client: Client, owner: User, name: str) -> None:
    verified_login(client, owner)
    page = _page(client, name)
    assert NOTICE_ID in page
    assert f'href="{reverse("manager:shop:return_policy")}"' in page


@pytest.mark.parametrize("name", PAGES)
def test_a_pending_policy_still_shows_the_notice(
    client: Client, owner: User, vendor: Vendor, name: str
) -> None:
    ReturnPolicyVersionFactory.create(vendor=vendor, status="pending")
    ReturnPolicyVersionFactory.create(vendor=vendor, status="rejected")
    verified_login(client, owner)
    assert NOTICE_ID in _page(client, name)


@pytest.mark.parametrize("name", PAGES)
def test_an_approved_policy_removes_the_notice(
    client: Client, owner: User, vendor: Vendor, name: str
) -> None:
    version = ReturnPolicyVersionFactory.create(vendor=vendor, status="pending")
    verified_login(client, owner)
    assert NOTICE_ID in _page(client, name)
    version.status = "approved"
    version.save(update_fields=["status"])
    assert NOTICE_ID not in _page(client, name)


@pytest.mark.parametrize("name", PAGES)
def test_another_vendors_approved_policy_does_not_hide_the_notice(
    client: Client, owner: User, other_vendor: Vendor, name: str
) -> None:
    ReturnPolicyVersionFactory.create(vendor=other_vendor, status="approved")
    verified_login(client, owner)
    assert NOTICE_ID in _page(client, name)


def test_the_selected_vendors_state_decides_for_a_member_of_two(
    client: Client, owner: User, vendor: Vendor, other_vendor: Vendor
) -> None:
    ReturnPolicyVersionFactory.create(vendor=vendor, status="approved")
    VendorMemberFactory.create(vendor=other_vendor, user=owner, role="owner")
    verified_login(client, owner)
    picker = "/manager/shop/vendor/"
    client.post(picker, {"vendor": str(vendor.public_id)})
    assert NOTICE_ID not in _page(client, "manager:shop:dashboard")
    client.post(picker, {"vendor": str(other_vendor.public_id)})
    assert NOTICE_ID in _page(client, "manager:shop:dashboard")


def test_vendor_staff_see_the_notice_without_the_link(client: Client, vendor: Vendor) -> None:
    staff = VendorMemberFactory.create(vendor=vendor, role="staff").user
    verified_login(client, staff)
    page = _page(client, "manager:shop:dashboard")
    assert NOTICE_ID in page  # the owner-only form is not offered to staff
    assert reverse("manager:shop:return_policy") not in page


SENTENCE = (
    "Without a return policy you pay the return shipping (14 days). "
    "Set your policy if you want the customer to pay it."
)


def test_the_sentence_is_the_spec_text() -> None:
    with translation.override("en"):
        assert str(RETURN_POLICY_NOTICE) == SENTENCE


@pytest.mark.parametrize("language", ["it", "de", "fr", "es"])
def test_the_sentence_is_translated(language: str) -> None:
    with translation.override(language):
        assert gettext(SENTENCE) != SENTENCE
