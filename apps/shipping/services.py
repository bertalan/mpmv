"""Shipping services: audited writes of the shipping configuration (SHP.1, SHP.12, SHP.14), and
the zone and special-area snapshots the pure resolution works on.

Carriers, country groups, zones, shipping methods, weight bands, special areas, the treatments
methods give them and pickup options are prices or decide them, so every create, change and
delete goes through here, whatever the adapter (admin, the SHP.5 and SHP.13 imports, the SHP.6
editor): it is validated, returned as a ChangeSet (dry-run) and written to the audit log with
before and after (spec 01 conventions, docs/dev/audit-trail.md).
"""

import datetime as dt
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from django.db import models, transaction
from django.db.models import ProtectedError, Q

from apps.core.audit import VENDOR_FIELD, AuditContext
from apps.core.changeset import ChangeSet
from apps.core.countries import EU_MEMBER_STATES
from apps.core.models import TranslationStatus
from apps.core.money import CURRENCY
from apps.core.services import current_operator, run_mutation, save_audited
from apps.core.translations import source_language
from apps.vendors.models import Vendor, VendorClosure

from . import engine as shipping_engine
from .engine import (
    QUOTE,
    AreaTreatment,
    BandSnap,
    ClosedPeriod,
    ClosureNotice,
    ClosureOutlook,
    ClosureRule,
    Destination,
    MerchantExport,
    MethodSnap,
    PickupSnap,
    ShippingConfigSnap,
    ShippingOutcome,
    SpecialAreaDecision,
    SpecialAreaSnap,
    VendorPackage,
    ZoneSnap,
    closure_outlook,
    expand_closures,
)
from .engine import merchant_shipping as engine_merchant_shipping
from .engine import quote_shipping as engine_quote_shipping
from .engine import special_area_treatment as resolve_area_treatment
from .models import (
    Carrier,
    CountryGroup,
    PickupOption,
    ShippingMethod,
    ShippingZone,
    SpecialArea,
    SpecialAreaTreatment,
    WeightBand,
    zones_using_groups,
)

type ConfigRow = (
    Carrier
    | CountryGroup
    | ShippingZone
    | ShippingMethod
    | WeightBand
    | SpecialArea
    | SpecialAreaTreatment
    | PickupOption
)

# Deletion order: rows that others point to come last (methods protect zones and carriers;
# treatments protect special areas; zones name country groups).
CONFIG_MODELS: tuple[type[models.Model], ...] = (
    WeightBand,
    SpecialAreaTreatment,
    PickupOption,
    ShippingMethod,
    ShippingZone,
    SpecialArea,
    CountryGroup,
    Carrier,
)
# Rows that belong to a method and leave with it (cascade), each audited.
METHOD_ROWS: tuple[type[WeightBand] | type[SpecialAreaTreatment], ...] = (
    WeightBand,
    SpecialAreaTreatment,
)
NOT_SNAPSHOTTED = frozenset({"id", "public_id", "created_at", "updated_at"})


def _label(obj: models.Model) -> str:
    return obj._meta.label_lower


def _check(obj: object) -> None:
    if type(obj) not in CONFIG_MODELS:
        raise TypeError(f"Not an audited shipping configuration row: {type(obj).__name__}")


def _key(obj: models.Model) -> str:
    return str(obj.public_id)  # type: ignore[attr-defined]


def config_snapshot(obj: models.Model) -> dict[str, Any]:
    """The stored fields of a row; related rows by public id, plus the owning vendor."""
    data: dict[str, Any] = {}
    for field in obj._meta.concrete_fields:
        if field.name in NOT_SNAPSHOTTED:
            continue
        if field.is_relation:
            related = getattr(obj, field.name)
            data[field.name] = None if related is None else str(related.public_id)
        else:
            data[field.name] = field.value_from_object(obj)
    if isinstance(obj, WeightBand | SpecialAreaTreatment):
        data[VENDOR_FIELD] = str(obj.method.vendor.public_id)
    return data


