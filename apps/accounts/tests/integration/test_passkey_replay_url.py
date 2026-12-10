"""CORE.36: the passkey prompt of a sensitive action never replays a secret query.

The `requires_level` refusal renders a replay form ("Do it once") and the passkey window's
`data-next`, both naming the request to replay. Requested with `?token=<value>` or with a `next`
that holds a reset-style secret path, both name the path alone; an ordinary filtered request
(`?page=2&q=x`) is still replayed with its query. The secret path reaches the page nowhere; the
plain token is read outside the language switcher, which keeps a query holding no secret path
(CORE.34, as the CORE.35 tests read it). Security code: needs human review.
"""

import html
import re
import secrets
from urllib.parse import urlencode

import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts import levels
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import grant_elevate, verified_login

pytestmark = [pytest.mark.django_db, pytest.mark.urls("apps.accounts.tests.integration.urls")]

_REPLAY_ACTION = re.compile(r'<form id="replay-form"[^>]*\baction="([^"]*)"')
_DATA_NEXT = re.compile(r'data-next="([^"]*)"')
_SWITCHER = re.compile(r'<nav class="language-switcher.*?</nav>', re.DOTALL)


@pytest.fixture
def elevator(client: Client) -> Client:
    """Staff who may confirm a sensitive action, with no passkey window open."""
    user = UserFactory.create(staff=True)
    grant_elevate(user)
    verified_login(client, user, level=levels.NO_WINDOW)
    return client


def _prompt(client: Client, method: str, url: str) -> str:
    response = getattr(client, method)(url, {"rows": "all"} if method == "post" else None)
    assert response.status_code == 403
    assert 'data-passkey="once"' in response.text, "the prompt must offer the replay"
    text: str = response.text
    return text


def _replays(page: str) -> tuple[str, str]:
    """The replay form's action and the passkey window's `data-next`, unescaped."""
    action = _REPLAY_ACTION.search(page)
    data_next = _DATA_NEXT.search(page)
    assert action is not None
    assert data_next is not None
    return html.unescape(action.group(1)), html.unescape(data_next.group(1))


@pytest.mark.parametrize("method", ["get", "post"])
def test_a_token_in_the_query_is_not_replayed(elevator: Client, method: str) -> None:
    path = reverse("test-export")
    token = secrets.token_urlsafe(24)
    page = _prompt(elevator, method, f"{path}?{urlencode({'page': '2', 'token': token})}")
    assert token not in _SWITCHER.sub("", page)
    assert _replays(page) == (path, path)


@pytest.mark.parametrize("method", ["get", "post"])
def test_a_secret_path_in_the_query_is_not_replayed(elevator: Client, method: str) -> None:
    path = reverse("test-export")
    secret = f"/account/password/reset/{secrets.token_urlsafe(24)}/"
    page = _prompt(elevator, method, f"{path}?{urlencode({'next': secret})}")
    assert secret.split("/")[-2] not in page
    assert _replays(page) == (path, path)


@pytest.mark.parametrize("method", ["get", "post"])
def test_an_ordinary_filtered_request_is_replayed_with_its_query(
    elevator: Client, method: str
) -> None:
    url = f"{reverse('test-export')}?page=2&q=x"
    page = _prompt(elevator, method, url)
    assert _replays(page) == (url, url)
