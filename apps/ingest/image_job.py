"""The `ingest.images` job body (ING.6): fetch, import, count, retire.

The photo bytes come through an `ImageFetcher`. The production fetcher is a placeholder that
refuses until the SSRF-guarded client (#1145) exists; the job never opens a connection by itself.
Run counters reuse the run's columns (no migration): seen = photos offered, created = added,
updated = replaced, unchanged, skipped = duplicates, errors = rejected or not fetched. The
retired count and the rejection reasons go in the run's log.
"""

import logging
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from apps.catalog.models import Product
from apps.core.audit import AuditContext
from apps.core.models import ImageLicence

from . import image_engine as engine
from . import images
from .models import ImportRun

logger = logging.getLogger(__name__)


class FetchError(Exception):
    """One photo could not be fetched (counted, never fatal for the batch)."""


class FetcherUnavailable(Exception):
    """No fetcher is configured: the job cannot do anything useful, retrying will not help."""


class ImageFetcher(Protocol):
    def fetch(self, ref: str) -> bytes: ...


class UnavailableFetcher:
    """The default until the SSRF-guarded outbound client lands (#1145): refuses, never fetches."""

    def fetch(self, ref: str) -> bytes:
        raise FetcherUnavailable("no image fetcher yet: it needs the SSRF-guarded client")


@dataclass
class BatchTotals:
    counts: Counter[str]
    retired: int
    seen: int
    lines: list[str]

    @property
    def counters(self) -> dict[str, int]:
        return {
            "seen": self.seen,
            "created": self.counts[engine.ADD],
            "updated": self.counts[engine.REPLACE],
            "unchanged": self.counts[engine.UNCHANGED],
            "skipped": self.counts[engine.DUPLICATE],
            "errors": self.counts[engine.REJECTED],
        }

    def log(self, dry_run: bool) -> str:
        tail = [f"retired: {self.retired}", f"dry run: {dry_run}"]
        return "\n".join([*self.lines, *tail])


def decode_batch(
    batch: Sequence[Mapping[str, Any]],
) -> list[tuple[int, list[tuple[str, str]], bool]]:
    """(product id, [(ref, title)], full) per entry; ValueError on a malformed batch."""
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
        raise ValueError(f"undecodable image batch: {type(error).__name__}") from error


def import_batch(
    run: ImportRun,
    entries: Sequence[tuple[int, list[tuple[str, str]], bool]],
    *,
    fetcher: ImageFetcher,
    licence: ImageLicence | None,
    ctx: AuditContext,
) -> BatchTotals:
    totals = BatchTotals(Counter(), 0, 0, [])
    vendor = run.source.vendor
    for product_id, offered, full in entries:
        product = Product.objects.filter(pk=product_id, vendor=vendor).first()
        totals.seen += len(offered)
        if product is None:
            totals.counts[engine.REJECTED] += len(offered) or 1
            totals.lines.append(f"rejected product {product_id}: not a product of this vendor")
            continue
        incoming = []
        for ref, title in offered:
            try:
                incoming.append(engine.IncomingImage(ref, fetcher.fetch(ref), title))
            except FetchError as error:
                totals.counts[engine.REJECTED] += 1
                totals.lines.append(f"rejected {ref}: not fetched ({error})")
        result = images.import_product_images(
            product,
            incoming,
            licence=licence,
            author=vendor.display_name,
            ctx=ctx,
            dry_run=run.dry_run,
        )
        totals.counts.update(result.counts)
        for ref, reason in result.reasons.items():
            totals.lines.append(f"rejected {ref}: {reason}")
        if full:
            totals.retired += images.retire_missing(
                product, {ref for ref, _ in offered}, ctx=ctx, dry_run=run.dry_run
            )
    return totals
