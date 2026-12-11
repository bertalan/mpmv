"""CORE.37: `has_secret_query_name` (moved from the passkey replay helper, CORE.36) tells a query
with a credential-named parameter from an ordinary one. Security code: needs human review."""

import secrets
from urllib.parse import quote, urlencode

import pytest

from mpmv.log_redaction import has_secret_query_name

pytestmark = pytest.mark.unit

SECRET_NAMES = [
    "token",
    "TOKEN",
    "access_token",
    "reset-token",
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
    "pass",
    "pin",
    "jwt",
    "hmac",
    "accessKey",
    "authCode",
    "userPin",
    "HTTPAuth",
    "pin2",
    "x-authorization",
    "authorisation",
    quote("token", safe="").replace("t", "%74"),
    quote(quote("token", safe=""), safe=""),
]
HARMLESS = ["page", "sort", "q", "keyword", "postcode", "passport", "compass", "spinner", "pinned"]


@pytest.mark.parametrize("name", SECRET_NAMES)
def test_a_credential_named_parameter_is_secret(name: str) -> None:
    value = secrets.token_urlsafe(8)
    assert has_secret_query_name(f"page=2&{name}={value}")
    assert has_secret_query_name(urlencode({"page": "2", name: value}))
    assert has_secret_query_name([name])  # the names of a QueryDict


@pytest.mark.parametrize("name", HARMLESS)
def test_an_ordinary_parameter_is_not_secret(name: str) -> None:
    assert not has_secret_query_name(f"{name}=1&page=2")
    assert not has_secret_query_name([name, "page"])


def test_an_empty_query_is_not_secret() -> None:
    assert not has_secret_query_name("")
    assert not has_secret_query_name([])


def test_a_value_named_like_a_credential_is_not_a_name() -> None:
    assert not has_secret_query_name("q=token&sort=password")


def test_a_bare_parameter_without_a_value_counts() -> None:
    assert has_secret_query_name("page=2&token")
