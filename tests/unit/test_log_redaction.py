"""CORE.15: the secret segment of a secure action link never reaches the logs.

The link token is in the URL path (/account/link/<token>/). Django's request log and gunicorn's
access log both write request paths, so both redact that segment.
"""

import datetime as dt
import gc
import logging
import os
import secrets
import subprocess
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from django.conf import settings
from gunicorn.config import Config as GunicornConfig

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


def test_the_token_free_reset_pages_stay_readable() -> None:
    for path in ("/account/password/reset/set/", "/account/password/reset/sent/"):
        assert redact_secret_paths(f"GET {path} HTTP/1.1") == f"GET {path} HTTP/1.1"
    assert redact_secret_paths("GET /account/password/reset/") == "GET /account/password/reset/"
    assert redact_secret_paths("GET /account/password/reset/settle/") == (
        f"GET /account/password/reset/{REDACTED}/"
    )


def test_the_activation_token_is_redacted_but_its_token_free_pages_stay_readable() -> None:
    token = fake_token()
    assert redact_secret_paths(f"GET /account/activate/{token}/ HTTP/1.1") == (
        f"GET /account/activate/{REDACTED}/ HTTP/1.1"
    )
    assert has_secret_path(f"/en/account/activate/{token}/")
    for path in ("/account/activate/", "/account/activate/set/", "/account/activate/sent/"):
        assert redact_secret_paths(f"GET {path} HTTP/1.1") == f"GET {path} HTTP/1.1"
        assert not has_secret_path(path)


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


def _access_line(
    environ: dict[str, str], headers: list[tuple[str, str]], log_format: str = ""
) -> str:
    """The access log line gunicorn writes, through the logger's own atoms wrapper."""
    logger = RedactingLogger.__new__(RedactingLogger)  # atoms() needs no configuration
    resp = SimpleNamespace(status="200 OK", headers=[], sent=10)
    req = SimpleNamespace(headers=headers)
    atoms = logger.atoms(resp, req, environ, dt.timedelta(seconds=1))
    wrapped = RedactingLogger.atoms_wrapper_class(atoms)
    return (log_format or GunicornConfig().access_log_format) % wrapped


def _environ(path: str, referer: str = "", agent: str = "test") -> dict[str, str]:
    return {
        "REQUEST_METHOD": "GET",
        "RAW_URI": path,
        "PATH_INFO": path,
        "SERVER_PROTOCOL": "HTTP/1.1",
        "HTTP_REFERER": referer,
        "HTTP_USER_AGENT": agent,
        "REMOTE_ADDR": "192.0.2.1",
    }


def test_the_gunicorn_access_line_is_redacted() -> None:
    token = fake_token()
    path = f"/account/link/{token}/"
    line = _access_line(
        _environ(path, referer=f'https://example.com{path}?q="x'),
        [("REFERER", f"https://example.com{path}"), ("X-RELAY", f"/acc%6Funt/link/{token}")],
        GunicornConfig().access_log_format + ' %(U)s "%({x-relay}i)s"',
    )
    assert token not in line
    assert f'"GET /account/link/{REDACTED}/ HTTP/1.1"' in line
    assert f' /account/link/{REDACTED}/ "{REDACTED}"' in line
    assert '?q=\\"x"' in line  # quotes are still escaped, after the redaction


def test_hostile_headers_cost_nothing_the_access_line_does_not_read() -> None:
    """Only the atoms the access log format reads are redacted: a request with 100 headers full
    of `a% ` words (the per-word decode pass) must not cost the worker real CPU time."""
    hostile = "a% " * 2_700  # about 8 KB, gunicorn's default header field limit
    headers = [(f"X-JUNK-{n}", hostile) for n in range(100)]
    environ = _environ("/", referer=hostile, agent=hostile)
    best = _best_of(lambda: _access_line(environ, headers), limit=0.1)
    assert best < 0.1, f"{best * 1000:.1f} ms"


class _Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def test_the_access_record_args_hold_no_token() -> None:
    """A structured formatter or handler reads `record.args`, not the line: every way of reading
    the atoms (items, values, a dict copy, repr) gives redacted values only."""
    token = fake_token()
    path = f"/account/link/{token}/"
    config = GunicornConfig()
    config.set("accesslog", "-")
    logger = RedactingLogger(config)
    records = _Records()
    logger.access_log.addHandler(records)
    try:
        resp = SimpleNamespace(status="404 Not Found", headers=[("Location", path)], sent=10)
        req = SimpleNamespace(headers=[("REFERER", f"https://example.com{path}")])
        environ = _environ(path, referer=f"https://example.com/acc%6Funt/link/{token}")
        logger.access(resp, req, environ, dt.timedelta(seconds=1))
    finally:
        logger.access_log.removeHandler(records)
    [record] = records.records
    args = record.args
    assert isinstance(args, Mapping)
    assert token not in record.getMessage()
    assert token not in repr(args)
    assert token not in repr(dict(args))
    assert token not in repr(list(args.values()))
    assert token not in repr(list(args.items()))
    assert args["U"] == f"/account/link/{REDACTED}/"
    assert args["{referer}i"] == f"https://example.com/account/link/{REDACTED}/"
    assert "{raw_uri}e" in args
    assert args["{no-such-header}i"] == "-"


