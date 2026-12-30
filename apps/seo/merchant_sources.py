"""Merchant API data sources of the feed pairs (SEO.24, spec 10): one primary API data source per
enabled pair, created when the pair is enabled, its items and the data source deleted when it
is disabled. Talks to Google only through `MerchantClient`.

`feed_pairs.set_feed_pairs` calls these after it has committed the pair: `purge_disabled`
deletes the data sources of the pairs now disabled, `ensure_data_source` creates those of the
enabled ones. A failed deletion keeps its row and is retried by the next call; a failed creation
leaves the pair enabled without a data source, and the first run (`merchant_sync.sync_pair`)
makes it. Each takes `dry_run=True`: it then returns a `ChangeSet` of what it would do, makes no
call to Google and writes nothing.
"""

import logging
from typing import Literal, overload

from django.db import DatabaseError, IntegrityError, transaction

from apps.core.audit import AuditContext, record
from apps.core.changeset import ChangeSet

from .merchant_client import DATA_SOURCE_NAME, MerchantClient, MerchantError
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


@overload
def ensure_data_source(
    country: str,
    language: str,
    client: MerchantClient,
    *,
    ctx: AuditContext,
    dry_run: Literal[True],
) -> ChangeSet: ...


@overload
def ensure_data_source(
    country: str,
    language: str,
    client: MerchantClient,
    *,
    ctx: AuditContext,
    dry_run: Literal[False] = False,
) -> MerchantDataSource: ...


def ensure_data_source(
    country: str,
    language: str,
    client: MerchantClient,
    *,
    ctx: AuditContext,
    dry_run: bool = False,
) -> MerchantDataSource | ChangeSet:
    """The pair's data source, created at Google when there is none. Raises `MerchantError`,
    also for a name Google answers that is not a data source name. A dry run returns the
    `ChangeSet` (empty when the data source exists) and calls nothing."""
    source = data_source(country, language)
    if dry_run:
        changes = ChangeSet()
        if source is None:
            changes.create(MODEL, f"{country}/{language}", {"data_source": "to be created"})
        return changes
    if source is not None:
        return source
    remote_id = client.create_data_source(
        display_name=f"MPMV {country}/{language}", country=country, language=language
    )
    if not DATA_SOURCE_NAME.fullmatch(remote_id):
        raise MerchantError("Merchant API answered with a malformed data source name")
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


@overload
def delete_data_source(
    country: str,
    language: str,
    client: MerchantClient,
    *,
    ctx: AuditContext,
    dry_run: Literal[True],
) -> ChangeSet: ...


@overload
def delete_data_source(
    country: str,
    language: str,
    client: MerchantClient,
    *,
    ctx: AuditContext,
    dry_run: Literal[False] = False,
) -> int: ...


def delete_data_source(
    country: str,
    language: str,
    client: MerchantClient,
    *,
    ctx: AuditContext,
    dry_run: bool = False,
) -> int | ChangeSet:
    """Delete the pair's items, then its data source; returns the number of items deleted.
    Raises `MerchantError` before anything local changes, so a retry finishes the job. A dry run
    returns the `ChangeSet` and calls nothing, so it cannot count the items."""
    source = data_source(country, language)
    if dry_run:
        changes = ChangeSet()
        if source is not None:
            changes.delete(
                MODEL, f"{country}/{language}", {"country": country, "language": language}
            )
        return changes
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


@overload
def purge_disabled(
    client: MerchantClient, *, ctx: AuditContext, dry_run: Literal[True]
) -> ChangeSet: ...


@overload
def purge_disabled(
    client: MerchantClient, *, ctx: AuditContext, dry_run: Literal[False] = False
) -> int: ...


def purge_disabled(
    client: MerchantClient, *, ctx: AuditContext, dry_run: bool = False
) -> int | ChangeSet:
    """Delete the data source of every pair that is no longer enabled; returns how many went.
    One pair's failure is logged (the pair name only) and does not stop the others; its row
    stays, so the next call retries it. A dry run returns the `ChangeSet` and calls nothing."""
    enabled = set(
        FeedPair.objects.filter(valid_to__isnull=True, enabled=True).values_list(
            "country", "language"
        )
    )
    purged = 0
    changes = ChangeSet()
    for source in MerchantDataSource.objects.order_by("country", "language"):
        if (source.country, source.language) in enabled:
            continue
        if dry_run:
            changes.delete(
                MODEL,
                f"{source.country}/{source.language}",
                {"country": source.country, "language": source.language},
            )
            continue
        try:
            delete_data_source(source.country, source.language, client, ctx=ctx)
            purged += 1
        except MerchantError:
            logger.warning(
                "Merchant data source not deleted for %s-%s", source.country, source.language
            )
    return changes if dry_run else purged
