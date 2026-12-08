"""Merchant API data sources of the feed pairs (SEO.24, spec 10): one primary API data source per
enabled pair, created when the pair is enabled, its items and the data source deleted when it
is disabled. Talks to Google only through `MerchantClient`.

`feed_pairs.set_feed_pairs` calls these after (create) or before (delete) it writes the pair.
A failed creation leaves the pair enabled without a data source; `ensure_data_source` makes it
again, and the first run (`merchant_sync.sync_pair`) calls it.
"""

import logging

from django.db import DatabaseError, IntegrityError, transaction

from apps.core.audit import AuditContext, record

from .merchant_client import MerchantClient, MerchantError
from .models import FeedPair, MerchantDataSource

logger = logging.getLogger(__name__)

DATA_SOURCE_CREATED = "seo.merchant_data_source.created"
DATA_SOURCE_DELETED = "seo.merchant_data_source.deleted"
MODEL = "seo.merchantdatasource"


def data_source(country: str, language: str) -> MerchantDataSource | None:
    return MerchantDataSource.objects.filter(country=country, language=language).first()


def item_count(country: str, language: str, client: MerchantClient) -> int | None:
    """How many items the pair's data source holds: 0 with no data source, `None` when Google
    cannot be asked (the pairs page then says so instead of showing 0)."""
    source = data_source(country, language)
    if source is None:
        return 0
    try:
        return len(client.list_item_ids(source.remote_id))
    except MerchantError:
        logger.warning("Merchant item count failed for %s/%s", country, language)
        return None


def _drop_orphan(client: MerchantClient, remote_id: str) -> None:
    """Delete a data source created at Google that has no local row; if that fails too, the
    name (only) is logged so staff can remove it."""
    try:
        client.delete_data_source(remote_id)
    except MerchantError:
        logger.error("Orphan Merchant data source left at Google: %s", remote_id)


def ensure_data_source(
    country: str, language: str, client: MerchantClient, *, ctx: AuditContext
) -> MerchantDataSource:
    """The pair's data source, created at Google when there is none. Raises `MerchantError`."""
    source = data_source(country, language)
    if source is not None:
        return source
    remote_id = client.create_data_source(
        display_name=f"MPMV {country}/{language}", country=country, language=language
    )
    try:
        with transaction.atomic():
            source = MerchantDataSource.objects.create(
                country=country, language=language, remote_id=remote_id
            )
    except IntegrityError:
        # A concurrent call won (one data source per pair): keep its row, drop our orphan.
        _drop_orphan(client, remote_id)
        existing = data_source(country, language)
        if existing is None:
            raise
        return existing
    except DatabaseError:
        _drop_orphan(client, remote_id)
        raise
    record(
        ctx,
        DATA_SOURCE_CREATED,
        MODEL,
        f"{country}/{language}",
        None,
        {"country": country, "language": language},
    )
    return source


def delete_data_source(
    country: str, language: str, client: MerchantClient, *, ctx: AuditContext
) -> int:
    """Delete the pair's items, then its data source; returns the number of items deleted.
    Raises `MerchantError` before anything local changes, so a retry finishes the job."""
    source = data_source(country, language)
    if source is None:
        return 0
    item_ids = client.list_item_ids(source.remote_id)
    for item_id in item_ids:
        client.delete_product(source.remote_id, item_id, country=country, language=language)
    client.delete_data_source(source.remote_id)
    source.delete()
    record(
        ctx,
        DATA_SOURCE_DELETED,
        MODEL,
        f"{country}/{language}",
        {"country": country, "language": language, "items": len(item_ids)},
        None,
    )
    return len(item_ids)


def purge_disabled(client: MerchantClient, *, ctx: AuditContext) -> int:
    """Delete the data source of every pair that is no longer enabled; returns how many went.
    One pair's failure is logged (the pair name only) and does not stop the others; its row
    stays, so the next call retries it."""
    enabled = set(
        FeedPair.objects.filter(valid_to__isnull=True, enabled=True).values_list(
            "country", "language"
        )
    )
    purged = 0
    for source in MerchantDataSource.objects.order_by("country", "language"):
        if (source.country, source.language) in enabled:
            continue
        try:
            delete_data_source(source.country, source.language, client, ctx=ctx)
            purged += 1
        except MerchantError:
            logger.warning(
                "Merchant data source not deleted for %s-%s", source.country, source.language
            )
    return purged
