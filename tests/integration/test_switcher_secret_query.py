"""CORE.34: a secret path in the query string never reaches the language switcher.

The switcher keeps the query string on the page it links to (I18N.11), and the account layout's
`next` is the full path. A query that names a secret path (a relayed link to an action link)
is dropped instead: the switch keeps the page, without its query, or goes home.
"""

import re
import secrets

import pytest
from django.test import Client
from pytest_django.fixtures import Settings

from apps.cms.services import seed_site
from tests.i18n import language_prefix, other_language

pytestmark = pytest.mark.django_db

QUERIES = (
    "?from=/account/link/{key}/",
    "?from=%2Faccount%2Flink%2F{key}%2F",
    "?from=/ACCOUNT//LINK/{key}/",
    "?from=%2Facc%256Funt%2Flink%2F{key}",
)


def _next_values(html: str) -> list[str]:
    return re.findall(r'name="next" value="([^"]*)"', html)


@pytest.fixture(autouse=True)
def site() -> None:
    seed_site()


@pytest.mark.parametrize("theme", ["base", "ride"])
@pytest.mark.parametrize("query", QUERIES)
@pytest.mark.parametrize("url", ["/", "{other}", "/account/login/"])
def test_a_secret_in_the_query_string_is_not_echoed(
    client: Client, settings: Settings, theme: str, query: str, url: str
) -> None:
    settings.MPMV_THEME_DEFAULT = theme
    url = url.format(other=f"{language_prefix(other_language())}/")
    key = secrets.token_urlsafe(32)
    response = client.get(url + query.format(key=key))
    assert response.status_code == 200
    html = response.content.decode()
    values = _next_values(html)
    assert values  # the switcher is there
    assert not [value for value in values if key in value]
    if url != "/account/login/":
        assert key not in html
    # The sign-in form posts back to its own full URL to keep its `?next=`: that is the address
    # the visitor is already on, not the switcher's echo.


@pytest.mark.parametrize("url", ["/", "/account/login/"])
def test_a_harmless_query_string_is_kept(client: Client, url: str) -> None:
    response = client.get(url + "?utm_source=mail")
    assert any("utm_source=mail" in value for value in _next_values(response.content.decode()))
