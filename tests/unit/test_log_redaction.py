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


# Every route whose path carries a secret, as `{key}` (CORE.15, ORD.32, VEN.22, VEN.24, VEN.35).
SECRET_ROUTES = (
    "/account/link/{key}/",
    "/account/cart-draft/{key}/",
    "/vendor/claim/{key}/",
    "/vendor/terms/{key}/",
    "/vendor/terms/{key}/pdf/",
    "/vendor/apply/confirm/{key}/",
    "/vendor/apply/cancel/{key}/",
)
# The shapes a mistyped or relayed link takes: a language prefix, no trailing slash, a query
# string, a trailing typo.
SHAPES = ("/it{path}", "{path_no_slash}", "{path}?utm_source=mail", "{path}typo/")


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("route", SECRET_ROUTES)
def test_every_secret_route_is_redacted_in_every_shape(route: str, shape: str) -> None:
    """CORE.34: the logs and the 404 page's switcher share these patterns."""
    token = fake_token()
    path = route.format(key=token)
    text = shape.format(path=path, path_no_slash=path.rstrip("/"))
    assert has_secret_path(text)
    redacted = redact_secret_paths(f'GET {text} HTTP/1.1 "https://example.com{text}"')
    assert token not in redacted
    assert redacted.count(REDACTED) == 2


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