def save_config(obj: ConfigRow, *, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Create or update one configuration row, audited as `shipping.<model>.created|updated`.

    The row is validated with its constraints and cross-table rules (bands that overlap, a
    second default method for a vendor and zone, another vendor's zone, unknown country groups,
    negative amounts) before anything is written, so a dry run refuses what the database would.
    An update is computed against the stored row, never the edited one.
    """
    _check(obj)
    obj.full_clean()
    label = _label(obj)
    return save_audited(
        obj,
        config_snapshot,
        key=_key(obj),
        ctx=ctx,
        created=f"{label}.created",
        updated=f"{label}.updated",
        dry_run=dry_run,
    )


def _refuse_groups_in_use(targets: list[ConfigRow]) -> None:
    """Zones name country groups by code, so the database cannot protect them: refuse here."""
    codes = [obj.code for obj in targets if isinstance(obj, CountryGroup)]
    if not codes:
        return
    deleted_zones = [obj.pk for obj in targets if isinstance(obj, ShippingZone)]
    users = zones_using_groups(codes).exclude(pk__in=deleted_zones)
    if users.exists():
        raise ProtectedError(
            f"Zones use the country groups {', '.join(sorted(codes))}: change them first.",
            set(users),
        )


def delete_config(
    rows: Iterable[ConfigRow], *, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Delete configuration rows, audited as `shipping.<model>.deleted`.

    Deleting a method deletes its weight bands and special-area treatments: each one is audited
    too, so no price leaves the configuration without a trace. A country group that a remaining
    zone uses is refused with `ProtectedError`, also on dry-run; a special area a method treats
    is protected by the database.
    """
    targets = list(rows)
    for obj in targets:
        _check(obj)
    _refuse_groups_in_use(targets)
    method_ids = [obj.pk for obj in targets if isinstance(obj, ShippingMethod)]
    cascaded: list[ConfigRow] = [
        row
        for model in METHOD_ROWS
        for row in model.objects.filter(method_id__in=method_ids).select_related("method__vendor")
    ]
    unique = {(type(obj), obj.pk): obj for obj in [*cascaded, *targets]}

    changes = ChangeSet()
    with transaction.atomic():
        for model in CONFIG_MODELS:
            group = [obj for (kind, _), obj in unique.items() if kind is model]
            if not group:
                continue
            changeset = ChangeSet()
            for obj in group:
                changeset.delete(_label(obj), _key(obj), config_snapshot(obj))

            def apply(group: list[ConfigRow] = group) -> None:
                for obj in group:
                    obj.delete()

            action = f"{model._meta.label_lower}.deleted"
            run_mutation(changeset, apply, ctx=ctx, action=action, dry_run=dry_run)
            changes.changes.extend(changeset.changes)
    return changes


# --- Zones a vendor can use, as snapshots for `engine.resolve_zone`


def destination_countries(candidates: Iterable[str]) -> frozenset[str]:
    """The `candidates` that at least one active vendor's method ships to (SEO.20).

    A method counts when its vendor is active, its carrier is active and its zone covers the
    country, by an explicit code, by a country group or by the rest of the world. Read by the
    feed pairs of `seo` (shipping never imports seo): the caller passes the countries it cares
    about, so the answer never lists countries it did not ask for.
    """
    wanted = frozenset(candidates)
    groups = {group.code: frozenset(group.countries) for group in CountryGroup.objects.all()}
    zones = ShippingZone.objects.filter(
        methods__vendor__status=Vendor.Status.ACTIVE, methods__carrier__is_active=True
    ).distinct()
    found: set[str] = set()
    for zone in zones:
        covered = frozenset(zone.countries).union(
            *(groups.get(code, frozenset()) for code in zone.country_groups)
        )
        found |= wanted if shipping_engine.WORLD in covered else wanted & covered
    return frozenset(found)


def zones_available_to(vendor: Vendor) -> "models.QuerySet[ShippingZone]":
    """The platform zones and `vendor`'s own zones: never another vendor's."""
    return ShippingZone.objects.filter(Q(vendor__isnull=True) | Q(vendor=vendor))


def zone_snaps(vendor: Vendor) -> list[ZoneSnap]:
    """Snapshots of the zones `vendor` ships to, groups expanded.

    A zone is a candidate only when the vendor has a method there with an active carrier: an
    inactive carrier offers no rates (spec 06 §6.3 case 10), so its zone must not win the
    resolution over one the vendor can ship to.
    """
    served = zones_available_to(vendor).filter(
        methods__vendor=vendor, methods__carrier__is_active=True
    )  # one filter call: the same method has both
    return _snapshots(list(served.distinct()))


def _snapshots(zones: list[ShippingZone]) -> list[ZoneSnap]:
    """Snapshots of `zones`, country groups expanded."""
    codes = {code for zone in zones for code in zone.country_groups}
    members = {
        group.code: frozenset(group.countries)
        for group in CountryGroup.objects.filter(code__in=codes)
    }
    return [
        ZoneSnap(
            code=zone.code,
            priority=zone.priority,
            countries=frozenset(zone.countries),
            group_countries=frozenset().union(
                *(members.get(code, frozenset()) for code in zone.country_groups)
            ),
            postcode_patterns=tuple(zone.postcode_patterns),
            states=tuple(zone.states),
            vendor_id=zone.vendor_id,
        )
        for zone in zones
    ]


# --- Special areas a method's package may go to, for `engine.special_area_treatment` (SHP.14)


def special_area_snaps() -> list[SpecialAreaSnap]:
    """Snapshots of every special area (platform data)."""
    return [area.snap() for area in SpecialArea.objects.all()]


def area_treatments(method: ShippingMethod) -> dict[str, AreaTreatment]:
    """The treatments `method` sets, by special area code; areas it does not list get the
    default (an indicative cost subject to quote)."""
    rows = SpecialAreaTreatment.objects.filter(method=method).select_related("area")
    return {row.area.code: row.snap() for row in rows}


def special_area_decision(method: ShippingMethod, dest: Destination) -> SpecialAreaDecision | None:
    """The special area `dest` is in and the treatment `method` gives it, or None when `dest` is
    in no special area. SHP.3 turns the decision into its outcome: IndicativeRates for an
    estimate, a surcharged rate, NeedsQuote, or Blocked.

    A method whose zone reaches `dest` only through postcodes or provinces inside the area keeps
    its normal rate unless it sets a treatment of its own (`engine.zone_within_area`)."""
    (zone,) = _snapshots([method.zone])
    return resolve_area_treatment(special_area_snaps(), area_treatments(method), dest, zone)


# --- The quote of a vendor's package (SHP.3)


def _translated(rows: Iterable[Any], language: str, fallback: str) -> str:
    """The published name or label of prefetched translation `rows` in `language`, else in the
    source language, else `fallback`. Same rule as `resolve_translation`, without a query per
    row."""
    published = [row for row in rows if row.status == TranslationStatus.PUBLISHED]
    for wanted in (language, source_language()):
        for row in published:
            if row.language == wanted:
                return str(getattr(row, "name", None) or getattr(row, "label", fallback))
    return fallback


def shipping_config_snap(
    vendor: Vendor, *, quotes_enabled: bool = True, language: str = "en"
) -> ShippingConfigSnap:
    """The configuration `engine.quote_shipping` reads for `vendor`: its methods in the zones it
    can use (platform zones and its own), bands, special-area treatments, pickups and the special
    areas. A fixed number of queries, whatever the number of methods."""
    (snap,) = shipping_config_snaps([vendor], quotes_enabled=quotes_enabled, language=language)
    return snap


def shipping_config_snaps(
    vendors: Iterable[Vendor], *, quotes_enabled: bool = True, language: str = "en"
) -> list[ShippingConfigSnap]:
    """`shipping_config_snap` of many vendors, in their order, in a fixed number of queries
    whatever the number of vendors (the Google feed reads every vendor, SEO.21)."""
    vendor_list = list(vendors)
    methods = list(
        ShippingMethod.objects.filter(vendor__in=vendor_list)
        .select_related("zone", "carrier")
        .prefetch_related("bands", "translations")
    )
    zone_by_id = {
        zone.pk: snap
        for zone, snap in zip(
            (m.zone for m in methods), _snapshots([m.zone for m in methods]), strict=True
        )
    }
    treatments: dict[int, dict[str, AreaTreatment]] = {}
    rows = SpecialAreaTreatment.objects.filter(method__in=methods).select_related("area")
    for row in rows:
        treatments.setdefault(row.method_id, {})[row.area.code] = row.snap()
    pickups = list(
        PickupOption.objects.filter(vendor__in=vendor_list).prefetch_related("translations")
    )
    areas = tuple(special_area_snaps())
    return [
        ShippingConfigSnap(
            methods=tuple(
                MethodSnap(
                    key=m.key,
                    name=_translated(m.translations.all(), language, m.key),
                    vendor_id=vendor.pk,
                    zone=zone_by_id[m.zone_id],
                    carrier_code=m.carrier.code,
                    carrier_active=m.carrier.is_active,
                    service_level=m.service_level,
                    min_delivery_days=m.min_delivery_days,
                    max_delivery_days=m.max_delivery_days,
                    is_default=m.is_default,
                    free_shipping_threshold=m.free_shipping_threshold,
                    tax_treatment=m.tax_treatment,
                    over_max_weight=m.over_max_weight,
                    bands=tuple(
                        BandSnap(b.from_kg, b.to_kg, b.cost_net, b.surcharge_net)
                        for b in sorted(m.bands.all(), key=lambda b: b.from_kg)
                    ),
                    treatments=treatments.get(m.pk, {}),
                )
                for m in methods
                if m.vendor_id == vendor.pk
            ),
            pickups=tuple(
                PickupSnap(
                    vendor_id=vendor.pk,
                    key=p.key,
                    label=_translated(p.translations.all(), language, p.key),
                    cost_net=p.cost_net,
                    address=p.address,
                )
                for p in pickups
                if p.vendor_id == vendor.pk
            ),
            areas=areas,
            quotes_enabled=quotes_enabled,
        )
        for vendor in vendor_list
    ]


def quote_shipping(
    vendor: Vendor,
    package: VendorPackage,
    dest: Destination,
    *,
    quotes_enabled: bool = True,
    language: str = "en",
) -> ShippingOutcome:
    """The shipping of `vendor`'s package to `dest`: Rates, IndicativeRates, NeedsQuote or
    Blocked, net of VAT (spec 06 §6.2). Reads only; the amounts are not stored here, the order
    keeps its own snapshot. `quotes_enabled` is the platform switch of the quote flow (SHP.9)."""
    if package.vendor_id != vendor.pk:
        raise ValueError("The package belongs to another vendor.")
    cfg = shipping_config_snap(vendor, quotes_enabled=quotes_enabled, language=language)
    return engine_quote_shipping(package, dest, cfg)


def methods_missing_return_estimate(vendor: Vendor, *, estimate: str) -> list[ShippingMethod]:
    """The vendor's methods for goods not returnable by post while the sales terms state no
    maximum return-cost estimate (VEN.36, art. 49(1)(i) Codice del consumo); empty when stated."""
    if estimate.strip():
        return []
    return list(
        ShippingMethod.objects.filter(vendor=vendor, not_returnable_by_post=True)
        .select_related("zone")
        .order_by("zone__code", "key")
    )


# --- Vendor closures (VEN.20): the schedule the vendors app stores, as shipping reads it ---------


def _closure_rows(vendor_ids: Iterable[int]) -> dict[int, list[VendorClosure]]:
    rows: dict[int, list[VendorClosure]] = {vendor_id: [] for vendor_id in vendor_ids}
    for closure in VendorClosure.objects.filter(vendor_id__in=list(rows)):
        rows[closure.vendor_id].append(closure)
    return rows


def vendor_closed_periods(
    vendor_ids: Iterable[int], start: dt.date, end: dt.date
) -> dict[int, tuple[ClosedPeriod, ...]]:
    """The closed periods of each vendor that touch `start` to `end`, whole and sorted (a vendor
    with no closure maps to an empty tuple). One query, whatever the number of vendors."""
    return {
        vendor_id: expand_closures(
            [ClosureRule(c.start_date, c.end_date, c.repeats_yearly) for c in closures],
            start,
            end,
        )
        for vendor_id, closures in _closure_rows(vendor_ids).items()
    }


def closure_outlooks(vendor_ids: Iterable[int], today: dt.date) -> dict[int, ClosureOutlook]:
    """The notice and the dispatch date of each vendor on `today`, in one query whatever the
    number of vendors. `today` is the date in the business time zone
    (`apps.vendors.services.business_today()`): storefront, product page, cart and checkout must
    all pass the same one."""
    return {
        vendor_id: closure_outlook(
            [
                (ClosureRule(c.start_date, c.end_date, c.repeats_yearly), c.notice_days)
                for c in closures
            ],
            today,
        )
        for vendor_id, closures in _closure_rows(vendor_ids).items()
    }


def closure_notices(vendor_ids: Iterable[int], today: dt.date) -> dict[int, ClosureNotice | None]:
    """The neutral notice of each vendor on `today` (None for none), in one query (see
    `closure_outlooks`)."""
    return {vendor_id: o.notice for vendor_id, o in closure_outlooks(vendor_ids, today).items()}


def closure_notice(vendor_id: int, today: dt.date) -> ClosureNotice | None:
    """The neutral notice of one vendor on `today`, or None (see `closure_notices`)."""
    return closure_notices([vendor_id], today)[vendor_id]


def merchant_shipping_export(
    vendors: Iterable[Vendor], weights: Mapping[int, Iterable[Decimal]] | None = None
) -> MerchantExport:
    """The Google Merchant `shipping` entries of `vendors` (SHP.11), read from their shipping
    tables, never typed in the feed. `weights` maps a vendor id to the weights (kg) of its
    products, passed in because `shipping` does not import `catalog`: every entry is priced like
    `quote_shipping` for a package of that weight alone ("the feed shows what checkout charges").
    Shipped from the platform country (`current_operator()`). Prices are NET of VAT (`price_net`;
    `apps.seo.merchant_shipping` adds the VAT, as `shipping` cannot import `tax`) and the currency
    is the platform's. The platform's special areas complete the entries (surcharged areas, areas
    not offered), as checkout does."""
    ship_from = current_operator().country
    configs = shipping_config_snaps(list(vendors))
    methods = [m for cfg in configs for m in cfg.methods]
    return engine_merchant_shipping(
        methods,
        currency=CURRENCY,
        ship_from=ship_from,
        areas=special_area_snaps(),
        weights=weights,
        # The policy checkout uses: `shipping_config_snap` leaves it at the QUOTE default (no
        # platform setting yet), so the export passes the same constant.
        default_over_max_weight=QUOTE,
    )


# --- The daily health check (SHP.8): read-only, runs the seven pure checks of the engine -------


def run_health_check(
    products_without_weight: Iterable[shipping_engine.ProductRef] = (),
) -> shipping_engine.HealthReport:
    """Run the seven checks over the whole shipping configuration. The published-products check
    needs the catalog, which `shipping` never imports: the caller (the `cart` layer) passes the
    products without a weight in.

    Checks 3, 4 and 7 look at usable methods only (an active vendor and an active carrier): a
    half-built method of a closed vendor or an inactive carrier is check 6's business, and a
    default on an inactive carrier must not hide a zone with no usable default. Check 6 skips
    vendors that are still applicants or onboarding: they may set methods up before activation.
    A vendor with a pickup option but no method is not reported by check 1."""
    e = shipping_engine
    active = [
        e.VendorRef(pk, name)
        for pk, name in Vendor.objects.filter(status=Vendor.Status.ACTIVE).values_list(
            "pk", "display_name"
        )
    ]
    active_ids = {v.pk for v in active}
    methods = list(
        ShippingMethod.objects.select_related("vendor", "zone", "carrier").prefetch_related("bands")
    )

    def facts_of(method: ShippingMethod) -> shipping_engine.MethodFacts:
        return e.MethodFacts(
            pk=method.pk,
            vendor_id=method.vendor_id,
            vendor_name=method.vendor.display_name,
            zone_id=method.zone_id,
            zone_code=method.zone.code,
            key=method.key,
            is_default=method.is_default,
            bands=tuple((b.from_kg, b.to_kg) for b in method.bands.all()),
        )

    usable = [facts_of(m) for m in methods if m.vendor_id in active_ids and m.carrier.is_active]
    # Check 6 reports vendors that were switched off, not those not yet switched on.
    switched_off = [
        facts_of(m)
        for m in methods
        if m.vendor.status in (Vendor.Status.SUSPENDED, Vendor.Status.CLOSED)
    ]
    with_methods = {m.vendor_id for m in methods}
    with_methods |= set(PickupOption.objects.values_list("vendor_id", flat=True))
    findings = [
        *e.vendors_without_zones(active, with_methods),
        *e.uncovered_countries(EU_MEMBER_STATES, _zone_coverage(active_ids)),
        *e.empty_bands(usable),
        *e.band_gaps(usable),
        *e.products_without_weight(products_without_weight),
        *e.inactive_vendor_zones(switched_off, active_ids),
        *e.no_default_method(usable),
    ]
    return e.HealthReport(tuple(findings))


def _zone_coverage(active_vendor_ids: set[int]) -> list[shipping_engine.ZoneCoverage]:
    """Platform zones that an active vendor serves with an active carrier. A vendor's own zone
    is visible to that vendor only, so it covers no country for the platform; a zone narrowed
    by postcode or province covers only part of a country."""
    zones = list(
        ShippingZone.objects.filter(
            vendor__isnull=True,
            methods__carrier__is_active=True,
            methods__vendor_id__in=active_vendor_ids,
            postcode_patterns=[],
            states=[],
        ).distinct()
    )
    codes = {code for zone in zones for code in zone.country_groups}
    members = {g.code: frozenset(g.countries) for g in CountryGroup.objects.filter(code__in=codes)}
    return [
        shipping_engine.ZoneCoverage(
            frozenset(zone.countries).union(
                *(members.get(code, frozenset()) for code in zone.country_groups)
            )
        )
        for zone in zones
    ]
