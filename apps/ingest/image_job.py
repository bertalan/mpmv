"""The `ingest.images` job body (ING.6): fetch, import, count, retire.

The photo bytes come through an `ImageFetcher`. The production fetcher is `image_fetch`'s, which
goes through the SSRF-guarded client (MIG.12); the job never opens a connection by itself.
Run counters reuse the run's columns: seen = photos offered, created = added,
updated = replaced, unchanged, skipped = duplicates, errors = rejected or not fetched. The
retired count and the rejection reasons go in the run's log (control characters escaped, long
text cut: the log is for people and never read back).

The rejection lines are kept in the run's structured `progress` (at most MAX_LOG_LINES, then a
"... N more" count) and written to the log once, when the run ends; the log column is not
rewritten per product.

Identity: seen == created + updated + unchanged + skipped + errors, always (a photo of a product
that is not the vendor's counts as seen and as an error). Progress is saved after each product
in the run's structured `progress` field (`{"done": {"<product id>": retired}, "lines": [...],
"more": N}`) with the run's counters, under a row lock on the run, so a duplicate delivery running
at the same time skips what the other one finished. A retry after a failure skips the products
already done and the final counters cover the whole run. Nothing the vendor controls is parsed
back.
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from django.db import transaction

from apps.catalog.models import Product
from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.models import ImageLicence

from . import image_engine as engine
from . import images
from .engine import RUN_COUNTERS
from .models import ImportRun

logger = logging.getLogger(__name__)


class FetchError(Exception):
    """One photo could not be fetched (counted, never fatal for the batch)."""


class UndecodableBatch(Exception):
    """The job's `batch` argument is malformed: retrying will not help."""


class FetcherUnavailable(Exception):
    """No fetcher is configured: the job cannot do anything useful, retrying will not help."""


class ImageFetcher(Protocol):
    def fetch(self, ref: str) -> bytes: ...


def get_fetcher() -> ImageFetcher:
    """The fetcher of the job, chosen by server code only: a job argument never selects it.
    Tests patch this function."""
    from .image_fetch import GuardedImageFetcher  # image_fetch imports FetchError from here

    return GuardedImageFetcher()


_COUNTER_OF = {
    engine.ADD: "created",
    engine.REPLACE: "updated",
    engine.UNCHANGED: "unchanged",
    engine.DUPLICATE: "skipped",
    engine.REJECTED: "errors",
}


MAX_LOG_TEXT = 200
MAX_LOG_LINES = 200


def clean(text: object, limit: int = MAX_LOG_TEXT) -> str:
    """Vendor text made safe for one log line: control characters escaped, length capped."""
    raw = str(text)
    safe = "".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in raw)
    return safe if len(safe) <= limit else safe[: limit - 3] + "..."


@dataclass
class BatchTotals:
    counters: dict[str, int]
    retired: int = 0
    lines: list[str] = field(default_factory=list)
    more: int = 0  # lines dropped after MAX_LOG_LINES
    done: dict[int, int] = field(default_factory=dict)  # product id -> photos it retired
    # What this attempt changed (or, in a dry run, would change); not saved with the run, so a
    # resumed attempt reports only its own products.
    changes: ChangeSet = field(default_factory=ChangeSet)

    @classmethod
    def resume(cls, run: ImportRun) -> "BatchTotals":
        """The totals so far of a run that an earlier attempt left half done: the counters and the
        structured progress (including its capped lines), never the log text."""
        totals = cls({name: getattr(run, name) for name in RUN_COUNTERS})
        stored = run.progress.get("done", {}) if isinstance(run.progress, dict) else {}
        totals.done = {int(pk): int(retired) for pk, retired in stored.items()}
        totals.retired = sum(totals.done.values())
        if isinstance(run.progress, dict):
            lines = run.progress.get("lines", [])
            totals.lines = [str(line) for line in lines] if isinstance(lines, list) else []
            more = run.progress.get("more", 0)
            totals.more = more if isinstance(more, int) else 0
        return totals

    def note(self, line: str) -> None:
        """Keep one log line, or only count it once MAX_LOG_LINES are kept."""
        if len(self.lines) < MAX_LOG_LINES:
            self.lines.append(line)
        else:
            self.more += 1

    def add(self, name: str, amount: int = 1) -> None:
        self.counters[name] += amount

    def text(self) -> str:
        extra = [f"... {self.more} more"] if self.more else []
        return "\n".join([*self.lines, *extra])

    def log(self, dry_run: bool) -> str:
        return "\n".join(
            [
                *([self.text()] if self.lines or self.more else []),
                f"retired: {self.retired}",
                f"dry run: {dry_run}",
            ]
        )


