"""Apply the stock and price plans of a supplier source (ING.8).

The pure rules live in `engine.plan_stock_actions` / `plan_price_actions`; this module loads the
rows, calls them, writes through the audited `catalog.services` and opens a `ReviewItem` for what a
person must decide (stale data, a price jump, a sale). Nothing is written on a dry run or when the
run itself is a dry run (the per-source write flag, spec 08). Ingest never imports `apps.tax`
(spec 01 graph): the VAT rate of a supplier gross price comes from a resolver named by the
`INGEST_VAT_RATE_RESOLVER` setting.
"""

import datetime as dt
import logging
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils.module_loading import import_string

from apps.catalog import services as catalog_services
from apps.catalog.models import Product, StockStatus
from apps.core.audit import AuditContext, record
from apps.core.changeset import ChangeSet
from apps.core.services import run_mutation
from apps.core.validity import VatRateUnavailable

from . import engine, fetch, identity_engine
from .models import (
    ImportRun,
    ReviewItem,
    SourceItem,
    SourceStateVersion,
    SupplierSource,
)
from .services import REVIEW_OPENED, queue_run, review_snapshot, transition_run

logger = logging.getLogger(__name__)

SYNC_RUN = "ingest.sync.run"
REVIEW_REFRESHED = "ingest.review.refreshed"

type VatRateFor = Callable[[Product, dt.datetime], Decimal]
"""The VAT rate (a fraction, 0.22 for 22 percent) of a product's supplier gross price at a time.
Raises `apps.core.validity.VatRateUnavailable` when it cannot be decided."""


@dataclass
class SyncResult:
    """What a sync decided and did. On a dry run `applied` is 0 and `reviews` counts the review
    items a real run would open (nothing is stored); `changes` is the ChangeSet of a real run."""

    actions: list[engine.StockAction | engine.PriceAction]
    changes: ChangeSet
    applied: int = 0
    reviews: int = 0
    errors: list[str] = field(default_factory=list)


def stale_max_age() -> dt.timedelta:
    """How old an observation may be before it is stale: the `INGEST_STALE_MAX_AGE_HOURS` setting
    (48 hours by default). The services take the age as a required argument."""
    return dt.timedelta(hours=settings.INGEST_STALE_MAX_AGE_HOURS)


def vat_rate_resolver() -> VatRateFor:
    resolver: VatRateFor = import_string(settings.INGEST_VAT_RATE_RESOLVER)
    return resolver


def _items(run: ImportRun) -> list[SourceItem]:
    """The source's matched items with their products locked: the plan is made from the rows that
    are then written (call inside a transaction)."""
    return list(
        SourceItem.objects.filter(source=run.source, product__isnull=False)
        .select_related("product", "state", "missing")
        .select_for_update(of=("product",))
        .order_by("pk")
    )


def _product(item: SourceItem) -> Product:
    if item.product is None:  # _items only loads linked items
        raise ValueError("source item without a product")
    return item.product


def _decimal(value: object) -> Decimal | None:
    try:
        return Decimal(str(value)) if value is not None else None
    except InvalidOperation:
        return None


def _open_review(
    run: ImportRun,
    item: SourceItem,
    kind: str,
    payload: dict[str, Any],
    *,
    fingerprint: str,
    ctx: AuditContext,
    changes: ChangeSet,
    dry_run: bool,
) -> bool:
    """Ask a person about this observation; return whether a new review item was opened.

    - Already asked about the same observation (`fingerprint`, any decision): nothing, so a
      rejection is not asked again until the supplier says something new.
    - A review of this kind is still open for the product: it is refreshed with the new values
      (audited) and `False` is returned.
    - Otherwise a new item is created. The database allows one open item per product and kind; a
      concurrent run that got there first is read as "already open" (`IntegrityError`).
    """
    if ReviewItem.objects.filter(item=item, kind=kind, payload__fingerprint=fingerprint).exists():
        return False
    new_payload = {**payload, "fingerprint": fingerprint}
    open_item = ReviewItem.objects.filter(
        product=item.product, kind=kind, decision__in=engine.OPEN_DECISIONS
    ).first()
    if open_item is not None:
        part = ChangeSet()
        part.update(
            "ingest.reviewitem",
            str(open_item.public_id),
            {"payload": open_item.payload},
            {"payload": new_payload},
        )

        def refresh() -> None:
            open_item.payload = new_payload
            open_item.save(update_fields=["payload", "updated_at"])

        run_mutation(part, refresh, ctx=ctx, action=REVIEW_REFRESHED, dry_run=dry_run)
        changes.changes.extend(part.changes)
        return False
    review = ReviewItem(
        run=run,
        item=item,
        product=item.product,
        kind=kind,
        blocking=engine.is_blocking(kind),
        payload=new_payload,
    )
    review.full_clean(validate_constraints=False)
    part = ChangeSet()
    part.create("ingest.reviewitem", str(review.public_id), review_snapshot(review))
    try:
        with transaction.atomic():
            run_mutation(part, review.save, ctx=ctx, action=REVIEW_OPENED, dry_run=dry_run)
    except IntegrityError:
        return False
    changes.changes.extend(part.changes)
    return True


