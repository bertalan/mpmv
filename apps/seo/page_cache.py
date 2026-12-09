"""Store of the anonymous page cache (SEO.6): I/O around `page_cache_engine`.

One cache alias (`pagecache`, a file cache per host, shared by that host's gunicorn workers and
task worker) holds one entry per page variant. A *generation* number is part of every key and
lives in PostgreSQL (ARC.40), so `invalidate()` drops the pages of every host with one write: new
requests build new keys, the old entries expire on their own. A cache that is down or unwritable
is a miss, never an error for the visitor.
"""

import logging
import os
import stat
from dataclasses import dataclass
from typing import Any

from django.core.cache import caches
from django.core.cache.backends.base import DEFAULT_TIMEOUT, BaseCache
from django.core.cache.backends.filebased import FileBasedCache
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.http.response import HttpResponseBase

from apps.core import cache_generations
from apps.core.alerts import raise_alert
from apps.core.indexing import is_noindex_forced
from apps.core.opschecks import Alert

from .page_cache_engine import KeyParts, cache_key

logger = logging.getLogger(__name__)

PURGE_FAILED_ALERT = "page_cache:purge_failed"


class LazyFileBasedCache(FileBasedCache):
    """A `FileBasedCache` that never creates its directory when it is built.

    Django's own `check_file_based_cache_is_absolute` builds every cache, and the stock backend
    runs `mkdir` in `__init__`, so `check` and `migrate` crashed on a read-only root. The
    directory is now created on the first write (`set` already calls `_createdir`)."""

    _building = False
    _dir: str

    def __init__(self, dir: str, params: dict[str, Any]) -> None:
        self._building = True
        try:
            super().__init__(dir, params)
        finally:
            self._building = False

    def _createdir(self) -> None:
        if not self._building:
            os.makedirs(self._dir, 0o700, exist_ok=True)  # private, unlike Django's 0o777 & umask

    def _directory_is_ours(self) -> bool:
        """FileBasedCache unpickles its files, so a directory another user can write to is code
        execution. Checked on every call (one `os.stat`, cheaper than the `open` after it): a
        directory that exists, owned by this user and closed to group and others. A missing
        directory is not ours: reads miss, and only `set`/`add` create it (0o700)."""
        try:
            info = os.stat(self._dir)
        except OSError:
            return False
        return (
            stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and info.st_mode & 0o077 == 0
        )

    def _writable_directory(self) -> bool:
        """Create the directory if missing, then verify it before anything is written."""
        try:
            self._createdir()
        except OSError:
            return False
        return self._directory_is_ours()

    def get(self, key: Any, default: Any = None, version: Any = None) -> Any:
        return super().get(key, default, version) if self._directory_is_ours() else default

    def has_key(self, key: Any, version: Any = None) -> bool:
        return super().has_key(key, version) if self._directory_is_ours() else False

    def touch(self, key: Any, timeout: Any = DEFAULT_TIMEOUT, version: Any = None) -> bool:
        return super().touch(key, timeout, version) if self._directory_is_ours() else False

    def add(
        self, key: Any, value: Any, timeout: Any = DEFAULT_TIMEOUT, version: Any = None
    ) -> bool:
        if not self._writable_directory():
            return False
        return super().add(key, value, timeout, version)

    def set(
        self, key: Any, value: Any, timeout: Any = DEFAULT_TIMEOUT, version: Any = None
    ) -> None:
        if self._writable_directory():
            super().set(key, value, timeout, version)


CACHE_ALIAS = "pagecache"
GENERATION = "page_cache"

# Headers kept with a stored page. Everything else is rebuilt for each request by the middleware
# stack (CSP with its nonce, HSTS, Permissions-Policy, X-Robots-Tag when forced, Content-Language,
# Vary), so a hit never replays a per-request value.
STORED_HEADERS = ("Content-Type", "X-Robots-Tag", "Link")


@dataclass(frozen=True)
class StoredPage:
    status: int
    content: bytes
    headers: tuple[tuple[str, str], ...]

    def to_response(self) -> HttpResponse:
        response = HttpResponse(self.content, status=self.status)
        for name, value in self.headers:
            response[name] = value
        return response


def _cache() -> BaseCache:
    return caches[CACHE_ALIAS]


def _generation() -> str:
    return str(cache_generations.generation(GENERATION))


def invalidate() -> None:
    """Drop every cached page, on every host (publish, unpublish, move, settings changes).

    The generation number lives in PostgreSQL (ARC.40), so every host builds new keys once its
    memo expires (`cache_generations.MEMO_SECONDS`); this host at once. It is bumped in the
    caller's transaction: a rolled-back change leaves the pages alone. The old entries expire on
    their own.

    Two paths. Called inside the caller's transaction, a database error propagates (the change
    rolls back with it): a purge that did not happen must not look done. Called from an
    `on_commit` callback, use `invalidate_on_commit()` instead: Django only logs a failed
    `robust=True` callback, and the pages would stay stale until the next purge or expiry.

    Accepted by the owner: another host can serve a page for up to `MEMO_SECONDS` (5 s) after a
    purge, the same window as the ARC.40 footer and help; cart and checkout always use live
    prices.
    """
    cache_generations.bump(GENERATION)


def invalidate_on_commit() -> None:
    """Purge every cached page once the current transaction commits (outside one: at once).

    The response is already committed when the callback runs, so a failed purge cannot be
    raised to anyone. It never re-raises: it logs, tracks and raises the OPS alert
    `page_cache:purge_failed` (e-mail once per repeat window), so staff purge by hand.
    """
    transaction.on_commit(_purge_or_alert)


def _purge_or_alert() -> None:
    try:
        invalidate()
    except Exception as exc:  # an on_commit callback must never raise: any failure alerts
        logger.exception("page cache purge failed after commit")
        try:
            raise_alert(
                Alert(
                    PURGE_FAILED_ALERT,
                    "The page cache was not purged after a commit: pages may be stale",
                    {"area": "seo", "exception": type(exc).__name__},
                ),
                exc=exc,
            )
        except Exception:  # the database is likely down: the log line above still stands
            logger.exception("the page cache purge alert could not be raised")


def key_for(request: HttpRequest) -> str:
    return cache_key(
        KeyParts(
            scheme="https" if request.is_secure() else "http",
            host=request.get_host(),
            path=request.path,
            language=str(getattr(request, "LANGUAGE_CODE", "")),
            noindex=is_noindex_forced(),
            generation=_generation(),
        )
    )


def try_key(request: HttpRequest) -> str | None:
    """The key of this request, taken *before* the page is rendered (a publish that commits
    during the render then leaves the stale page under the old generation), or None when the
    cache cannot be reached."""
    try:
        return key_for(request)
    except Exception:
        logger.warning("page cache: could not build the key", exc_info=True)
        return None


def lookup(request: HttpRequest, *, key: str | None = None) -> StoredPage | None:
    try:
        found = _cache().get(key or key_for(request))
    except Exception:
        logger.warning("page cache: lookup failed", exc_info=True)
        return None
    return found if isinstance(found, StoredPage) else None


def store(
    request: HttpRequest, response: HttpResponseBase, *, timeout: int, key: str | None = None
) -> None:
    content = getattr(response, "content", b"")
    headers = tuple((name, response[name]) for name in STORED_HEADERS if response.has_header(name))
    page = StoredPage(status=response.status_code, content=bytes(content), headers=headers)
    try:
        _cache().set(key or key_for(request), page, timeout)
    except Exception:
        logger.warning("page cache: store failed", exc_info=True)
