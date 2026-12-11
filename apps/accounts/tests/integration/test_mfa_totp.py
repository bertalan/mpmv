"""CORE.4: authenticator-app (TOTP) enrolment and verification through the MFA pages."""

import re

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import translation
from django.utils.html import escape
from django.utils.translation import ngettext
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts import engine
from apps.accounts.models import RecoveryCode, User
from apps.accounts.tests.factories import TOTPDeviceFactory, UserFactory
from apps.accounts.tests.mfa import password_login, totp_token, verified_login
from apps.core.i18n import primary_language
from apps.core.models import AuditLog
from tests.i18n import translated

pytestmark = pytest.mark.django_db

CODE_RE = re.compile(r"\b[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}\b")


@pytest.fixture
def staff(client: Client) -> User:
    user = UserFactory.create(email="staff@example.com", staff=True)
    password_login(client, user)
    return user


def test_the_setup_page_offers_an_authenticator_app_and_a_passkey(
    client: Client, staff: User
) -> None:
    content = client.get(reverse("mfa:setup")).content.decode()
    assert reverse("mfa:totp") in content
    assert reverse("mfa:passkey_register_options") in content


def test_enrolment_shows_a_qr_code_and_the_secret_of_one_pending_device(
    client: Client, staff: User
) -> None:
    first = client.get(reverse("mfa:totp"))
    second = client.get(reverse("mfa:totp"))
    device = TOTPDevice.objects.get(user=staff)
    assert not device.confirmed
    secret = engine.totp_secret(device.bin_key)
    for response in (first, second):
        content = response.content.decode()
        assert "<svg" in content
        assert secret in content
    assert TOTPDevice.objects.filter(user=staff).count() == 1


def test_a_pending_secret_is_bound_to_the_session_that_started_the_enrolment(
    client: Client, staff: User
) -> None:
    """Someone else holding the password must not be able to record a secret that the real
    user later confirms without noticing."""
    client.get(reverse("mfa:totp"))
    attacker_device = TOTPDevice.objects.get(user=staff)
    attacker_secret = engine.totp_secret(attacker_device.bin_key)

    victim = Client()
    password_login(victim, staff)
    page = victim.get(reverse("mfa:totp")).content.decode()
    assert attacker_secret not in page
    assert not TOTPDevice.objects.filter(pk=attacker_device.pk).exists()

    response = victim.post(reverse("mfa:totp"), {"token": totp_token(attacker_device)})
    assert (
        escape(translated("Invalid code. Check the time on your device and try again."))
        in response.content.decode()
    )
    assert not TOTPDevice.objects.filter(user=staff, confirmed=True).exists()

    stale = client.post(reverse("mfa:totp"), {"token": totp_token(attacker_device)})
    assert (
        escape(translated("Invalid code. Check the time on your device and try again."))
        in stale.content.decode()
    )
    assert not TOTPDevice.objects.filter(user=staff, confirmed=True).exists()


def test_an_unconfirmed_device_from_elsewhere_is_never_reused(client: Client, staff: User) -> None:
    leftover = TOTPDeviceFactory.create(user=staff, confirmed=False)
    page = client.get(reverse("mfa:totp")).content.decode()
    assert engine.totp_secret(leftover.bin_key) not in page
    assert not TOTPDevice.objects.filter(pk=leftover.pk).exists()
    assert TOTPDevice.objects.filter(user=staff, confirmed=False).count() == 1


def test_a_wrong_code_does_not_confirm_the_device(client: Client, staff: User) -> None:
    client.get(reverse("mfa:totp"))
    device = TOTPDevice.objects.get(user=staff)
    wrong = totp_token(device, offset_steps=10)
    response = client.post(reverse("mfa:totp"), {"token": wrong})
    assert response.status_code == 200
    assert (
        escape(translated("Invalid code. Check the time on your device and try again."))
        in response.content.decode()
    )
    device.refresh_from_db()
    assert not device.confirmed
    assert client.get("/django-admin/").status_code == 302


def test_the_right_code_confirms_verifies_and_shows_recovery_codes_once(
    client: Client, staff: User
) -> None:
    client.get(reverse("mfa:totp") + "?next=/django-admin/")
    device = TOTPDevice.objects.get(user=staff)
    response = client.post(
        reverse("mfa:totp") + "?next=/django-admin/", {"token": totp_token(device)}
    )
    assert response.status_code == 200
    codes = CODE_RE.findall(response.content.decode())
    assert len(codes) == engine.RECOVERY_CODE_COUNT
    assert "/django-admin/" in response.content.decode()  # the continue link

    device.refresh_from_db()
    assert device.confirmed
    assert client.get("/django-admin/").status_code == 200

    stored = set(
        RecoveryCode.objects.filter(device__user=staff).values_list("code_hash", flat=True)
    )
    assert stored == {engine.hash_recovery_code(code) for code in codes}
    assert not stored & {code.replace("-", "") for code in codes}

    page = client.get(reverse("mfa:recovery_codes")).content.decode()
    assert not CODE_RE.findall(page)  # never shown again
    with translation.override(primary_language()):
        unused = ngettext(
            "You have %(counter)s unused recovery code.",
            "You have %(counter)s unused recovery codes.",
            10,
        ) % {"counter": 10}
    assert unused in page

    audit = AuditLog.objects.get(action="accounts.mfa.enrolled")
    assert audit.actor_id == staff.pk
    assert audit.target_model == "otp_totp.totpdevice"
    assert audit.after is not None
    assert audit.after["kind"] == "totp"
    assert AuditLog.objects.filter(action="accounts.mfa.recovery_codes_generated").count() == 1


