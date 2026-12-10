"""CORE.37: the language switcher never carries a credential-named query.

A page requested with `?token=<value>` (or any parameter named like a credential, CORE.36) keeps
its path in the switcher but drops the whole query; an ordinary query (`?page=2&sort=price`,
`?keyword=x`, `?postcode=1`) stays. Security code: needs human review."""

import html
import re
import secrets
from typing import Any
from urllib.parse import urlencode

import pytest
from django.test import Client

from tests.i18n import language_prefix, other_language

pytestmark = pytest.mark.django_db

_SWITCHER = re.compile(r'<nav class="language-switcher.*?</nav>', re.DOTALL)
_NEXT = re.compile(r'name="next" value="([^"]*)"')


def _next_values(page: str) -> list[str]:
    found = [html.unescape(v) for block in _SWITCHER.findall(page) for v in _NEXT.findall(block)]
    assert found, "the switcher must be on the page"
    return found


@pytest.mark.parametrize("name", ["token", "access_token", "client_secret", "authCode", "pin"])
def test_a_credential_named_query_is_dropped_from_the_switcher(
    client: Client, seeded: Any, name: str
) -> None:
    value = secrets.token_urlsafe(24)
    page = client.get(f"/?{urlencode({'page': '2', name: value})}").content.decode()
    assert value not in html.unescape(page)
    targets = _next_values(page)
    assert f"{language_prefix(other_language())}/" in targets
    assert all("?" not in target for target in targets), targets


@pytest.mark.parametrize("query", ["page=2&sort=price", "keyword=x", "postcode=1"])
def test_an_ordinary_query_stays_in_the_switcher(client: Client, seeded: Any, query: str) -> None:
    page = client.get(f"/?{query}").content.decode()
    targets = _next_values(page)
    assert f"{language_prefix(other_language())}/?{query}" in targets, targets
