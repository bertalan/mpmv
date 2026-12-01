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
from mpmv.log_redaction import REDACTED, RedactSecretPaths, redact_secret_paths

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


@pytest.mark.parametrize(
    "template",
    [
        "/account/password%2Freset/{t}/",
        "/account/password%2freset/{t}/",
        "/account%2Fpassword/reset/{t}/",
        "/account//password/reset/{t}/",
        "/account/password//reset/{t}/",
        "/account/password/reset//{t}/",
        "//account/link/{t}/",
        "/Account/Password/Reset/{t}/",
        "/ACCOUNT/LINK/{t}",
        "/account/cart-draft/{t}?x=1",
        "/account/link%2F{t}/",
        "/account/password/reset/{t}#frag",
        "/it/account/password/reset/{t}/extra/",
        "/acc%6Funt/password/reset/{t}/",
        "/account/pass%77ord/reset/{t}/",
        "/account/password/res%65t/{t}/",
        "/account/password%252Freset/{t}/",
        "/acc%256Funt/link/{t}/",
    ],
)
def test_odd_url_shapes_never_keep_the_token(template: str) -> None:
    token = fake_token()
    line = f"GET {template.format(t=token)} HTTP/1.1"
    assert token not in redact_secret_paths(line)
    assert REDACTED in redact_secret_paths(line)


def test_the_token_free_reset_pages_stay_readable() -> None:
    for path in ("/account/password/reset/set/", "/account/password/reset/sent/"):
        assert redact_secret_paths(f"GET {path} HTTP/1.1") == f"GET {path} HTTP/1.1"
    assert redact_secret_paths("GET /account/password/reset/settle/") == (
        f"GET /account/password/reset/{REDACTED}/"
    )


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


def test_the_password_reset_token_is_redacted_but_the_request_page_is_kept() -> None:
    token = fake_token()
    line = f'GET /account/password/reset/{token}/ HTTP/1.1 "https://example.com/account/password/reset/{token}/"'
    redacted = redact_secret_paths(line)
    assert token not in redacted
    assert redacted.count(f"/account/password/reset/{REDACTED}/") == 2
    assert redact_secret_paths("GET /account/password/reset/") == "GET /account/password/reset/"


HOSTILE_RUNS = ("/", "%2F", "/account/" * 1000, "%" * 8190)


@pytest.mark.parametrize("run", HOSTILE_RUNS)
def test_redaction_stays_linear_on_hostile_header_values(run: str) -> None:
    """A long run of slashes once made the regex quadratic (22 s for 21 headers, CORE.33)."""
    value = (run * (8190 // len(run) + 1))[:8190]
    started = time.perf_counter()
    for _ in range(40):  # 20 headers, each redacted twice by RedactingLogger
        redact_secret_paths(value)
    assert time.perf_counter() - started < 1.0


BIG = 100_000
HOSTILE_100KB = (
    "a" * BIG + " %",
    "a" * BIG + " %25",
    "/" * BIG,
    "%2f" * (BIG // 3),
    "%" * BIG,
    "%25" * (BIG // 3),
    "/account/" * (BIG // 9),
    "/account/password/reset/" * (BIG // 24),
    "/account/password/reset/" + "a" * BIG,
    "a%" * (BIG // 2),
    "a " * (BIG // 2),
)


@pytest.mark.parametrize("text", HOSTILE_100KB, ids=range(len(HOSTILE_100KB)))
def test_one_pass_over_100kb_of_hostile_text_is_under_50ms(text: str) -> None:
    """The long word before ` %` made the old per-word pattern quadratic (19 s, CORE.33)."""
    started = time.perf_counter()
    redact_secret_paths(text)
    assert time.perf_counter() - started < 0.05


def test_the_gunicorn_atoms_stay_fast_with_many_slash_headers() -> None:
    value = "/" * 8190
    headers = [(f"X-H{i}", value) for i in range(100)]
    environ = {
        "REQUEST_METHOD": "GET",
        "RAW_URI": "/",
        "PATH_INFO": "/",
        "SERVER_PROTOCOL": "HTTP/1.1",
    }
    environ |= {f"HTTP_X_H{i}": value for i in range(100)}
    resp = SimpleNamespace(status="200 OK", headers=[], sent=10)
    req = SimpleNamespace(headers=headers)
    logger = RedactingLogger.__new__(RedactingLogger)
    started = time.perf_counter()
    logger.atoms(resp, req, environ, dt.timedelta(seconds=1))
    assert time.perf_counter() - started < 1.0


def test_encoded_newlines_never_become_real_newlines() -> None:
    """A decoded `%0d%0a` must not forge a log line; the rest of the line stays as written."""
    token = fake_token()
    line = f"GET /x%0d%0aFORGED /acc%6Funt/link/{token}/ HTTP/1.1 tail%0a"
    out = redact_secret_paths(line)
    assert token not in out
    assert "\n" not in out
    assert "\r" not in out
    assert out.startswith("GET /x%0d%0aFORGED ")
    assert out.endswith(" HTTP/1.1 tail%0a")
    assert REDACTED in out


def test_encoded_newline_inside_the_secret_token_is_not_decoded() -> None:
    token = fake_token()
    out = redact_secret_paths(f"/account/link/%0a{token}/")
    assert "\n" not in out
    assert token not in out
