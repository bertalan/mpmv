"""The `ingest.images` job body (ING.6): fetch, import, count, retire.

The photo bytes come through an `ImageFetcher`. The production fetcher is a placeholder that
refuses until the SSRF-guarded client (#1145) exists; the job never opens a connection by itself.
Run counters reuse the run's columns: seen = photos offered, created = added,
updated = replaced, unchanged, skipped = duplicates, errors = rejected or not fetched. The
retired count and the rejection reasons go in the run's log (control characters escaped, long
text cut: the log is for people and never read back).

Identity: seen == created + updated + unchanged + skipped + errors, always (a photo of a product
that is not the vendor's counts as seen and as an error). Progress is saved after each product
in the run's structured `progress` field (`{"done": {"<product id>": retired}}`) with the run's
counters, so a retry after a failure skips the products already done and the final counters cover
the whole run. Nothing the vendor controls is ever parsed back.
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from django.db import transaction

from apps.catalog.models import Product
from apps.core.audit import AuditContext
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


class UnavailableFetcher:
    """The only fetcher until the SSRF-guarded outbound client lands (#1145): refuses."""

    def fetch(self, ref: str) -> bytes:
        raise FetcherUnavailable("no image fetcher yet: it needs the SSRF-guarded client")


def get_fetcher() -> ImageFetcher:
    """The fetcher of the job, chosen by server code only: a job argument never selects it.
    The one place to wire the SSRF-guarded client (#1145); tests patch this function."""
    return UnavailableFetcher()


_COUNTER_OF = {
    engine.ADD: "created",
    engine.REPLACE: "updated",
    engine.UNCHANGED: "unchanged",
    engine.DUPLICATE: "skipped",
    engine.REJECTED: "errors",
}


MAX_LOG_TEXT = 200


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
    done: dict[int, int] = field(default_factory=dict)  # product id -> photos it retired

    @classmethod
    def resume(cls, run: ImportRun) -> "BatchTotals":
        """The totals so far of a run that an earlier attempt left half done: the counters and the
        structured progress, never the log text."""
        totals = cls({name: getattr(run, name) for name in RUN_COUNTERS})
        stored = run.progress.get("done", {}) if isinstance(run.progress, dict) else {}
        totals.done = {int(pk): int(retired) for pk, retired in stored.items()}
        totals.retired = sum(totals.done.values())
        totals.lines = [
            line for line in run.log.splitlines() if not line.startswith(("retired: ", "dry run: "))
        ]
        return totals

    def add(self, name: str, amount: int = 1) -> None:
        self.counters[name] += amount

    def text(self) -> str:
        return "\n".join(self.lines)

    def log(self, dry_run: bool) -> str:
        return "\n".join([*self.lines, f"retired: {self.retired}", f"dry run: {dry_run}"])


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
    progress = {"done": {str(pk): retired for pk, retired in totals.done.items()}}
    ImportRun.objects.filter(pk=run.pk).update(
        **totals.counters, log=totals.text(), progress=progress
    )
    run.log = totals.text()
    run.progress = progress
    for name, value in totals.counters.items():
        setattr(run, name, value)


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
    for product_id, offered, full in entries:
        if product_id in totals.done:
            continue
        with transaction.atomic():
            retired = _import_product(
                run, totals, product_id, offered, full, fetcher, licence, ctx, vendor
            )
            totals.retired += retired
            totals.done[product_id] = retired
            _save_progress(run, totals)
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
) -> int:
    """One product of the batch; returns how many photos it retired."""
    product = Product.objects.filter(pk=product_id, vendor=vendor).first()
    totals.add("seen", len(offered))
    if product is None:
        totals.add("errors", len(offered))
        totals.lines.append(f"rejected product {product_id}: not a product of this vendor")
        return 0
    incoming = []
    for ref, title in offered:
        try:
            incoming.append(engine.IncomingImage(ref, fetcher.fetch(ref), title))
        except FetchError as error:
            totals.add("errors")
            totals.lines.append(f"rejected {clean(ref)}: not fetched ({clean(error)})")
    result = images.import_product_images(
        product,
        incoming,
        licence=licence,
        author=vendor.display_name,
        ctx=ctx,
        dry_run=run.dry_run,
    )
    for action, name in _COUNTER_OF.items():
        totals.add(name, result.counts[action])
    for ref, reason in result.reasons.items():
        totals.lines.append(f"rejected {clean(ref)}: {clean(reason)}")
    if not full:
        return 0
    if not offered:
        totals.lines.append(f"product {product_id}: full import with no photos offered, kept all")
        return 0
    return images.retire_missing(
        product,
        {ref for ref, _ in offered},
        offered_hashes={engine.sha256_hex(photo.data) for photo in incoming},
        ctx=ctx,
        dry_run=run.dry_run,
    )
