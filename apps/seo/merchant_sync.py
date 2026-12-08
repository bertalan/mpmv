"""The first run of a pair's Merchant API feed (SEO.24 1/2, spec 10).

`sync_pair` inserts every `merchant_items(pair)` item under the pair's feed label and language.
An insert replaces the item with the same id, so a re-run changes nothing. Deltas, the weekly
full resend and scheduling are SEO.31.
"""

from dataclasses import dataclass

from apps.core.audit import AuditContext

from . import merchant_sources
from .merchant_client import MerchantClient, MerchantError, get_merchant_client
from .merchant_items import Pair, merchant_items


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
    """Send the items of `pair` (an enabled one). A failed item is counted, not fatal; a
    failed data source creation raises `MerchantError`."""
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
    return SyncResult(inserted, failed, len(items))