def test_a_second_device_does_not_replace_the_recovery_codes(client: Client) -> None:
    user = UserFactory.create(staff=True)
    verified_login(client, user)
    client.post(reverse("mfa:recovery_codes"))
    before = set(RecoveryCode.objects.values_list("code_hash", flat=True))
    client.get(reverse("mfa:totp"))
    pending = TOTPDevice.objects.get(user=user, confirmed=False)
    response = client.post(reverse("mfa:totp"), {"token": totp_token(pending)})
    assert not CODE_RE.findall(response.content.decode())
    assert set(RecoveryCode.objects.values_list("code_hash", flat=True)) == before


def test_verification_with_the_current_code_opens_the_admin(client: Client) -> None:
    user = UserFactory.create(staff=True)
    device = TOTPDeviceFactory.create(user=user)
    password_login(client, user)
    response = client.post(
        reverse("mfa:verify") + "?next=/django-admin/",
        {"method": "totp", "token": totp_token(device)},
    )
    assert response.status_code == 302
    assert response["Location"] == "/django-admin/"
    assert client.get("/django-admin/").status_code == 200


def test_verification_with_a_wrong_code_keeps_the_admin_closed(client: Client) -> None:
    user = UserFactory.create(staff=True)
    device = TOTPDeviceFactory.create(user=user)
    password_login(client, user)
    response = client.post(
        reverse("mfa:verify"), {"method": "totp", "token": totp_token(device, offset_steps=10)}
    )
    assert response.status_code == 200
    assert escape(translated("Invalid code. Try again.")) in response.content.decode()
    assert client.get("/django-admin/").status_code == 302


def test_a_code_cannot_be_replayed(client: Client) -> None:
    user = UserFactory.create(staff=True)
    device = TOTPDeviceFactory.create(user=user)
    token = totp_token(device)
    password_login(client, user)
    assert client.post(reverse("mfa:verify"), {"method": "totp", "token": token}).status_code == 302
    other = Client()
    password_login(other, user)
    assert other.post(reverse("mfa:verify"), {"method": "totp", "token": token}).status_code == 200
    assert other.get("/django-admin/").status_code == 302


def test_an_off_site_next_url_is_ignored(client: Client) -> None:
    user = UserFactory.create(staff=True)
    device = TOTPDeviceFactory.create(user=user)
    password_login(client, user)
    response = client.post(
        reverse("mfa:verify") + "?next=https://evil.example.net/",
        {"method": "totp", "token": totp_token(device)},
    )
    assert response["Location"] == "/"


def test_an_enrolled_user_cannot_add_a_device_with_the_password_only(client: Client) -> None:
    """Otherwise a stolen password would be enough to enrol the attacker's own authenticator."""
    user = UserFactory.create(staff=True)
    TOTPDeviceFactory.create(user=user)
    password_login(client, user)
    response = client.get(reverse("mfa:totp"))
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("mfa:verify"))
    assert TOTPDevice.objects.filter(user=user).count() == 1


def test_the_mfa_pages_require_a_signed_in_user(client: Client) -> None:
    for name in ("mfa:setup", "mfa:totp", "mfa:verify", "mfa:overview"):
        response = client.get(reverse(name))
        assert response.status_code == 302
        assert response["Location"].startswith("/account/login/?next=")


def test_two_codes_in_a_row_from_the_same_device_are_both_accepted() -> None:
    """ARC.11: the helper reads the saved drift and `last_t`, so a stale copy cannot be refused."""
    device = TOTPDeviceFactory.create(user=UserFactory.create(email="twice@example.com"))
    stale = TOTPDevice.objects.get(pk=device.pk)
    # A code one step off is accepted and saved with a drift, like a clock crossing a step.
    assert device.verify_token(totp_token(device, offset_steps=-1))
    assert TOTPDevice.objects.get(pk=device.pk).drift == -1
    # The stale in-memory copy still says drift 0; the helper must not trust it.
    assert stale.drift == 0
    assert stale.verify_token(totp_token(stale, offset_steps=1))
    # Same step again, with the default offset: strictly after `last_t`, still accepted.
    assert stale.verify_token(totp_token(stale))
    assert TOTPDevice.objects.get(pk=device.pk).last_t > 0


def test_an_offset_outside_the_tolerance_stays_a_wrong_code() -> None:
    device = TOTPDeviceFactory.create(user=UserFactory.create(email="wrong@example.com"))
    assert not device.verify_token(totp_token(device, offset_steps=10))
