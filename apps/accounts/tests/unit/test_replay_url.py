"""CORE.36: the URL a passkey prompt replays never carries a secret query.

`replay_url` keeps the query of an ordinary request (a replayed GET keeps its filters, a replayed
POST its target), gives the path alone when the query holds a secret (a credential-named parameter
such as `token=`, or a secret path relayed in it), and the home page when the path itself holds
one. Security code: needs human review.
"""

import secrets
from urllib.parse import quote, urlencode

import pytest
from django.test import RequestFactory

from apps.accounts.http import replay_url

pytestmark = pytest.mark.unit

PATH = "/manager/shop/products/"


def _replay(url: str, method: str = "get") -> str:
    return replay_url(getattr(RequestFactory(), method)(url))


@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize(
    "query",
    ["", "page=2&q=x", "q=keyword", "author=me&postcode=10100", "sort=-created&status=draft"],
)
def test_an_ordinary_request_is_replayed_with_its_query(method: str, query: str) -> None:
    url = f"{PATH}?{query}" if query else PATH
    assert _replay(url, method) == url


@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize(
    "name",
    [
        "token",
        "TOKEN",
        "access_token",
        "reset-token",
        "secret",
        "client_secret",
        "password",
        "new_password1",
        "signature",
        "credential",
        "apikey",
        "api_key",
        "key",
        "code",
        "otp",
        "sig",
        "auth",
        "pwd",
        quote("token", safe="").replace("t", "%74"),  # a percent-encoded name
        # A whole word at a camelCase boundary, or in snake, kebab or upper case
        "accessKey",
        "sessionKey",
        "API_KEY",
        "apiToken",
        "authCode",
        "otpCode",
        "HTTPAuth",
        "userPin",
        "pin2",
        "reset-pin",
        "pass",
        "user_pass",
        "userPass",
        "jwt",
        "id-jwt",
        "idJwt",
        "hmac",
        "x_hmac",
        "requestHmac",
        "authorization",
        "Authorisation",
        "x-authorization-header",
        "access%4Bey",  # `accessKey` with a percent-encoded `K`
        "user%5Fpin",  # `user_pin` with a percent-encoded underscore
    ],
)
def test_a_credential_named_parameter_drops_the_query(method: str, name: str) -> None:
    value = secrets.token_urlsafe(24)
    url = f"{PATH}?page=2&{name}={value}"
    replayed = _replay(url, method)
    assert replayed == PATH
    assert value not in replayed


@pytest.mark.parametrize(
    "name",
    [
        "keyword",
        "KEYWORD",
        "keywords",
        "postcode",
        "zipcode",
        "passport",
        "compass",
        "passenger",
        "spinner",
        "pinned",
        "pinboard",
        "author",
        "authorName",
        "signal",
        "coded",
        "jwtish",
        "hmacs",
        "monkey",
        "sessionId",
        "pass%70ort",  # `passport` with a percent-encoded `p`
    ],
)
def test_a_name_that_only_contains_a_short_word_keeps_the_query(name: str) -> None:
    url = f"{PATH}?page=2&{name}=x"
    assert _replay(url) == url


def test_a_secret_path_relayed_in_the_query_drops_the_query() -> None:
    secret = f"/account/password/reset/{secrets.token_urlsafe(24)}/"
    assert _replay(f"{PATH}?{urlencode({'next': secret, 'page': '2'})}") == PATH
    assert _replay(f"{PATH}?next={secret}") == PATH


def test_a_secret_path_goes_home() -> None:
    token = secrets.token_urlsafe(24)
    assert _replay(f"/account/link/{token}/?page=2") == "/"
    assert _replay(f"/vendor/claim/{token}/") == "/"