def product_lines() -> tuple[str, ...]:
    """The product-line words of the identity check: the `INGEST_PRODUCT_LINES` setting. The spec
    leaves the vocabulary open, so it is empty by default and the title check finds nothing."""
    return tuple(str(word) for word in getattr(settings, "INGEST_PRODUCT_LINES", ()))


def sync_identity(
    run: ImportRun,
    *,
    ctx: AuditContext,
    lines: Collection[str] | None = None,
    dry_run: bool = False,
) -> SyncResult:
    """Open one blocking `identity_change` review item per identity finding (ING.17): a product
    line word that changed in the title since the previous state version, and a page address
    shared by items of two products. Only the source's matched items are looked at.

    Idempotent: the fingerprint of a finding is its observation (the two titles, the page and
    its products), so a later run opens nothing for the same observation, whatever the decision.
    Nothing is written on a dry run (the argument or the run's own flag); `reviews` then counts
    what a real run would open.
    """
    dry = dry_run or run.dry_run
    vocabulary = product_lines() if lines is None else tuple(lines)
    result = SyncResult([], ChangeSet())
    with transaction.atomic():
        items = {
            item.pk: item
            for item in SourceItem.objects.filter(source=run.source, product__isnull=False)
            .select_related("product", "state")
            .order_by("pk")
        }
        findings: list[tuple[identity_engine.IdentityFinding, str]] = []
        if vocabulary:
            for item in items.values():
                state = getattr(item, "state", None)
                if state is None or state.version < 2:
                    continue
                versions = {
                    v.version: str(v.state.get("title", ""))
                    for v in SourceStateVersion.objects.filter(
                        item=item, version__in=[state.version - 1, state.version]
                    )
                }
                old, new = versions.get(state.version - 1), versions.get(state.version)
                if old is None or new is None:
                    continue
                finding = identity_engine.product_line_change(item.pk, old, new, vocabulary)
                if finding is not None:
                    findings.append((finding, f"line|{old}|{new}"))
        pages = [
            identity_engine.PageRef(item.pk, item.product_id, item.source_url)
            for item in items.values()
        ]
        for finding in identity_engine.shared_pages(pages):
            key = f"page|{finding.payload['page']}|{finding.payload['product_ids']}"
            findings.append((finding, key))
        for finding, fingerprint in findings:
            if _open_review(
                run,
                items[finding.ref],
                finding.kind,
                {"sync": "identity", "reason": finding.reason, **finding.payload},
                fingerprint=fingerprint,
                ctx=ctx,
                changes=result.changes,
                dry_run=dry,
            ):
                result.reviews += 1
    return result


def _summary(
    run: ImportRun, result: SyncResult, kind: str, dry_run: bool, ctx: AuditContext
) -> None:
    record(
        ctx,
        SYNC_RUN,
        "ingest.importrun",
        str(run.public_id),
        None,
        {
            "kind": kind,
            "dry_run": dry_run,
            "actions": len(result.actions),
            "applied": result.applied,
            "reviews": result.reviews,
            "errors": len(result.errors),
        },
    )


