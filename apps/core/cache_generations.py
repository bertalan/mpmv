"""Cache generations shared by every process (ARC.40).

A cache that is dropped by starting a new generation (the footer, the help answers) keeps the
generation number in PostgreSQL, not in the cache. The default cache is LocMem, one per process
(each gunicorn worker and the task worker), so a number kept there moves only in the process that
made the change; the others serve the old payload until it expires. PostgreSQL is the only shared
store (spec 00 P3, ADR-0001: no Redis), like `sitemap_version`. The payloads stay in the local
cache, keyed by the number read here.

- `bump(name)` adds one to the row with `F() + 1` (creating it at 1) in the caller's transaction:
  a rolled-back change leaves the number alone, and no other process reads the new number before
  the change itself is committed.
- `generation(name)` reads the number, memoised per process for `MEMO_SECONDS`: another process
  sees a bump at most that late, and the process that bumps sees it at once. One indexed query per
  name every few seconds, never one per render.

Known limit: a payload built after a bump inside the same transaction, which then rolls back, is
kept under the number the next bump reuses, until its own expiry. Requests are not atomic
(`ATOMIC_REQUESTS` is off) and no code renders a cached fragment inside such a transaction.
"""

import time

from django.db import transaction
from django.db.models import F

from .models import CacheGeneration

MEMO_SECONDS = 5.0
_memo: dict[str, tuple[int, float]] = {}  # name -> (value, valid until on the monotonic clock)


def generation(name: str) -> int:
    now = time.monotonic()
    memo = _memo.get(name)
    if memo is not None and now < memo[1]:
        return memo[0]
    rows = CacheGeneration.objects.filter(name=name).values_list("value", flat=True)
    value = rows.first() or 0
    _memo[name] = (value, now + MEMO_SECONDS)
    return value


def bump(name: str) -> None:
    """Start a new generation of `name` in the current transaction."""
    rows = CacheGeneration.objects.filter(name=name)
    if not rows.update(value=F("value") + 1):
        _row, created = CacheGeneration.objects.get_or_create(name=name, defaults={"value": 1})
        if not created:  # another process created it in between
            rows.update(value=F("value") + 1)
    forget(name)
    transaction.on_commit(lambda: forget(name))  # a read in between memoised the old number


def forget(name: str | None = None) -> None:
    """Drop this process's memo of `name`, or of every name (tests)."""
    if name is None:
        _memo.clear()
    else:
        _memo.pop(name, None)
