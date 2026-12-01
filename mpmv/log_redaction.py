"""Keep secrets that travel in URL paths out of the logs (CORE.15).

A secure action link carries its token in the path (`/account/link/<token>/`), as do the staff
cart-draft link and the vendor claim, terms and application links, and request logs
write paths: Django's `django.request` warnings (a 404 or 405 on the link) and gunicorn's access
log (`mpmv.gunicorn_logging`). Both pass their text through `redact_secret_paths`.

The same patterns keep such a path out of the HTML of a page that runs no view, such as the
generic 404 of a mistyped link (`has_secret_path`, CORE.34). Every new token-bearing
route belongs in `_SECRET_PATH`: the logs and the pages follow.
"""

import logging
import re
from typing import Final

REDACTED: Final = "[redacted]"
# The secret segment of every route that carries one in its path, under any language prefix:
# - /account/link/<token>/ (CORE.15) and /account/cart-draft/<token>/ (ORD.32), except their
#   fixed Continue route, which holds no secret;
# - /vendor/claim/<key>/ (VEN.24), /vendor/terms/<token>/ and its /pdf/ (VEN.35), and
#   /vendor/apply/confirm|cancel/<key>/ (VEN.22).
# A new token-bearing route is one more literal branch here. Keep the pattern linear on hostile
# text (it runs, unanchored, on every request log line): literal prefixes only, then a single
# greedy run of the segment's characters with nothing after it to backtrack into. No unbounded
# quantifier may precede the literals or repeat next to another over the same characters
# (tests/security/test_redos.py sweeps this file; tests/unit/test_log_redaction.py times it).
_SECRET_PATH: Final = re.compile(
    r"(/account/(?:link|cart-draft)/(?!continue(?:[/?#\s\"']|$))"
    r"|/vendor/(?:claim|terms|apply/(?:confirm|cancel))/)"
    r"[^/?#\s\"']+"
)


def has_secret_path(path: str) -> bool:
    """Whether `path` holds the secret segment of a token-bearing route, anywhere in it (a
    language prefix, a missing slash, a query string or a trailing typo still count)."""
    return _SECRET_PATH.search(path) is not None


def redact_secret_paths(text: str) -> str:
    """`text` with the secret segment of every token-bearing path replaced by `REDACTED`."""
    return _SECRET_PATH.sub(rf"\g<1>{REDACTED}", text)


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