def sync_stock(
    run: ImportRun,
    *,
    ctx: AuditContext,
    now: dt.datetime,
    max_age: dt.timedelta,
    dry_run: bool = False,
) -> SyncResult:
    """Plan and apply the stock of the source's matched items.

    The supplier is authoritative: exact quantity, a 404 sets 0 (the page stays published), stale
    data is flagged and never applied. The products are locked (`select_for_update`) before the plan
    is made, so it is made from the rows that are then written; the supplier's value is applied as
    observed, even if it is older than a later edit of the same field by a person. Stock is
    written all at once through `catalog.services.update_by_sku`.
    """
    dry = dry_run or run.dry_run
    with transaction.atomic():
        items = {item.pk: item for item in _items(run)}
        observations: list[engine.StockObservation] = []
        for item in items.values():
            missing = getattr(item, "missing", None)
            state = getattr(item, "state", None)
            if missing is not None:
                observations.append(
                    engine.StockObservation(
                        item.pk,
                        item.product_id,
                        missing.last_seen_at,
                        missing_status=missing.http_status,
                    )
                )
            elif state is not None:
                observations.append(
                    engine.StockObservation(
                        item.pk,
                        item.product_id,
                        state.observed_at,
                        state.stock_status,
                        state.stock_quantity,
                    )
                )
        observed = {o.ref: o.observed_at.isoformat() for o in observations}
        products = {
            _product(item).pk: engine.StockProduct(_product(item).pk, _product(item).stock_qty)
            for item in items.values()
        }
        plan = engine.plan_stock_actions(observations, products, now=now, max_age=max_age)
        result = SyncResult(list(plan), ChangeSet())
        rows = []
        for action in plan:
            item = items[action.ref]
            if action.kind == engine.SET_STOCK and action.quantity is not None:
                status = StockStatus.IN_STOCK if action.quantity > 0 else StockStatus.OUT_OF_STOCK
                rows.append(
                    catalog_services.SkuRow(
                        _product(item).sku,
                        {"stock_qty": action.quantity, "stock_status": status},
                    )
                )
            elif action.kind == engine.REVIEW and action.review_kind:
                payload = {
                    "sync": "stock",
                    "reason": action.reason,
                    "observed_at": observed[action.ref],
                }
                if _open_review(
                    run,
                    item,
                    action.review_kind,
                    payload,
                    fingerprint=observed[action.ref],
                    ctx=ctx,
                    changes=result.changes,
                    dry_run=dry,
                ):
                    result.reviews += 1
        if rows:
            part = catalog_services.update_by_sku(run.source.vendor, rows, ctx=ctx, dry_run=dry)
            result.changes.changes.extend(part.changes)
            result.applied = 0 if dry else len(rows)
        if not dry:
            _summary(run, result, "stock", dry, ctx)
    return result


