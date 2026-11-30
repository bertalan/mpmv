"""E2E: repeated failed logins lock the account; the locked attempt shows the wait (CORE.5/29)."""

import re
import secrets
from collections.abc import Callable
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect
from pytest_django.live_server_helper import LiveServer

from apps.accounts.services import ACCOUNT_LOCKOUT
from apps.accounts.tests.factories import UserFactory
from tests.i18n import translated, translated_plural

pytestmark = pytest.mark.django_db(transaction=True)


def generic_error() -> str:
    """Django admin's failed-login message in the primary language (the username is the email)."""
    return translated(
        "Please enter the correct %(username)s and password for a staff account. Note that "
        "both fields may be case-sensitive."
    ) % {"username": "email"}


def wait_pattern() -> re.Pattern[str]:
    """The CORE.29 wait message in the primary language, for any number of minutes."""
    forms = (
        translated_plural(
            "Too many attempts. Please try again in %(minutes)s minute.",
            "Too many attempts. Please try again in %(minutes)s minutes.",
            count,
        )
        for count in (1, 2)
    )
    return re.compile(
        "|".join(re.escape(f).replace(re.escape("%(minutes)s"), r"\d+") for f in forms)
    )


def _submit(page: Page, url: str, email: str, password: str) -> None:
    page.goto(url)
    page.get_by_label(translated("Email")).fill(email)
    page.get_by_label(translated("Password")).fill(password)
    page.get_by_role("button", name=translated("Log in")).click()


def test_staff_is_locked_out_after_repeated_failures(
    page: Page, live_server: LiveServer, shot: Callable[[str], Path]
) -> None:
    password = secrets.token_urlsafe(16)  # generated: no credential literals in git
    UserFactory.create(email="staff@example.com", password=password, superuser=True)
    url = f"{live_server.url}/django-admin/login/"

    for _ in range(ACCOUNT_LOCKOUT.free_attempts):
        _submit(page, url, "staff@example.com", secrets.token_urlsafe(16))
        expect(page.get_by_text(generic_error())).to_be_visible()
    shot("failed-attempts")

    _submit(page, url, "staff@example.com", password)
    expect(page.get_by_text(wait_pattern())).to_be_visible()  # the wait, not the generic error
    expect(page.get_by_role("button", name=translated("Log in"))).to_be_visible()
    shot("locked-out")
