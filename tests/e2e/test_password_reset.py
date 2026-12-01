"""E2E (CORE.33 2/2): the customer password reset, in the `base` and the `ride` theme.

A visitor asks for a link, opens it (the token leaves the address bar), chooses a new password and
lands on the sign-in page, signed out. Each page passes axe (`wcag22aa`) and raises no CSP
violation; the link's token never appears in a Referer.
"""

import re
import secrets
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import pytest
from playwright.sync_api import Page, expect
from pytest_django.fixtures import Settings as SettingsWrapper
from pytest_django.live_server_helper import LiveServer

from apps.accounts import password_reset as reset
from apps.accounts.tests.factories import UserFactory
from apps.core.models import OutboxEmail
from apps.core.tasks import list_jobs
from tests.e2e.axe import format_violations, run_axe
from tests.e2e.csp import RECORD_CSP_VIOLATIONS, csp_violations
from tests.i18n import translated

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(params=["base", "ride"])
def theme(request: pytest.FixtureRequest, settings: SettingsWrapper) -> str:
    settings.MPMV_THEME_DEFAULT = request.param
    return str(request.param)


def clean(page: Page) -> None:
    violations = run_axe(page)
    assert violations == [], format_violations(violations)
    assert csp_violations(page) == [], "\n".join(csp_violations(page))


def test_a_customer_resets_the_password_from_the_emailed_link(
    page: Page, live_server: LiveServer, theme: str, shot: Callable[[str], Path]
) -> None:
    user = UserFactory.create(email="rider@example.com", password=secrets.token_urlsafe(16))
    referers: list[str] = []
    page.on("request", lambda request: referers.append(request.headers.get("referer", "")))
    page.add_init_script(RECORD_CSP_VIOLATIONS)

    page.goto(f"{live_server.url}/account/password/reset/")
    expect(page.locator("html")).to_have_attribute("data-theme", theme)
    clean(page)
    shot(f"{theme}-request")
    page.get_by_label(translated("Email")).fill(user.email)
    page.get_by_role("button", name=translated("Send me the link")).click()
    page.wait_for_load_state("load")
    assert page.url.endswith("/reset/sent/"), page.inner_text("main")
    clean(page)
    shot(f"{theme}-sent")

    for job in list_jobs("accounts.send_password_reset"):
        reset.deliver_reset_request(**job.task_kwargs)
    # The job queue outlives the database flush: the newest mail carries the live link.
    mail = OutboxEmail.objects.filter(template_key=reset.RESET_EMAIL_TEMPLATE).order_by("pk").last()
    assert mail is not None
    token = mail.context_data["action_url"].rstrip("/").rsplit("/", 1)[1]

    page.goto(f"{live_server.url}/account/password/reset/{token}/")
    expect(page).to_have_url(re.compile(r"/account/password/reset/set/$"))
    assert token not in page.url
    clean(page)
    shot(f"{theme}-set")
    chosen = secrets.token_urlsafe(18)
    with mock.patch("apps.accounts.breach.password_is_breached", return_value=False):
        page.locator("#id_new_password1").fill(chosen)
        page.locator("#id_new_password2").fill(chosen)
        page.get_by_role("button", name=translated("Change my password")).click()
        expect(page).to_have_url(re.compile(r"/account/login/$"))
    shot(f"{theme}-signed-out")
    assert not any(token in referer for referer in referers)

    page.goto(f"{live_server.url}/account/password/reset/{token}/")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    clean(page)
    shot(f"{theme}-invalid")
