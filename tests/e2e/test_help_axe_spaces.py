"""E2E (ARC.32 axe per space): the open help modal passes axe (WCAG 2.2 AA) in every space.

One table drives the check: storefront, account, Manager (vendor), Manager (platform staff), the
Wagtail admin and the technical Django admin, each on a wide screen and (where the space has a
header button) on a narrow one. The dialog is opened the way a user opens it, the page behind is
scanned with the full rule set and must have no violation. Screenshots in build/e2e/screenshots.
"""

import re
from collections.abc import Callable
from pathlib import Path

import pytest
from django.apps import apps
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.test import Client
from playwright.sync_api import Page, ViewportSize, expect
from pytest_django.live_server_helper import LiveServer

from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.cms.seed import seed_text
from apps.cms.services import seed_site
from apps.core.i18n import primary_language
from apps.manager import roles
from apps.manager.role_groups import sync_role_groups
from apps.vendors.tests.factories import VendorMemberFactory
from tests.e2e.axe import AXE_TAGS, format_violations, run_axe
from tests.i18n import translated

pytestmark = pytest.mark.django_db(transaction=True)

DESKTOP = ViewportSize(width=1280, height=800)
MOBILE = ViewportSize(width=375, height=740)
HELP_NAME = "Help for this page"


def _session(page: Page, live_server: LiveServer, client: Client) -> None:
    page.context.add_cookies(
        [{"name": "sessionid", "value": client.cookies["sessionid"].value, "url": live_server.url}]
    )


def _customer(page: Page, live_server: LiveServer) -> None:
    client = Client()
    client.force_login(UserFactory.create())
    _session(page, live_server, client)


def _verified(page: Page, live_server: LiveServer, user: object) -> None:
    client = Client()
    verified_login(client, user)  # type: ignore[arg-type]
    _session(page, live_server, client)


def _open_header_button(page: Page) -> None:
    page.get_by_role("button", name=translated(HELP_NAME)).click()
    expect(page.locator("dialog#help-dialog")).to_be_visible()
    expect(page.locator("dialog#help-dialog .help-entry")).to_be_visible()


def _open_wagtail_item(page: Page) -> None:
    page.get_by_role(
        "button", name=re.compile("^" + re.escape(translated("Help")) + r"\d*")
    ).click()
    page.get_by_role("button", name=translated(HELP_NAME)).click()
    expect(page.locator("dialog#admin-help-dialog .help-entry")).to_be_visible()


def _open_django_button(page: Page) -> None:
    page.get_by_role("button", name=translated(HELP_NAME)).click()
    expect(page.locator("dialog#admin-help-dialog .help-entry")).to_be_visible()


def _storefront(page: Page, live_server: LiveServer) -> str:
    _customer(page, live_server)
    return f"/{seed_text(primary_language()).about.slug}/"


def _account(page: Page, live_server: LiveServer) -> str:
    _customer(page, live_server)
    return "/account/mfa/totp/"


def _manager_vendor(page: Page, live_server: LiveServer) -> str:
    _verified(page, live_server, VendorMemberFactory.create(role="owner").user)
    return "/manager/shop/profile/"


def _manager_staff(page: Page, live_server: LiveServer) -> str:
    # A transactional e2e database is flushed between tests, which drops the seeded role groups.
    sync_role_groups(Group, Permission, ContentType, apps.get_model)
    user = UserFactory.create(platform_role="config")
    user.groups.add(Group.objects.get(name=roles.role("config").group))
    _verified(page, live_server, user)
    return "/manager/platform/"


def _wagtail(page: Page, live_server: LiveServer) -> str:
    _verified(page, live_server, UserFactory.create(superuser=True))
    return "/admin/"


def _django(page: Page, live_server: LiveServer) -> str:
    _verified(page, live_server, UserFactory.create(superuser=True))
    return "/django-admin/"


# name -> (sign in and return the path, open the modal, viewports)
SPACES: dict[
    str, tuple[Callable[[Page, LiveServer], str], Callable[[Page], None], tuple[str, ...]]
] = {
    "storefront": (_storefront, _open_header_button, ("desktop", "mobile")),
    "account": (_account, _open_header_button, ("desktop", "mobile")),
    "manager-vendor": (_manager_vendor, _open_header_button, ("desktop", "mobile")),
    "manager-staff": (_manager_staff, _open_header_button, ("desktop", "mobile")),
    "wagtail": (_wagtail, _open_wagtail_item, ("desktop",)),
    "django-admin": (_django, _open_django_button, ("desktop", "mobile")),
}
CASES = [(name, size) for name, (_, _, sizes) in SPACES.items() for size in sizes]


def test_the_axe_rule_set_is_wcag_22_aa() -> None:
    assert "wcag22aa" in AXE_TAGS


@pytest.mark.parametrize(("space", "size"), CASES, ids=[f"{n}-{s}" for n, s in CASES])
def test_the_open_help_modal_passes_axe_in_every_space(
    space: str, size: str, page: Page, live_server: LiveServer, shot: Callable[[str], Path]
) -> None:
    sign_in, opener, _sizes = SPACES[space]
    page.set_viewport_size(DESKTOP if size == "desktop" else MOBILE)
    if space == "wagtail":
        seed_site()
    path = sign_in(page, live_server)
    page.goto(f"{live_server.url}{path}")
    opener(page)
    shot(f"{space}-{size}-open")
    violations = run_axe(page)
    assert violations == [], format_violations(violations)
