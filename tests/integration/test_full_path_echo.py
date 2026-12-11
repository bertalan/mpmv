"""CORE.35: form actions and `next` values never echo the raw full path.

Each page is requested with a token in its query string (`?token=<value>`) and with a `next` that
holds a reset-style secret path; neither reaches the page's forms or its `next` values, and the
form still works: the sign-in still leads to its `next`, closing the passkey window still lands on
the same page. The language switcher keeps the page's query (I18N.11) unless it holds a secret path
(CORE.34): it is the one place the token may still appear, so the plain-token checks read the forms
and links, and the secret-path checks read the whole page. Security code: needs human review.
"""

import re
import secrets
from urllib.parse import urlencode

import pytest
from django.test import Client
from django.urls import reverse
from pytest_django.fixtures import Settings
from wagtail.models import Site

from apps.accounts import levels
from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import grant_elevate, verified_login
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory

pytestmark = pytest.mark.django_db

LOGIN = "/account/login/"
SHOP = "/manager/shop/"
PLATFORM = "/manager/platform/"
SESSIONS = "/account/sessions/"
_SWITCHER = re.compile(r'<nav class="language-switcher.*?</nav>', re.DOTALL)
_ECHOES = re.compile(
    r"""<form\b[^>]*\baction="([^"]*)"|name="next" value="([^"]*)"|data-next="([^"]*)"|"""
    r"""href="([^"]*next=[^"]*)\"""",
)


@pytest.fixture(params=["base", "ride"])
def theme(request: pytest.FixtureRequest, settings: Settings) -> None:
    """Both themes: each overrides the sign-in and password change templates."""
    settings.MPMV_THEME_DEFAULT = request.param


@pytest.fixture
def token() -> str:
    return secrets.token_urlsafe(24)


@pytest.fixture
def secret_path() -> str:
    return f"/account/password/reset/{secrets.token_urlsafe(24)}/"


def echoed(html: str) -> list[str]:
    """Every form action, `next` field, `data-next` and `next=` link of the page."""
    return [next(value for value in match if value) for match in _ECHOES.findall(html)]


def form_values(html: str, value: str) -> list[str]:
    """The form actions and `next` values that hold `value` (the language switcher aside)."""
    return [echo for echo in echoed(_SWITCHER.sub("", html)) if value in echo]


# --- The Manager sign-in


@pytest.mark.usefixtures("theme")
def test_the_sign_in_form_posts_to_its_path_and_keeps_its_next(client: Client, token: str) -> None:
    html = client.get(f"{LOGIN}?{urlencode({'next': SHOP, 'token': token})}").text
    assert f'action="{LOGIN}"' in html
    assert f'name="next" value="{SHOP}"' in html
    assert form_values(html, token) == []


@pytest.mark.usefixtures("theme")
def test_the_sign_in_drops_a_next_that_holds_a_secret_path(
    client: Client, secret_path: str
) -> None:
    password = secrets.token_urlsafe(16)
    user = UserFactory.create(password=password)
    VendorMemberFactory.create(vendor=VendorFactory.create(), user=user)
    url = f"{LOGIN}?{urlencode({'next': secret_path})}"
    assert secret_path not in client.get(url).text
    response = client.post(url, {"username": user.email, "password": password})
    assert response.status_code == 302
    assert response["Location"] == SHOP  # the actor's home, not the secret path


def test_the_sign_in_posted_to_its_path_still_leads_to_its_next(client: Client) -> None:
    password = secrets.token_urlsafe(16)
    user = UserFactory.create(password=password)
    VendorMemberFactory.create(vendor=VendorFactory.create(), user=user)
    response = client.post(LOGIN, {"username": user.email, "password": password, "next": SESSIONS})
    assert response.status_code == 302
    assert response["Location"] == SESSIONS


# --- The forced password change


