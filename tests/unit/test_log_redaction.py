"""CORE.15: the secret segment of a secure action link never reaches the logs.

The link token is in the URL path (/account/link/<token>/). Django's request log and gunicorn's
access log both write request paths, so both redact that segment.
"""

import datetime as dt
import logging
import os
import secrets
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from django.conf import settings

from mpmv.gunicorn_logging import RedactingLogger
from mpmv.log_redaction import REDACTED, RedactSecretPaths, has_secret_path, redact_secret_paths

ROOT = Path(__file__).resolve().parents[2]
ENTRYPOINT = ROOT / "deploy" / "container" / "entrypoint.sh"


def fake_token() -> str:
    return f"{secrets.token_urlsafe(24)}:{secrets.token_urlsafe(8)}:{secrets.token_urlsafe(32)}"


def test_the_link_segment_is_redacted_wherever_it_appears() -> None:
    token = fake_token()
    line = f'GET /account/link/{token}/ HTTP/1.1 "https://example.com/account/link/{token}/"'
    redacted = redact_secret_paths(line)
    assert token not in redacted
    assert redacted.count(f"/account/link/{REDACTED}/") == 2


def test_the_continue_path_and_other_paths_are_kept() -> None:
    assert redact_secret_paths("POST /account/link/continue/") == "POST /account/link/continue/"
    assert redact_secret_paths("GET /en/shop/link/abc/") == "GET /en/shop/link/abc/"


def test_the_filter_rewrites_the_record_message() -> None:
    token = fake_token()
    record = logging.LogRecord(
        "django.request",
        logging.WARNING,
        __file__,
        1,
        "Method Not Allowed (%s): %s",
        ("POST", f"/account/link/{token}/"),
        None,
    )
    assert RedactSecretPaths().filter(record)
    assert record.getMessage() == f"Method Not Allowed (POST): /account/link/{REDACTED}/"


def test_settings_attach_the_filter_to_the_request_log_and_the_console() -> None:
    config: dict[str, Any] = settings.LOGGING
    [name] = [k for k, v in config["filters"].items() if v["()"].endswith(".RedactSecretPaths")]
    assert name in config["loggers"]["django.request"]["filters"]
    assert name in config["handlers"]["console"]["filters"]


def test_the_gunicorn_access_log_atoms_are_redacted() -> None:
    token = fake_token()
    path = f"/account/link/{token}/"
    environ = {
        "REQUEST_METHOD": "GET",
        "RAW_URI": path,
        "PATH_INFO": path,
        "SERVER_PROTOCOL": "HTTP/1.1",
        "HTTP_REFERER": f"https://example.com{path}",
        "REMOTE_ADDR": "192.0.2.1",
    }
    resp = SimpleNamespace(status="200 OK", headers=[], sent=10)
    req = SimpleNamespace(headers=[("REFERER", f"https://example.com{path}")])
    logger = RedactingLogger.__new__(RedactingLogger)  # atoms() needs no configuration

    atoms = logger.atoms(resp, req, environ, dt.timedelta(seconds=1))

    assert token not in repr(atoms)
    assert atoms["r"] == f"GET /account/link/{REDACTED}/ HTTP/1.1"
    assert atoms["U"] == f"/account/link/{REDACTED}/"


