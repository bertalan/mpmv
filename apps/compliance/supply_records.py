"""Records of facilitated supplies (CMP.12): the export per vendor and period.

VAT directive art. 242a and Reg. 282/2011 art. 54c(2). The rows are built from what the orders
recorded (`supply_records_engine`): the current version of each paid vendor order and the vendor
identity frozen in the order (`vendor_snapshot`: name, VAT number, country and, since CMP.12 2a,
registered office and contact e-mail; for an older order these two are read from VEN.12 at export
time, an imported legacy order froze them on the import day, an anonymised order has them
dropped and exports both empty, with its tax code and IBAN, never today's profile, and the rows
say which in `supplier_contact_source`). The tax code and the IBAN are never
copied into the order (encrypted at rest, SEC.3): they are read from VEN.12. Nothing is
recomputed.

Retention (spec 11, "Retention per data type"): the records live in the order snapshots, which a
CMP.4 erasure never touches (D-29, D-30) and the retention job anonymises only after
`tax_retention_until`, keeping amounts, countries, dates, rates and nature codes. That date counts
from the year of the order's latest tax date (the payment, or an amendment taxed later; orders
migration 0025), so a record is never anonymised before 10 years from the end of the year of its
transaction. An erasure leaves the records in place and no separate copy is kept. The
anonymisation of an order drops the supplier's frozen registered office and contact e-mail from
its `vendor_snapshot` (orders migration 0026), keeping the name, VAT number and country.

A vendor order is in the period when the tax date of its v1 (`versions.tax_date`: the payment
day in the business time zone) falls in it. An export is a read: it is audited with the vendor,
the period and the counts, never the contents.
"""

import datetime as dt
from collections.abc import Iterator, Mapping
from typing import Any, Final

from apps.core.audit import AuditContext, record
from apps.core.services import NoPlatformOperator, current_operator
from apps.orders import versions
from apps.orders.models import PrivacyStatus, VendorOrder
from apps.vendors.models import Vendor

from . import supply_records_engine as engine

ACTION_EXPORTED: Final = "compliance.supply_records_exported"
# The tax date is a business-zone day; a day either side of the UTC window covers any offset.
_ZONE_MARGIN: Final = dt.timedelta(days=1)


def _platform(at: dt.datetime, cache: dict[int, engine.Platform]) -> engine.Platform:
    """The operator valid when the supply was paid; today's for a supply before the first
    configuration (a migrated legacy order)."""
    try:
        operator = current_operator(at)
    except NoPlatformOperator:
        operator = current_operator()
    if operator.pk not in cache:
        cache[operator.pk] = engine.Platform(
            name=operator.legal_name, country=operator.country, vat_number=operator.vat_number
        )
    return cache[operator.pk]


def _postal_address(office: Mapping[str, Any]) -> str:
    def joined(sep: str, *parts: object) -> str:
        return sep.join(str(part) for part in parts if part)

    street = joined(" ", office.get("street"), office.get("street_number"))
    city = joined(" ", office.get("postal_code"), office.get("city"), office.get("province"))
    return joined(", ", street, city, office.get("country"))


def _supplier(sub: VendorOrder) -> engine.Supplier:
    """The supplier as the order froze it. A snapshot without `legal_name` (a legacy order
    written before VEN.12) falls back to its `display_name`, a trade name, then to the live
    legal name: the only case where `supplier_name` is not the registered name."""
    frozen = sub.vendor_snapshot or {}
    vendor = sub.vendor
    office = frozen.get("registered_office")
    anonymised = sub.order.privacy_status == PrivacyStatus.ANONYMIZED
    if anonymised:
        # The retention is over and the contact was dropped (orders 0026): never today's profile,
        # and so neither today's tax code nor IBAN (below).
        office, email, source = {}, "", engine.CONTACT_ERASED
    elif isinstance(office, Mapping) and "contact_email" in frozen:
        email = str(frozen["contact_email"] or "")
        # An imported legacy order froze the profile of the import day, not of the order day.
        imported = sub.order.legacy_wp_order_id is not None
        source = engine.CONTACT_FROM_IMPORT if imported else engine.CONTACT_FROM_ORDER
    else:  # built before CMP.12 2a: the snapshot is never rewritten, so VEN.12 as it is today
        office, email = vendor.registered_office(), vendor.contact_email
        source = engine.CONTACT_FROM_PROFILE
    return engine.Supplier(
        name=str(frozen.get("legal_name") or frozen.get("display_name") or vendor.legal_name),
        trading_name=str(frozen.get("display_name") or vendor.display_name),
        postal_address=_postal_address(office),
        electronic_address=email,
        vat_number=str(frozen.get("vat_number") or ""),
        tax_number="" if anonymised else vendor.tax_code or "",
        country=str(frozen.get("country") or ""),
        bank_account="" if anonymised else vendor.iban or "",
        contact_source=source,
    )


def _supplies(vendor: Vendor, first: dt.date, last: dt.date) -> Iterator[engine.Supply]:
    start = dt.datetime.combine(first, dt.time.min, tzinfo=dt.UTC) - _ZONE_MARGIN
    end = dt.datetime.combine(last, dt.time.min, tzinfo=dt.UTC) + 2 * _ZONE_MARGIN
    subs = (
        VendorOrder.objects.filter(
            vendor=vendor,
            current_version__isnull=False,
            order__paid_at__gte=start,
            order__paid_at__lt=end,
        )
        .select_related("order", "vendor", "current_version")
        .order_by("order__paid_at", "order__number", "id")
    )
    platforms: dict[int, engine.Platform] = {}
    for sub in subs:
        if not first <= versions.tax_date(sub) <= last:
            continue
        version, paid_at = sub.current_version, sub.order.paid_at
        if version is None or paid_at is None:  # excluded by the query; narrows the types
            continue
        arrival = versions.delivery_address(sub, version)
        yield engine.Supply(
            platform=_platform(paid_at, platforms),
            supplier=_supplier(sub),
            order_number=sub.order.number,
            package_ref=str(sub.public_id),
            version=version.number,
            state=sub.state,
            snapshot=version.snapshot,
            # No ship-from is stored before CMP.17: the vendor's country, which the tax engine
            # also takes as the departure country, and the contract requires (CMP.13).
            dispatch_country=str((sub.vendor_snapshot or {}).get("country") or vendor.country),
            arrival_postcode=str(arrival.get("postcode") or ""),
            arrival_city=str(arrival.get("city") or ""),
            shipped_at=sub.shipped_at,
        )


def export_supply_records(
    vendor: Vendor, first: dt.date, last: dt.date, *, ctx: AuditContext
) -> list[dict[str, str]]:
    """The article 54c(2) rows of `vendor`'s supplies with a tax date from `first` to `last`
    (inclusive), oldest first; `supply_records_engine.to_csv` writes them as CSV."""
    if last < first:
        raise ValueError("The period ends before it starts.")
    supplies = list(_supplies(vendor, first, last))
    rows = engine.rows(supplies)
    record(
        ctx,
        ACTION_EXPORTED,
        "vendors.vendor",
        str(vendor.public_id),
        None,
        {
            "first": first.isoformat(),
            "last": last.isoformat(),
            "packages": len(supplies),
            "rows": len(rows),
        },
    )
    return rows