def decode_batch(
    batch: Sequence[Mapping[str, Any]],
) -> list[tuple[int, list[tuple[str, str]], bool]]:
    """(product id, [(ref, title)], full) per entry; UndecodableBatch on a malformed batch."""
    try:
        return [
            (
                int(entry["product_id"]),
                [(str(i["ref"]), str(i.get("title", ""))) for i in entry["images"]],
                bool(entry.get("full", False)),
            )
            for entry in batch
        ]
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise UndecodableBatch(f"undecodable image batch: {type(error).__name__}") from error


def _save_progress(run: ImportRun, totals: BatchTotals) -> None:
    progress = {
        "done": {str(pk): retired for pk, retired in totals.done.items()},
        "lines": totals.lines,
        "more": totals.more,
    }
    ImportRun.objects.filter(pk=run.pk).update(**totals.counters, progress=progress)
    run.progress = progress
    for name, value in totals.counters.items():
        setattr(run, name, value)


def progress_log(run: ImportRun) -> str:
    """The log text so far of a run that stopped part way (from its progress, not its log)."""
    return BatchTotals.resume(run).text()


def import_batch(
    run: ImportRun,
    entries: Sequence[tuple[int, list[tuple[str, str]], bool]],
    *,
    fetcher: ImageFetcher,
    licence: ImageLicence | None,
    ctx: AuditContext,
) -> BatchTotals:
    totals = BatchTotals.resume(run)
    vendor = run.source.vendor
    changes = ChangeSet()
    for product_id, offered, full in entries:
        with transaction.atomic():
            # Lock the run and re-read its progress: a duplicate delivery that works at the same
            # time waits here and then sees this product as done.
            locked = ImportRun.objects.select_for_update().get(pk=run.pk)
            totals = BatchTotals.resume(locked)
            if product_id in totals.done:
                continue
            retired = _import_product(
                run, totals, product_id, offered, full, fetcher, licence, ctx, vendor, changes
            )
            totals.retired += retired
            totals.done[product_id] = retired
            _save_progress(run, totals)
    totals.changes = changes
    return totals


def _import_product(
    run: ImportRun,
    totals: BatchTotals,
    product_id: int,
    offered: list[tuple[str, str]],
    full: bool,
    fetcher: ImageFetcher,
    licence: ImageLicence | None,
    ctx: AuditContext,
    vendor: Any,
    changes: ChangeSet,
) -> int:
    """One product of the batch; returns how many photos it retired."""
    product = Product.objects.filter(pk=product_id, vendor=vendor).first()
    totals.add("seen", len(offered))
    if product is None:
        totals.add("errors", len(offered))
        totals.note(f"rejected product {product_id}: not a product of this vendor")
        return 0
    incoming = []
    for ref, title in offered:
        try:
            incoming.append(engine.IncomingImage(ref, fetcher.fetch(ref), title))
        except FetchError as error:
            totals.add("errors")
            totals.note(f"rejected {clean(ref)}: not fetched ({clean(error)})")
    result = images.import_product_images(
        product,
        incoming,
        licence=licence,
        author=vendor.display_name,
        ctx=ctx,
        dry_run=run.dry_run,
    )
    changes.changes.extend(result.changes.changes)
    for action, name in _COUNTER_OF.items():
        totals.add(name, result.counts[action])
    for ref, reason in result.reasons.items():
        totals.note(f"rejected {clean(ref)}: {clean(reason)}")
    if not full:
        return 0
    if not offered:
        totals.note(f"product {product_id}: full import with no photos offered, kept all")
        return 0
    return images.retire_missing(
        product,
        {ref for ref, _ in offered},
        offered_hashes={engine.sha256_hex(photo.data) for photo in incoming},
        ctx=ctx,
        dry_run=run.dry_run,
    )
