"""Keep secrets that travel in URL paths out of the logs (CORE.15).

A secure action link carries its token in the path (`/account/link/<token>/`), and request logs
write paths: Django's `django.request` warnings (a 404 or 405 on the link) and gunicorn's access
log (`mpmv.gunicorn_logging`). Both pass their text through `redact_secret_paths`.

Only paths that route are guaranteed. A hand-edited shape that answers 404 may still be logged
with its token: a `;x` parameter in a fixed segment (`/account;x/password/reset/<T>/`), a
backslash for a slash, or a path-parameter suffix on `reset`. The link is not live there.
"""

import logging
import re
from typing import Final
from urllib.parse import unquote

REDACTED: Final = "[redacted]"
# The segment after /account/link/ (CORE.15), /account/cart-draft/ (ORD.32) or
# /account/password/reset/ (CORE.33), except the fixed Continue route, which holds no secret.
# Matching is deliberately tolerant: case-insensitive, repeated or percent-encoded slashes
# (the WSGI layer decodes `%2F`, the raw request line in an access log does not).
# No quantifier before `account`: the search is unanchored, so a leading `+` made a long run of
# slashes quadratic (and it runs on every request header). `//account` still matches from the
# last slash and the earlier ones stay in the output.
_SLASH: Final = r"(?:/|%2f)"
_SECRET_PATH: Final = re.compile(
    rf"({_SLASH}account{_SLASH}+(?:link|cart-draft|password{_SLASH}+reset){_SLASH}+)"
    r"(?!(?:continue|set|sent)(?:[/?#\s\"']|%2f|$))(?:(?!%2f)[^/?#\s\"'])+",
    re.IGNORECASE,
)


_TOKEN: Final = re.compile(r"[^\s\"']*%[^\s\"']*")


def _redact_encoded_token(match: re.Match[str]) -> str:
    """The whole whitespace-free token if its decoded form names a secret path, else as is.

    Only the ORIGINAL text is ever returned (or the marker): a decoded `%0a` must not become a
    real newline in the log (log forging).
    """
    token = match.group(0)
    decoded = token
    for _ in range(3):
        decoded = unquote(decoded)
    return REDACTED if _SECRET_PATH.search(decoded) else token


def redact_secret_paths(text: str) -> str:
    """`text` with the secret segment of every action link path replaced by `REDACTED`."""
    text = _SECRET_PATH.sub(rf"\g<1>{REDACTED}", text)
    if "%" in text:
        # A percent-encoded letter in a fixed segment (`acc%6Funt`) routes but escapes the regex:
        # test the decoded form of each token (up to three passes, `%252F`) and replace the whole
        # token. The decoded text is only used to decide, never returned.
        text = _TOKEN.sub(_redact_encoded_token, text)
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
