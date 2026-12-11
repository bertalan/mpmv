"""Test helpers for MFA (CORE.4): current TOTP codes and logins with a verified second factor.

Staff and superusers cannot use the site or the admin until they verify a second factor, so
tests that act as staff log in through `verified_login` (or the root `mfa_login` fixture).
"""

import contextlib
import time

from django.contrib.auth.models import Permission
from django.test import Client
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts import levels
from apps.accounts.mfa_session import (
    VERIFIED_AT_SESSION_KEY,
    VERIFIED_KIND_SESSION_KEY,
    VERIFIED_UV_SESSION_KEY,
)
from apps.accounts.models import PasskeyDevice, User
from apps.accounts.tests.factories import PasskeyDeviceFactory, TOTPDeviceFactory


def totp_token(device: TOTPDevice, *, offset_steps: int = 0) -> str:
    """The code an authenticator app shows now (or `offset_steps` steps away) for `device`.

    The code is built from the device's current database state, not the fixture's in-memory copy:
    django-otp saves a new `drift` when it accepts a code one step off and a `last_t` that blocks
    the same or an older step, and a stale copy then yields a code the server refuses. A requested
    offset inside the tolerance is raised to the first step after `last_t`, so two codes in a row
    are both accepted whatever the clock does between them. Offsets outside the tolerance are
    kept as they are: tests use them to build a wrong code.
    """
    if device.pk is not None:
        # A test may delete the device on purpose: then the in-memory copy is all there is.
        with contextlib.suppress(TOTPDevice.DoesNotExist):
            device.refresh_from_db()
    totp = TOTP(device.bin_key, device.step, device.t0, device.digits, device.drift)
    now = time.time()
    totp.time = now + offset_steps * device.step
    if abs(offset_steps) <= device.tolerance and totp.t() <= device.last_t:
        totp.time = now + (device.last_t + 1 - (totp.t() - offset_steps)) * device.step
    return str(totp.token()).zfill(device.digits)


def grant_elevate(user: User) -> None:
    """Give `user` what `levels.may_elevate` asks: `core.elevate` and a confirmed passkey."""
    permission = Permission.objects.get(
        content_type__app_label="core", codename=levels.ELEVATE_CODENAME
    )
    user.user_permissions.add(permission)
    if not PasskeyDevice.objects.filter(user=user, confirmed=True).exists():
        PasskeyDeviceFactory.create(user=user)


def verified_login(
    client: Client,
    user: User,
    device: TOTPDevice | None = None,
    *,
    verified_at: float | None = None,
    level: str = levels.PASSKEY_WINDOW,
    passkey: bool = False,
    elevate: bool = True,
) -> TOTPDevice:
    """Log `user` in with a second factor already verified (a confirmed TOTP device).

    The passkey window is open by default, so tests of other features reach sensitive
    views; pass `level=levels.NO_WINDOW` for what a real login gives (CORE.25). `passkey=True`
    also records a fresh passkey with user verification, as a critical action asks.

    An unscoped window covers only a user who may elevate (CORE.25), as production opens it
    only for them: a full window therefore also gives the user `core.elevate` and an enrolled
    passkey. Pass `elevate=False` to keep the window but not the right (it then covers nothing).
    Negative tests about a role that must NOT reach a gated view should pass `elevate=False`
    (or `level=levels.NO_WINDOW`): the default would hand that role `elevate` and hide the bug.
    """
    device = device or TOTPDeviceFactory.create(user=user)
    client.force_login(user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = device.persistent_id
    session[VERIFIED_AT_SESSION_KEY] = time.time() if verified_at is None else verified_at
    if passkey:
        session[VERIFIED_KIND_SESSION_KEY] = "passkey"
        session[VERIFIED_UV_SESSION_KEY] = True
    if level == levels.PASSKEY_WINDOW:
        if elevate:
            grant_elevate(user)
        session[levels.STARTED_KEY] = session[levels.ACTIVITY_KEY] = time.time()
    session.save()
    return device


def password_login(client: Client, user: User) -> None:
    """Log in with the password only: authenticated, second factor not verified yet."""
    client.force_login(user)
