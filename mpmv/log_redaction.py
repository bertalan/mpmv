"""Keep secrets that travel in URL paths out of the logs (CORE.15).

A secure action link carries its token in the path (`/account/link/<token>/`), and request logs
write paths: Django's `django.request` warnings (a 404 or 405 on the link) and gunicorn's access
log (`mpmv.gunicorn_logging`). Both pass their text through `redact_secret_paths`.

The same patterns keep such a path out of the HTML of a page that runs no view, such as the
generic 404 of a mistyped link (`has_secret_path`, CORE.34). A new token-bearing route outside a
view marked `language_switch_home` belongs in `_SECRET_PATH`: the logs and the pages follow.
"""

import logging
import re
from typing import Final

REDACTED: Final = "[redacted]"
# The segment after /account/link/ (CORE.15) or /account/cart-draft/ (ORD.32), except the fixed
# Continue route, which holds no secret.
_SECRET_PATH: Final = re.compile(
    r"(/account/(?:link|cart-draft)/)(?!continue(?:[/?#\s\"']|$))[^/?#\s\"']+"
)


def has_secret_path(path: str) -> bool:
    """Whether `path` holds the secret segment of an action link, anywhere in it (a language
    prefix or a trailing typo still counts)."""
    return _SECRET_PATH.search(path) is not None


def redact_secret_paths(text: str) -> str:
    """`text` with the secret segment of every action link path replaced by `REDACTED`."""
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
