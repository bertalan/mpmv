"""Fetching a network supplier source inside its import run (ING.3 3/n, spec 08).

A source whose adapter is a network adapter (today the generic Store API one) is read at the start
of every stock and price run, before the sync plans: `discover` reads the whole catalog through
`SafeStoreApiTransport` on the SSRF-guarded client (no database work, no transaction held open
during the requests), then `record` stores each matched item's observation as its source state.

The settings live in `SupplierSource.config["store_api"]` (the `StoreApiSource` fields). The Store
API is public: no credential is stored or sent. Items without a `SourceItem` of the source are
counted as unmatched and left to the matching flow; this step never creates items.
"""

import dataclasses
import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet

from . import engine, services
from .adapters import base, store_api
from .adapters.store_api_transport import SafeStoreApiTransport
from .models import ImportRun, SourceItem, SupplierSource

NETWORK_ADAPTERS: Final = frozenset({store_api.CODE})
CONFIG_KEY: Final = "store_api"
_FIELDS: Final = frozenset(f.name for f in dataclasses.fields(store_api.StoreApiSource))


def is_network(source: SupplierSource) -> bool:
    return source.adapter_code in NETWORK_ADAPTERS


def source_config(source: SupplierSource) -> store_api.StoreApiSource:
    """The source's Store API settings, validated (`StoreApiSourceError`, fixed text)."""
    raw = source.config.get(CONFIG_KEY) if isinstance(source.config, dict) else None
    if not isinstance(raw, dict):
        raise store_api.StoreApiSourceError("The source has no Store API settings.")
    if not set(raw) <= _FIELDS:
        raise store_api.StoreApiSourceError("The Store API settings have unknown keys.")
    try:
        return store_api.StoreApiSource(**raw)
    except TypeError:  # a value of the wrong type reached a comparison
        raise store_api.StoreApiSourceError("The Store API settings are not usable.") from None


def build_transport(source: SupplierSource) -> store_api.StoreApiTransport:
    """The production transport: every request through `safe_http.safe_get` (MIG.12)."""
    return SafeStoreApiTransport()


def discover(source: SupplierSource) -> list[base.RawObservation]:
    """Read the whole catalog of `source`. Network only: nothing is read from or written to the
    database. Every failure is a `StoreApiError` with a fixed text (no URL, no query)."""
    config = source_config(source)
    adapter = store_api.StoreApiAdapter(build_transport(source))
    return [adapter.fetch(ref) for ref in adapter.discover(config)]


def observation(payload: Mapping[str, Any]) -> dict[str, Any]:
    """A Store API product as a source-state observation (`engine.validate_state` shape).

    The Store API gives availability as a flag, without a quantity. Out of stock is exactly 0
    units, so it is stated; in stock without a quantity is not a stock state and stays unknown
    (the stock sync then skips the item, it never guesses a number). With variants the item is
    variable and its stock belongs to the variants, which carry none in the Store API answer."""
    state: dict[str, Any] = {
        "kind": engine.SIMPLE,
        "native_id": payload["id"],
        "sku": payload["sku"],
        "title": payload.get("title", ""),
        "price": payload.get("price"),
        "source_urls": [payload["url"]] if payload.get("url") else [],
        "variations": {},
    }
    variants = payload.get("variants") or []
    if variants:
        state["kind"] = engine.VARIABLE
        state["variations"] = {
            str(v["id"]): {"native_id": v["id"], "sku": v.get("sku", ""), "price": v.get("price")}
            for v in variants
        }
    elif payload.get("in_stock") is False:
        state["stock_status"], state["stock_quantity"] = engine.STOCK_OUT, 0
    return state


@dataclass
class FetchResult:
    seen: int = 0
    changed: int = 0
    unmatched: int = 0
    errors: list[str] = field(default_factory=list)
    changes: ChangeSet = field(default_factory=ChangeSet)

    def summary(self) -> str:
        return (
            f"fetched: {self.seen}, state changes: {self.changed}, "
            f"unmatched: {self.unmatched}, errors: {len(self.errors)}"
        )


def record(
    run: ImportRun,
    raws: Sequence[base.RawObservation],
    *,
    ctx: AuditContext,
    now: dt.datetime,
    dry_run: bool = False,
) -> FetchResult:
    """Store the observation of every matched item through `services.record_source_state`.

    An item whose observation is refused (`StateError`, `StateConflict`) is an error line and the
    others go on. `dry_run` is passed through; `sync.run_sync` instead records for real inside a
    savepoint it rolls back on a dry run, so the plan that follows sees the same states."""
    result = FetchResult(seen=len(raws))
    keys: dict[str, base.RawObservation] = {}
    shared: set[str] = set()
    for raw in raws:
        key = engine.mapping_key(str(raw.payload["sku"]))
        if key in keys:  # two products match one item: neither is applied
            shared.add(key)
        keys[key] = raw
    result.errors.extend(
        f"{keys[key].payload['sku']}: two products share this SKU." for key in sorted(shared)
    )
    items = {
        item.sku_key: item
        for item in SourceItem.objects.filter(source=run.source, sku_key__in=list(keys))
    }
    for key, raw in keys.items():
        if key in shared:
            continue
        item = items.get(key)
        if item is None:
            result.unmatched += 1
            continue
        try:
            changed, changes = services.record_source_state(
                item, observation(raw.payload), ctx=ctx, now=now, dry_run=dry_run
            )
        except (engine.StateError, services.StateConflict) as exc:
            result.errors.append(f"{item.sku}: {exc}")
            continue
        result.changed += int(changed)
        result.changes.changes.extend(changes.changes)
    return result
