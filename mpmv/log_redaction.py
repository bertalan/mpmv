"""Keep secrets that travel in URL paths out of the logs (CORE.15).

A secure action link carries its token in the path (`/account/link/<token>/`), as do the staff
cart-draft link and the vendor claim, terms and application links, and request logs
write paths: Django's `django.request` warnings (a 404 or 405 on the link) and gunicorn's access
log (`mpmv.gunicorn_logging`). Both pass their text through `redact_secret_paths`.

The same patterns keep such a path out of the language switcher of a page that would otherwise
echo its own path or query (`has_secret_path`, CORE.34); an error page (403, 404, CSRF failure)
never echoes them at all, its switch always goes home. Every new token-bearing route belongs in
`_SECRET_PATH`: the logs and the pages follow.

Covered: every shape that routes to a token view, and the mistyped shapes listed in
`_SECRET_PATH` (any case, a language prefix, repeated or `%2F` slashes, percent-encoded letters,
a query string, a trailing typo). Not covered, a known residual of the request log only: a `;x`
parameter in a fixed segment (`/account;x/link/<token>/`) or a backslash for a slash. Such a URL
routes nowhere and answers the generic 404, whose page holds no path; only someone who already
holds the token and edits the URL by hand produces it, and its log line keeps the token.
"""

import logging
import re
from collections.abc import Iterable
from typing import Final
from urllib.parse import parse_qsl, unquote

REDACTED: Final = "[redacted]"
# The secret segment of every route that carries one in its path, under any language prefix:
# - /account/link/<token>/ (CORE.15), /account/cart-draft/<token>/ (ORD.32) and
#   /account/quote/<token>/ (SHP.9), except their fixed Continue route, which holds no secret;
#   /account/password/reset/<token>/ (CORE.33) and /account/activate/<token>/ (CORE.19), except
#   the fixed `set` and `sent` routes;
# - /vendor/claim/<key>/ (VEN.24), /vendor/terms/<token>/ and its /pdf/ (VEN.35), and
#   /vendor/apply/confirm|cancel/<key>/ (VEN.22).
# A new token-bearing route is one more alternative in its group: an /account/ route goes in
# `_ACCOUNT_ROUTES` (the customer password reset of CORE.33 adds `password{_SLASH}+reset{_SLASH}+`
# with its own `(?!(?:set|sent)...)` exclusion), a /vendor/ route in `_VENDOR_ROUTES`.
# Matching is tolerant, as a hand-edited link still routes or answers the 404: any case, repeated
# slashes and `%2F` (the WSGI layer decodes it; an access log line keeps it raw). Percent-encoded
# letters are caught by decoding (`has_secret_path`, `_redact_encoded_word`).
# Keep it linear on hostile text (it runs, unanchored, on every log line and request header):
# every branch opens with a literal, `{_SLASH}+` only follows a literal, and the segment is one
# greedy run with nothing after it. Nothing unbounded before `account` or `vendor`: a leading
# `{_SLASH}+` retried at every slash of a long run is quadratic. `//account` still matches from
# its last slash. (tests/security/test_redos.py sweeps this file; the unit tests time it.)
_SLASH: Final = r"(?:/|%2f)"
_END: Final = r"(?:[/?#\s\"']|%2f|$)"
_ACCOUNT_ROUTES: Final = (
    rf"(?:link|cart-draft|quote){_SLASH}+(?!continue{_END})"
    rf"|password{_SLASH}+reset{_SLASH}+(?!(?:set|sent){_END})"
    rf"|activate{_SLASH}+(?!(?:set|sent){_END})"
)
_VENDOR_ROUTES: Final = rf"(?:claim|terms|apply{_SLASH}+(?:confirm|cancel)){_SLASH}+"
_SECRET_PATH: Final = re.compile(
    rf"({_SLASH}account{_SLASH}+(?:{_ACCOUNT_ROUTES})|{_SLASH}vendor{_SLASH}+(?:{_VENDOR_ROUTES}))"
    r"(?:(?!%2f)[^/?#\s\"'])+",
    re.IGNORECASE,
)
# One whitespace- and quote-free word of a log line: a greedy run with nothing after it.
_WORD: Final = re.compile(r"[^\s\"']+")
_DECODE_PASSES: Final = 3  # `%25` nested twice still routes after the server's own decoding


