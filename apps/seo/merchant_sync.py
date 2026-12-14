"""The first run of a pair's Merchant API feed (SEO.24 1/2, spec 10).

`sync_pair` inserts every `merchant_items(pair)` item under the pair's feed label and language.
An insert replaces the item with the same id, so a re-run changes nothing. Deltas, the weekly
full resend and scheduling are SEO.31.
"""

import logging
from dataclasses import dataclass

from apps.core.audit import AuditContext

from . import merchant_sources
from .feed_pairs import feed_pairs
from .merchant_client import MerchantClient, MerchantError, get_merchant_client
from .merchant_items import Pair, merchant_items

logger = logging.getLogger(__name__)


class PairNotEnabled(Exception):
    """The pair is not (or no longer) an enabled feed pair: nothing is sent for it."""


class SyncIncomplete(Exception):
    """Some items were not inserted; `result` says how many. The run is not silent."""

    def __init__(self, result: "SyncResult") -> None:
        self.result = result
        super().__init__(f"{result.failed} of {result.planned} items were not inserted")


@dataclass(frozen=True)
class SyncResult:
    inserted: int
    failed: int
    planned: int  # the items the pair has; a dry-run sends none


def sync_pair(
    pair: Pair,
    *,
    ctx: AuditContext,
    client: MerchantClient | None = None,
    dry_run: bool = False,
) -> SyncResult:
    """Send the items of `pair`. Raises `PairNotEnabled` for a pair that is not enabled now,
    `MerchantError` when the data source cannot be made, and `SyncIncomplete` (after trying every
    item) when some inserts failed; each failure is logged with the item id only. Items that left
    the feed are not removed here: that is the delta sync, SEO.31."""
    if not any((p.country, p.language) == (pair.country, pair.language) for p in feed_pairs()):
        raise PairNotEnabled(f"{pair.country}-{pair.language}")
    items = merchant_items(pair).items
    if dry_run:
        return SyncResult(0, 0, len(items))
    client = client or get_merchant_client()
    source = merchant_sources.ensure_data_source(pair.country, pair.language, client, ctx=ctx)
    inserted = failed = 0
    for item in items:
        try:
            client.insert_product(source.remote_id, item)
            inserted += 1
        except MerchantError:
            failed += 1
            logger.warning("Merchant insert failed for item %s", item.id)
    result = SyncResult(inserted, failed, len(items))
    if failed:
        raise SyncIncomplete(result)
    return result