def test_the_web_role_runs_gunicorn_with_the_redacting_logger(tmp_path: Path) -> None:
    fake = tmp_path / "gunicorn"
    fake.write_text('#!/bin/sh\necho "gunicorn $*"\n')
    fake.chmod(0o755)
    result = subprocess.run(  # noqa: S603 (fixed script path, test-controlled arguments)
        ["/bin/sh", str(ENTRYPOINT), "web"],
        env={"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert "--logger-class mpmv.gunicorn_logging.RedactingLogger" in result.stdout
    assert "--access-logfile -" in result.stdout


# Every route whose path carries a secret, up to the secret segment (CORE.15, ORD.32, VEN.22,
# VEN.24, VEN.35).
SECRET_PREFIXES = (
    "/account/link/",
    "/account/cart-draft/",
    "/vendor/claim/",
    "/vendor/terms/",
    "/vendor/apply/confirm/",
    "/vendor/apply/cancel/",
)
# How a mistyped, relayed or hand-edited link spells the fixed part. Each one still routes, or
# answers the generic 404, so each must be caught (CORE.34). Every prefix has an "o" to encode.
PREFIX_SHAPES: dict[str, Callable[[str], str]] = {
    "as is": lambda prefix: prefix,
    "language prefix": lambda prefix: "/it" + prefix,
    "upper case": str.upper,
    "repeated slashes": lambda prefix: prefix.replace("/", "//"),
    "encoded slashes": lambda prefix: prefix.replace("/", "%2F"),
    "encoded letter": lambda prefix: prefix.replace("o", "%6F", 1),
    "double-encoded letter": lambda prefix: prefix.replace("o", "%256F", 1),
}
# What follows the secret: the slash, nothing, a query string, a trailing typo, the terms PDF.
TAILS = ("/", "", "/?utm_source=mail", "/typo/", "/pdf/")


@pytest.mark.parametrize("tail", TAILS)
@pytest.mark.parametrize("shape", PREFIX_SHAPES)
@pytest.mark.parametrize("prefix", SECRET_PREFIXES)
def test_every_secret_route_is_redacted_in_every_shape(prefix: str, shape: str, tail: str) -> None:
    """CORE.34: the logs and the 404 page's switcher share these patterns."""
    token = fake_token()
    text = PREFIX_SHAPES[shape](prefix) + token + tail
    assert has_secret_path(text)
    line = f'GET {text} HTTP/1.1 "https://example.com{text}"'
    redacted = redact_secret_paths(line)
    assert token not in redacted
    assert redacted.count(REDACTED) == 2
    assert redacted.startswith("GET ")
    assert redacted.endswith('"')


def test_a_secret_path_in_a_query_string_is_found() -> None:
    token = fake_token()
    for query in (
        f"/?next=/account/link/{token}/",
        f"/?next=%2Faccount%2Flink%2F{token}",
        f"/?next=%252Facc%25256Funt%252Flink%252F{token}",
    ):
        assert has_secret_path(query)
        assert token not in redact_secret_paths(query)


def test_redaction_never_returns_decoded_text() -> None:
    """Decoding only decides: `%0d%0a` must not become a real line break (log forging), and the
    text around the secret is kept byte for byte."""
    token = fake_token()
    line = f"GET /acc%6Funt/link/{token}%0d%0aFORGED HTTP/1.1 /search/?q=%0a%25 /plain/"
    redacted = redact_secret_paths(line)
    assert token not in redacted
    assert "\n" not in redacted
    assert "\r" not in redacted
    assert "FORGED" not in redacted  # the whole encoded word goes
    assert redacted == f"GET {REDACTED} HTTP/1.1 /search/?q=%0a%25 /plain/"


def test_a_word_already_redacted_keeps_its_other_parts() -> None:
    token = fake_token()
    line = f"GET /account/link/{token}/?q=%20x HTTP/1.1"
    assert redact_secret_paths(line) == f"GET /account/link/{REDACTED}/?q=%20x HTTP/1.1"


@pytest.mark.parametrize(
    "path",
    [
        "/account/link/continue/",
        "/account/cart-draft/continue/",
        "/it/no-such-page/",
        "/vendor/apply/",
        "/vendor/apply/sent/",
        "/it/vendor/apply/",
        "/vendor/terms/",
        "/vendor/claims/",
        "/en/shop/link/abc/",
        "/ACCOUNT/LINK/CONTINUE/",
        "/account%2Flink%2Fcontinue",
        "/acc%6Funt/link/continue/",
        "/search/?q=%0a%0d%25",
        "/account//vendor/",
    ],
)
def test_paths_without_a_secret_are_kept(path: str) -> None:
    assert not has_secret_path(path)
    assert redact_secret_paths(path) == path


@pytest.mark.parametrize(
    "text",
    [
        "/" * 100_000,
        "/account/" * 12_000,
        "/vendor/apply/" * 8_000,
        "/vendor/terms/" * 8_000,
        "/account/link/continue" * 5_000,
        "/vendor/claim/" + "a" * 100_000 + "\x00",
        "GET /" + "x/" * 50_000 + " HTTP/1.1",
        "/ACCOUNT/" * 12_000,
        "/account" + "/" * 100_000 + "x",
        "%2faccount" + "%2f" * 33_000 + "x",
        "/vendor" + "%2F/" * 25_000 + "x",
        "a" * 100_000 + " %",
        "%" * 100_000,
        "%25" * 33_000,
        "/acc%6Funt" * 10_000,
        "/account/link/" + "%2" * 33_000,
    ],
)
def test_the_redaction_is_linear_on_long_hostile_text(text: str) -> None:
    """A request line or header is attacker-controlled and the filter runs on every log record:
    one pass over 100 KB must stay far below 50 ms (no nested or adjacent unbounded quantifiers
    over the same characters)."""
    best = min(_duration(text) for _ in range(3))
    assert best < 0.05, f"{best * 1000:.1f} ms"


def _duration(text: str) -> float:
    start = time.perf_counter()
    redact_secret_paths(text)
    has_secret_path(text)
    return time.perf_counter() - start