def has_secret_path(path: str) -> bool:
    """Whether `path` holds the secret segment of a token-bearing route, anywhere in it: under a
    language prefix, in a query string, in any case, with repeated or encoded slashes, with a
    trailing typo, or with percent-encoded letters (decoded up to three times)."""
    for _ in range(_DECODE_PASSES + 1):
        if _SECRET_PATH.search(path):
            return True
        decoded = unquote(path)
        if decoded == path:
            return False
        path = decoded
    return False


# Query parameters named like a credential (CORE.36). A name is secret when it holds one of
# `_SECRET_NAME_PARTS` anywhere (`resetToken`, `client_secret`, `x-authorization`), or when one of
# its words is in `_SECRET_NAME_WORDS` (`key` but not `keyword`, `code` but not `postcode`, `pass`
# but not `passport`, `pin` but not `spinner`). Shared by the passkey prompt's replay URL
# (`apps.accounts.http.replay_url`) and the language switcher (CORE.37).
_SECRET_NAME_PARTS: Final = (
    "token",
    "secret",
    "passw",
    "signature",
    "credential",
    "apikey",
    "authoriz",
    "authoris",
)
_SECRET_NAME_WORDS: Final = frozenset(
    {"key", "code", "otp", "sig", "auth", "pwd", "pass", "pin", "jwt", "hmac"}
)
# The words of a name. Boundary rule: any character other than a letter or digit separates words
# (snake, kebab, dotted names), and so does a camelCase step: a capital after a lowercase letter
# or digit starts a word (`accessKey` is `access` + `Key`, `pin2` is `pin` + `2`), and a run of
# capitals is one word, its last capital starting the next word when a lowercase letter follows
# (`HTTPAuth` is `HTTP` + `Auth`). Each branch is one character class run, nothing nested, so
# the scan stays linear.
_NAME_WORD: Final = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")


def _is_secret_name(name: str) -> bool:
    lowered = name.lower()
    return any(part in lowered for part in _SECRET_NAME_PARTS) or any(
        word.lower() in _SECRET_NAME_WORDS for word in _NAME_WORD.findall(name)
    )


def has_secret_query_name(query: str | Iterable[str]) -> bool:
    """Whether a query parameter is named like a credential. `query` is a raw query string, or the
    parameter names (a `QueryDict` iterates its names). Names are percent-decoded up to three
    more times, as `has_secret_path` decodes."""
    names = (
        (name for name, _ in parse_qsl(query, keep_blank_values=True))
        if isinstance(query, str)
        else query
    )
    for name in names:
        for _ in range(_DECODE_PASSES + 1):
            if _is_secret_name(name):
                return True
            decoded = unquote(name)
            if decoded == name:
                break
            name = decoded
    return False


def _redact_encoded_word(match: re.Match[str]) -> str:
    """The marker for a word whose decoded form names a secret path, else the word as is.

    Decoding only decides: the original text (or the marker) is returned, never the decoded one,
    which could turn `%0a` into a real line break in the log (log forging). The markers the first
    pass already put in are left out of the test, so the rest of such a word is kept.
    """
    word = match.group(0)
    if "%" not in word:
        return word
    return REDACTED if has_secret_path(word.replace(REDACTED, "")) else word


def redact_secret_paths(text: str) -> str:
    """`text` with the secret segment of every token-bearing path replaced by `REDACTED`; a word
    that names one only once percent-decoded (`acc%6Funt`) is replaced whole."""
    text = _SECRET_PATH.sub(rf"\g<1>{REDACTED}", text)
    if "%" in text:
        text = _WORD.sub(_redact_encoded_word, text)
    return text


class RedactSecretPaths(logging.Filter):
    """Rewrite a record whose message names an action link path; never drops a record.

    On a logger it runs before the record propagates, so every handler (console, admin email)
    sees the redacted message.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = redact_secret_paths(message)
        if redacted != message:
            record.msg, record.args = redacted, None
        return True
