"""CORE.33 + CORE.4: a password reset leaves a vendor member's second factor in place.

The customer case is in apps/accounts/tests/integration/test_password_reset_views.py. A vendor
member whose access comes from a membership only is eligible for the customer reset (open owner
question on #1244); MFA stays mandatory at their next sign-in.
"""

import secrets
from collections.abc import Iterator
from unittest import mock
from urllib.parse import urlsplit

import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User, UserSession
from apps.accounts.services import mfa_required
from apps.accounts.tests.factories import TOTPDeviceFactory
from apps.accounts.tests.integration.test_password_reset_views import link_token, open_link
from apps.accounts.tests.mfa import password_login
from apps.vendors.tests.factories import VendorMemberFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _no_breach_lookup() -> Iterator[None]:
    with mock.patch("apps.accounts.breach.password_is_breached", return_value=False):
        yield


def test_a_reset_leaves_a_vendor_members_second_factor_guarding_the_next_sign_in(
    client: Client,
) -> None:
    user = VendorMemberFactory.create().user
    user.email = "mfa-member@example.com"
    user.save()
    device = TOTPDeviceFactory.create(user=user)
    other_browser = Client()
    other_browser.force_login(user)  # a signed-in session the reset has to end
    assert UserSession.objects.filter(user=user).exists()
    token = link_token(user)
    open_link(client, token)
    chosen = secrets.token_urlsafe(18)
    done = client.post(
        reverse("account_recovery:reset_set"), {"new_password1": chosen, "new_password2": chosen}
    )
    assert done.status_code == 302
    assert "_auth_user_id" not in client.session  # the reset signed nobody in
    device.refresh_from_db()
    assert device.confirmed  # the factor survived
    assert not UserSession.objects.filter(user=user).exists()
    assert mfa_required(user)
    signed_in = Client()
    password_login(signed_in, User.objects.get(pk=user.pk))
    response = signed_in.get("/")
    assert response.status_code == 302
    assert urlsplit(response["Location"]).path == reverse("mfa:verify")