def _best_of(action: Callable[[], object], limit: float, runs: int = 15) -> float:
    """The fastest of up to `runs` runs, with the garbage collector off so that a collection does
    not land on one run. It stops at the first run under `limit`: a cost that really reads the
    hostile headers never gets a fast run, so it still fails, while a slow spell on a shared CI
    runner gets more chances to pass."""
    best = float("inf")
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        for _ in range(runs):
            best = min(best, _timed(action))
            if best < limit:
                break
    finally:
        if was_enabled:
            gc.enable()
    return best


def _timed(action: Callable[[], object]) -> float:
    start = time.perf_counter()
    action()
    return time.perf_counter() - start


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
    "/account/password/reset/",
    "/account/activate/",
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


# Attacker-controlled text of about `n` characters (a request line, a header, a log message).
HOSTILE: dict[str, Callable[[int], str]] = {
    "slashes": lambda n: "/" * n,
    "account prefixes": lambda n: "/account/" * (n // 9),
    "upper-case prefixes": lambda n: "/ACCOUNT/" * (n // 9),
    "apply prefixes": lambda n: "/vendor/apply/" * (n // 14),
    "terms prefixes": lambda n: "/vendor/terms/" * (n // 14),
    "continue routes": lambda n: "/account/link/continue" * (n // 22),
    "long segment": lambda n: "/vendor/claim/" + "a" * n + "\x00",
    "request line": lambda n: "GET /" + "x/" * (n // 2) + " HTTP/1.1",
    "slashes after a prefix": lambda n: "/account" + "/" * n + "x",
    "encoded slashes": lambda n: "%2faccount" + "%2f" * (n // 3) + "x",
    "mixed slashes": lambda n: "/vendor" + "%2F/" * (n // 4) + "x",
    "long word then percent": lambda n: "a" * n + " %",
    "percent run": lambda n: "%" * n,
    "encoded percent run": lambda n: "%25" * (n // 3),
    "encoded letters": lambda n: "/acc%6Funt" * (n // 10),
    "broken escapes": lambda n: "/account/link/" + "%2" * (n // 2),
    "short words with percent": lambda n: "a% " * (n // 3),
}
SMALL, LARGE = 25_000, 100_000


@pytest.mark.parametrize("name", HOSTILE)
def test_the_redaction_is_linear_on_long_hostile_text(name: str) -> None:
    """A request line or header is attacker-controlled and the filter runs on every log record.
    No nested or adjacent unbounded quantifiers over the same characters: 100 KB stays well
    inside half a second, and four times the text costs at most about four times the time (8x
    allowed for noise; the minimum of seven runs, with a floor so that sub-millisecond runs do not
    turn timer noise into a failure). The two sizes are timed in turn, so a slow spell on a shared
    CI runner slows both and does not land on the large text alone."""
    small, large = _best_pair(HOSTILE[name](SMALL), HOSTILE[name](LARGE))
    assert large < 0.5, f"{large * 1000:.1f} ms"
    assert large <= 8 * max(small, 0.005), f"{small * 1000:.1f} ms, then {large * 1000:.1f} ms"


def _best_pair(
    small_text: str, large_text: str, rounds: int = 7, max_rounds: int = 25
) -> tuple[float, float]:
    """The fastest run of each text, alternating small and large in every round, with the
    garbage collector off so that a collection does not land on one run. After `rounds` rounds
    it keeps sampling (up to `max_rounds`) only while the best times still look superlinear: a
    quadratic cost never gets a fast run at the large size, so it still fails, while a noisy
    shared runner gets more chances to show its true speed."""
    small = large = float("inf")
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        for done in range(1, max_rounds + 1):
            small = min(small, _duration(small_text))
            large = min(large, _duration(large_text))
            if done >= rounds and large <= 8 * max(small, 0.005):
                break
    finally:
        if was_enabled:
            gc.enable()
    return small, large


def _duration(text: str) -> float:
    start = time.perf_counter()
    redact_secret_paths(text)
    has_secret_path(text)
    return time.perf_counter() - start