def sync_prices(
    run: ImportRun,
    *,
    ctx: AuditContext,
    now: dt.datetime,
    max_age: dt.timedelta,
    vat_rate_for: VatRateFor,
    max_change_pct: Decimal = engine.DEFAULT_MAX_CHANGE_PCT,
    dry_run: bool = False,
) -> SyncResult:
    """Plan and apply the net prices of the source's matched items (supplier gross prices from the
    item's state: `price` and an optional `sale_price`).

    `vat_rate_for(product, observed_at)` gives the rate (looked up once per fiscal category, vendor
    and day); a product without one is an error, never a guess. A VAT-exempt vendor's rate is 0, so
    its net price equals the supplier gross (pending a lane-a decision, pinned by a test). A
    change above `max_change_pct`, a sale and stale data open a `ReviewItem` and write nothing;
    the product's own sale is kept when the regular price moves. Products are locked before the
    plan is made (see `sync_stock`); the supplier's price is applied as observed.
    """
    dry = dry_run or run.dry_run
    with transaction.atomic():
        items = {item.pk: item for item in _items(run) if getattr(item, "state", None) is not None}
        order = {pk: n for n, pk in enumerate(items)}
        result = SyncResult([], ChangeSet())
        by_rate: dict[
            Decimal, tuple[list[engine.PriceObservation], dict[int, engine.PriceProduct]]
        ] = {}
        rates: dict[tuple[str, int, dt.date], Decimal | str] = {}
        obs_by_ref: dict[int, engine.PriceObservation] = {}
        for item in items.values():
            state = item.state
            product = _product(item)
            key = (product.fiscal_category, product.vendor_id, state.observed_at.date())
            if key not in rates:  # one tax lookup per category, vendor and day, not per product
                try:
                    rates[key] = vat_rate_for(product, state.observed_at)
                except VatRateUnavailable as exc:  # no rate or profile: reported, the rest goes on
                    logger.warning(
                        "ingest price sync: no VAT rate for %s", product.sku, exc_info=True
                    )
                    rates[key] = str(exc)
            rate = rates[key]
            if isinstance(rate, str):
                result.errors.append(f"{product.sku}: {rate}")
                continue
            observation = engine.PriceObservation(
                item.pk,
                product.pk,
                state.observed_at,
                _decimal(state.state.get("price")),
                _decimal(state.state.get("sale_price")),
            )
            obs_by_ref[item.pk] = observation
            observations, products = by_rate.setdefault(rate, ([], {}))
            observations.append(observation)
            products[product.pk] = engine.PriceProduct(product.pk, product.price_net)
        price_actions: list[engine.PriceAction] = []
        for rate, (observations, products) in by_rate.items():
            price_actions.extend(
                engine.plan_price_actions(
                    observations,
                    products,
                    now=now,
                    max_age=max_age,
                    vat_rate=rate,
                    max_change_pct=max_change_pct,
                )
            )
        price_actions.sort(key=lambda action: order[action.ref])  # item order, whatever the rate
        result.actions.extend(price_actions)
        for action in price_actions:
            item = items[action.ref]
            if action.kind == engine.SET_PRICE and action.price_net is not None:
                _set_price(_product(item), action.price_net, ctx=ctx, dry=dry, result=result)
            elif action.kind == engine.REVIEW and action.review_kind:
                observation = obs_by_ref[action.ref]
                fingerprint = (
                    observation.observed_at.isoformat()
                    if action.reason == "stale"
                    else f"{observation.price_gross}|{observation.sale_price_gross}"
                )
                payload = {
                    "sync": "price",
                    "reason": action.reason,
                    "old_net": _text(action.old_net),
                    "new_net": _text(action.price_net),
                    "change_pct": _text(action.change_pct),
                }
                if _open_review(
                    run,
                    item,
                    action.review_kind,
                    payload,
                    fingerprint=fingerprint,
                    ctx=ctx,
                    changes=result.changes,
                    dry_run=dry,
                ):
                    result.reviews += 1
        if not dry:
            _summary(run, result, "price", dry, ctx)
    return result


def _text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _set_price(
    product: Product, price_net: Decimal, *, ctx: AuditContext, dry: bool, result: SyncResult
) -> None:
    try:
        with transaction.atomic():
            part = catalog_services.set_product_price(
                product,
                price_net=price_net,
                sale_price_net=product.sale_price_net,
                sale_from=product.sale_from,
                sale_to=product.sale_to,
                ctx=ctx,
                dry_run=dry,
            )
    except ValidationError as exc:
        result.errors.append(f"{product.sku}: {'; '.join(exc.messages)}")
        return
    result.changes.changes.extend(part.changes)
    if not dry:
        result.applied += 1


