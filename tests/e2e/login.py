"""Login steps shared by e2e tests: password on the admin form, then the second factor (CORE.4).

The labels follow the primary language (I18N.15): the steps look them up in its catalog.
"""

from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from tests.i18n import translated


def admin_login(page: Page, base_url: str, email: str, password: str) -> None:
    """Sign in on the staff admin login form (first factor only)."""
    page.goto(f"{base_url}/django-admin/login/")
    page.get_by_label(translated("Email")).fill(email)
    page.get_by_label(translated("Password")).fill(password)
    page.get_by_role("button", name=translated("Log in")).click()


def verify_with_totp(
    page: Page, token: str, *, window: bool = False, expect_error: bool = False
) -> None:
    """Answer the MFA verification page with an authenticator-app code.

    `window=True` then opens the passkey window (see `open_passkey_window`). A refused code raises
    with the page's error text, unless `expect_error=True` (a test of the error itself).
    """
    page.get_by_label(translated("Authentication code")).fill(token)
    page.get_by_role("button", name=translated("Verify"), exact=True).click()
    # Wait for the page to move on or for the error: a refused code leaves the page in place, and
    # waiting on the navigation alone would burn the whole 30 s timeout without saying why.
    error = page.locator("#mfa-error")
    try:
        page.wait_for_function(
            "() => !location.pathname.includes('/account/mfa/verify')"
            " || document.getElementById('mfa-error')",
            timeout=10_000,
        )
    except PlaywrightTimeoutError:
        raise AssertionError(
            f"The MFA page neither moved on nor showed an error: {page.url}"
        ) from None
    if "/account/mfa/verify" in page.url and error.count():
        if not expect_error:
            raise AssertionError(f"The MFA code was refused: {error.inner_text()!r}")
        return
    if window:
        open_passkey_window(page)


def open_passkey_window(page: Page) -> None:
    """Open the passkey window in the browser session (D-32, CORE.25).

    The real switch needs a passkey; the e2e suite has no authenticator, so the test writes the
    session state (server side, in the shared test database) the way `levels.open_window`
    does. Tests of the switch itself live in the integration suite.
    """
    import time

    from django.conf import settings
    from django.contrib.auth import SESSION_KEY
    from django.contrib.sessions.backends.db import SessionStore

    from apps.accounts import levels
    from apps.accounts.models import User
    from apps.accounts.tests.mfa import grant_elevate

    cookies = {cookie["name"]: cookie["value"] for cookie in page.context.cookies()}
    store = SessionStore(session_key=cookies[settings.SESSION_COOKIE_NAME])
    # A full (unscoped) window covers only who may elevate (CORE.25): give the signed-in user
    # what production asks before the window opens, `core.elevate` and a passkey.
    grant_elevate(User.objects.get(pk=store[SESSION_KEY]))
    store[levels.STARTED_KEY] = store[levels.ACTIVITY_KEY] = time.time()
    store.save()


def fresh_passkey(page: Page) -> None:
    """Record a fresh passkey with user verification in the browser's session (D-32 critical).

    Like `open_passkey_window`, it writes the server-side session state because the e2e suite has
    no authenticator; the ceremony itself is tested in the integration suite.
    """
    import time

    from django.conf import settings
    from django.contrib.sessions.backends.db import SessionStore

    from apps.accounts.mfa_session import (
        VERIFIED_AT_SESSION_KEY,
        VERIFIED_KIND_SESSION_KEY,
        VERIFIED_UV_SESSION_KEY,
    )

    cookies = {cookie["name"]: cookie["value"] for cookie in page.context.cookies()}
    store = SessionStore(session_key=cookies[settings.SESSION_COOKIE_NAME])
    store[VERIFIED_AT_SESSION_KEY] = time.time()
    store[VERIFIED_KIND_SESSION_KEY] = "passkey"
    store[VERIFIED_UV_SESSION_KEY] = True
    store.save()