def _signed_in_customer(client: Client) -> str:
    password = secrets.token_urlsafe(16)
    client.force_login(UserFactory.create(password=password))
    return password


@pytest.mark.usefixtures("theme")
def test_the_password_change_posts_to_its_path(client: Client, token: str) -> None:
    _signed_in_customer(client)
    url = f"{reverse('password:change')}?{urlencode({'next': SESSIONS, 'token': token})}"
    html = client.get(url).text
    assert f'action="{reverse("password:change")}"' in html
    assert f'name="next" value="{SESSIONS}"' in html
    assert form_values(html, token) == []


@pytest.mark.usefixtures("theme")
def test_the_password_change_drops_a_next_that_holds_a_secret_path(
    client: Client, secret_path: str
) -> None:
    password = _signed_in_customer(client)
    url = f"{reverse('password:change')}?{urlencode({'next': secret_path})}"
    assert secret_path not in client.get(url).text
    new = secrets.token_urlsafe(16)
    response = client.post(
        url, {"old_password": password, "new_password1": new, "new_password2": new}
    )
    assert response.status_code == 302
    assert response["Location"] == "/"


def test_the_password_change_posted_to_its_path_still_leads_to_its_next(client: Client) -> None:
    password = _signed_in_customer(client)
    new = secrets.token_urlsafe(16)
    response = client.post(
        reverse("password:change"),
        {"old_password": password, "new_password1": new, "new_password2": new, "next": SESSIONS},
    )
    assert response.status_code == 302
    assert response["Location"] == SESSIONS


# --- The passkey window banner


def _platform_staff(*permissions: str, **traits: object) -> User:
    user: User = UserFactory.create(permissions=["core.platform_owner", *permissions], **traits)
    return user


def test_close_now_lands_on_the_same_page_without_its_query(client: Client, token: str) -> None:
    verified_login(client, _platform_staff())  # the passkey window is open
    html = client.get(f"{PLATFORM}?{urlencode({'token': token})}").text
    close = re.search(
        rf'action="{reverse("levels:close")}".*?name="next" value="([^"]*)"', html, re.DOTALL
    )
    assert close is not None
    assert close.group(1) == PLATFORM
    assert form_values(html, token) == []
    response = client.post(reverse("levels:close"), {"next": close.group(1)})
    assert response.status_code == 302
    assert response["Location"] == PLATFORM
    assert levels.STARTED_KEY not in client.session


def test_the_open_window_button_names_the_page_without_its_query(
    client: Client, token: str
) -> None:
    user = _platform_staff()
    grant_elevate(user)
    verified_login(client, user, level=levels.NO_WINDOW)
    html = client.get(f"{PLATFORM}?{urlencode({'token': token})}").text
    assert f'data-next="{PLATFORM}"' in html
    assert form_values(html, token) == []


def test_the_add_a_passkey_link_names_the_page_without_its_query(
    client: Client, token: str
) -> None:
    user = _platform_staff(f"core.{levels.ELEVATE_CODENAME}", staff=True)  # no passkey
    verified_login(client, user, level=levels.NO_WINDOW)
    html = client.get(f"{PLATFORM}?{urlencode({'token': token})}").text
    query = urlencode({"next": PLATFORM, "from": "security"}).replace("&", "&amp;")
    assert f'href="{reverse("mfa:setup")}?{query}"' in html
    assert form_values(html, token) == []


# --- The events and SEO settings in the Wagtail admin


@pytest.mark.parametrize("name", ["events_admin:settings", "seo_admin:settings"])
def test_an_admin_settings_form_posts_to_its_path(client: Client, token: str, name: str) -> None:
    verified_login(client, UserFactory.create(superuser=True))
    site = Site.objects.get(is_default_site=True)
    url = reverse(name)
    response = client.get(f"{url}?{urlencode({'site': site.pk, 'token': token})}")
    assert response.status_code == 200
    html = response.content.decode()
    assert f'action="{url}"' in html
    assert token not in html