def run_sync(
    source: SupplierSource, kind: str, *, ctx: AuditContext, now: dt.datetime
) -> ImportRun | None:
    """One scheduled stock or price run of `source`: queue it (a write run only when the source's
    write flag is on, else a dry run), sync, and close it with its counters and a plain report.

    Any failure, the queueing included, is logged and, once the run exists, ends it as failed with
    the reason; it is never raised, so one source cannot stop the others. Returns the run, or None
    when it could not even be queued.

    The run states have no `partial`: a run is `succeeded` or `failed`. Each sync is one
    transaction (all the plan or nothing), so a failure inside it rolls the whole sync back and
    the failed run reports `errors=1` with nothing applied. Only when the close itself fails
    after the sync committed are the writes real: the failed run then keeps the computed
    counters.

    A network source (ING.3: the Store API) is fetched first on a stock run, through the
    SSRF-guarded transport and outside any transaction; the fetched states and the sync are then
    one transaction. A dry run fetches and records the same way and rolls that transaction back,
    so its plan and report equal the real run's and nothing it touched stays (no summary audit,
    as for a file source). A price run on a network source fetches and writes no price yet; its
    identity checks still run on the stored states."""
    run: ImportRun | None = None
    counters: dict[str, int] | None = None
    try:
        run, _ = queue_run(source, kind, ctx=ctx, write=source.write_enabled)
        transition_run(run, engine.RUNNING, ctx=ctx)
        fetched: fetch.FetchResult | None = None
        identity: SyncResult | None = None
        notes: list[str] = []
        if fetch.is_network(source) and kind == ImportRun.Kind.PRICE:
            # Store API prices cannot feed the ING.8 sale rule yet (the current price is the
            # sale price while a sale runs): no fetch, no price written. Follow-up in ING.3.
            result = SyncResult([], ChangeSet())
            counters = _counters(result)
            notes.append("prices are not supported yet for Store API sources: nothing fetched")
            identity = sync_identity(run, ctx=ctx)  # stored states only, as on a file source
        elif fetch.is_network(source):
            raws = fetch.discover(source)  # network only, no transaction held open
            with transaction.atomic():
                fetched = fetch.record(run, raws, ctx=ctx, now=now)
                restocks = _back_in_stock_reviews(run, fetched, ctx=ctx, now=now)
                result = _sync(run, kind, ctx=ctx, now=now)
                if run.dry_run:
                    # The dry run records the fetched states for real so that its plan is the
                    # real run's plan, then rolls the savepoint back: nothing it wrote stays.
                    # Like a file source's dry run, it leaves no summary audit.
                    transaction.set_rollback(True)
            notes.append(f"back in stock reviews opened: {restocks}")
            counters = _counters(result)
        else:
            result = _sync(run, kind, ctx=ctx, now=now)
            counters = _counters(result)
            if kind == ImportRun.Kind.PRICE:
                identity = sync_identity(run, ctx=ctx)
        log = "\n".join(
            [
                f"{kind} sync, dry run: {run.dry_run}",
                *([fetched.summary(), *fetched.errors] if fetched else []),
                *notes,
                f"reviews opened: {result.reviews}",
                *result.errors,
            ]
        )
        if identity is not None:
            log += f"\nidentity reviews opened: {identity.reviews}"
        transition_run(run, engine.SUCCEEDED, ctx=ctx, counters=counters, log=log)
    except Exception as exc:
        logger.exception("ingest %s sync of source %s failed", kind, source.code)
        if run is not None:
            _fail(run, exc, ctx, counters)
    return run


def _back_in_stock_reviews(
    run: ImportRun, fetched: fetch.FetchResult, *, ctx: AuditContext, now: dt.datetime
) -> int:
    """Open a non-blocking review for each item recorded out of stock that reports "in stock"
    again without a quantity: the product keeps 0 (no quantity is invented) until a person sets
    it. Fires once per transition (the new state no longer says 0), so a repeat opens nothing."""
    opened = 0
    for item in fetched.back_in_stock:
        payload = {"sync": "stock", "reason": fetch.BACK_IN_STOCK, "observed_at": now.isoformat()}
        if _open_review(
            run,
            item,
            ReviewItem.Kind.STALE,
            payload,
            fingerprint=f"{fetch.BACK_IN_STOCK}|{now.isoformat()}",
            ctx=ctx,
            changes=fetched.changes,
            dry_run=run.dry_run,
        ):
            opened += 1
    return opened


def _sync(run: ImportRun, kind: str, *, ctx: AuditContext, now: dt.datetime) -> SyncResult:
    if kind == ImportRun.Kind.STOCK:
        return sync_stock(run, ctx=ctx, now=now, max_age=stale_max_age())
    return sync_prices(
        run, ctx=ctx, now=now, max_age=stale_max_age(), vat_rate_for=vat_rate_resolver()
    )


def _counters(result: SyncResult) -> dict[str, int]:
    kinds = [action.kind for action in result.actions]
    return {
        "seen": len(kinds),
        "updated": result.applied,
        "unchanged": kinds.count(engine.UNCHANGED),
        "skipped": kinds.count(engine.SKIP),
        "errors": len(result.errors),
    }


def _fail(
    run: ImportRun, exc: Exception, ctx: AuditContext, counters: dict[str, int] | None = None
) -> None:
    """End a started run as failed with the reason (the type and message, no row data).

    `counters` are the real counts when the sync had already committed before the close failed
    (the writes stay applied, so the run must say so); without them the sync rolled back and the
    run reports `errors=1`."""
    try:
        run.refresh_from_db()
        if not engine.is_terminal_run(run.status):
            reason = f"{type(exc).__name__}: {exc}"[:500]
            transition_run(
                run, engine.FAILED, ctx=ctx, counters=counters or {"errors": 1}, log=reason
            )
    except Exception:
        logger.exception("ingest run %s could not be marked failed", run.public_id)
