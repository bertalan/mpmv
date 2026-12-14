"""ORD.2, owner decision D-29: fiscal snapshot fields are immutable; only the audited scrub
service (restrict after the active phase, anonymise after year 10) may change them."""

import datetime as dt
import json
import zoneinfo
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.models import AuditLog
from apps.orders import amendment_engine as am
from apps.orders import engine, services, versions
from apps.orders.models import Order, VendorOrder
from apps.orders.services import LineInput, ScrubNotDue, VendorOrderInput
from apps.orders.tests.factories import (
    OrderAmendmentFactory,
    OrderFactory,
    VendorOrderFactory,
    unchecked,
)
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM)
PLACED = dt.datetime(2027, 3, 15, 10, 0, tzinfo=dt.UTC)
COMMISSION = {
    "rule_id": "default",
    "version": 1,
    "percent": "10.00",
    "base": "goods",
    "fee_percent": "1.40",
    "fee_fixed": "0.25",
    "fee_base": "gross",
}


def run_sql(*statements: tuple[str, list[Any]]) -> None:
    with transaction.atomic(), connection.cursor() as cursor:
        for sql, params in statements:
            cursor.execute(sql, params)


def ago(**delta: int) -> dt.datetime:
    return timezone.now() - dt.timedelta(**delta)


def backdate(order: Order, created: dt.datetime) -> None:
    """Set created_at without the triggers (test set-up): the retention dates count from it,
    and the database checks them against its own clock."""
    until = engine.tax_retention_until(created, zoneinfo.ZoneInfo("Europe/Rome"))
    with unchecked():
        Order.objects.filter(pk=order.pk).update(created_at=created, tax_retention_until=until)
    order.refresh_from_db()


def place(created: dt.datetime | None = None, **overrides: object) -> Order:
    sub = VendorOrderInput(
        vendor=VendorFactory.create(),
        lines=[
            LineInput(
                product=None,
                sku="S1",
                title="Cup",
                unit_price_net=Decimal("10.00"),
                quantity=1,
                tax_rate=Decimal("22"),
                tax_reason="domestic",
            )
        ],
        commission_snapshot=COMMISSION,
    )
    values: dict[str, object] = {
        "email": "buyer@example.com",
        "language": "it",
        "billing_address": {"line1": "1 Via Test", "city": "Roma"},
        "billing_country": "IT",
        "shipping_address": {"line1": "2 Via Test", "city": "Milano"},
        "shipping_country": "IT",
        "customer_name": "Mario Rossi",
        "customer_vat_number": "IT12345678901",
        "customer_tax_id": "RSSMRA80A01H501U",
        "vat_validation": {
            "consultation": "WAPIAAAA",
            "at": "2027-03-15T10:00:00Z",
            "name": "ROSSI SRL",
        },
        "vendor_orders": [sub],
        "ctx": CTX,
        "now": PLACED,
    }
    values.update(overrides)
    order, _ = services.create_order(**values)  # type: ignore[arg-type]
    assert order is not None
    if created is not None:
        backdate(order, created)
    return order


# --- MIG.4: legacy orders may be inserted in any state ----------------------------------------


def test_a_legacy_order_may_be_created_in_a_final_state() -> None:
    order = place(state="closed", legacy_wp_order_id=4711)
    assert Order.objects.get(pk=order.pk).state == "closed"


def test_a_legacy_sub_order_may_be_created_in_a_final_state() -> None:
    sub = VendorOrderInput(
        vendor=VendorFactory.create(),
        lines=[
            LineInput(
                product=None,
                sku="S1",
                title="Cup",
                unit_price_net=Decimal("10.00"),
                quantity=1,
                tax_rate=Decimal("22"),
                tax_reason="domestic",
            )
        ],
        commission_snapshot=COMMISSION,
        state="completed",
    )
    order = place(state="closed", legacy_wp_order_id=4712, vendor_orders=[sub])
    assert order.vendor_orders.get().state == "completed"


def test_a_non_legacy_order_keeps_the_initial_state_rule() -> None:
    with pytest.raises(ValueError, match="initial state"):
        place(state="closed")
    sub = VendorOrderInput(
        vendor=VendorFactory.create(),
        lines=[
            LineInput(
                product=None,
                sku="S1",
                title="Cup",
                unit_price_net=Decimal("10.00"),
                quantity=1,
                tax_rate=Decimal("22"),
                tax_reason="domestic",
            )
        ],
        commission_snapshot=COMMISSION,
        state="completed",
    )
    with pytest.raises(ValueError, match="legacy"):
        place(vendor_orders=[sub])


def test_the_database_accepts_a_final_state_only_with_a_legacy_id() -> None:
    kwargs = {"number": "2998-000101", "email": "a@example.com", "billing_country": "IT",
              "shipping_country": "IT", "goods_net": 0, "shipping_net": 0, "tax_total": 0,
              "grand_total": 0}  # fmt: skip
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.objects.bulk_create([Order(**kwargs, state="closed")])
    Order.objects.bulk_create([Order(**kwargs, state="closed", legacy_wp_order_id=99)])


def test_the_save_guard_follows_the_same_legacy_rule() -> None:
    order = OrderFactory.build(state="closed", legacy_wp_order_id=5)
    order.save()
    assert Order.objects.get(pk=order.pk).state == "closed"


# --- D-29: the fiscal fields are immutable ----------------------------------------------------


FISCAL = {
    "email": "other@example.com",
    "customer_name": "Someone Else",
    "customer_vat_number": "IT00000000000",
    "customer_tax_id": "XXXXXXXXXXXXXXXX",
    "billing_address": {"line1": "other"},
    "shipping_address": {"line1": "other"},
    "billing_country": "DE",
    "shipping_country": "DE",
    "vat_validation": {"consultation": "FAKE"},
}


@pytest.mark.parametrize(("column", "value"), list(FISCAL.items()))
def test_a_direct_update_of_a_fiscal_field_fails(column: str, value: object) -> None:
    order = place()
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.objects.filter(pk=order.pk).update(**{column: value})


def test_raw_sql_cannot_change_an_address_either() -> None:
    order = place()
    with pytest.raises(IntegrityError):
        run_sql(("UPDATE orders_order SET billing_address = '{}' WHERE id = %s", [order.pk]))


@pytest.mark.parametrize(
    ("mode", "assignment"),
    [
        ("restrict", "email = 'x@example.com'"),
        ("anonymise", "grand_total = 1"),
        ("anonymise", "shipping_country = 'DE'"),
    ],
)
def test_a_client_setting_the_scrub_mode_does_not_unlock_other_columns(
    mode: str, assignment: str
) -> None:
    order = place()
    with pytest.raises(IntegrityError):
        run_sql(
            ("SELECT set_config('mpmv.order_scrub', %s, true)", [mode]),
            (f"UPDATE orders_order SET {assignment} WHERE id = %s", [order.pk]),  # noqa: S608 (column assignment written in the test, values bound)
        )


def test_orders_and_sub_orders_cannot_be_deleted() -> None:
    sub = VendorOrderFactory.create()
    with pytest.raises(IntegrityError), transaction.atomic():
        VendorOrder.objects.filter(pk=sub.pk).delete()
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.objects.filter(pk=sub.order_id).delete()


# --- the scrub service ------------------------------------------------------------------------

OLD = dt.datetime(2015, 6, 1, 12, 0, tzinfo=dt.UTC)  # past 31 Dec of year 10
MID = dt.datetime(2024, 1, 15, 12, 0, tzinfo=dt.UTC)  # past 24 months, far from year 10


def with_phone(order: Order) -> VendorOrder:
    sub = order.vendor_orders.get()
    VendorOrder.objects.filter(pk=sub.pk).update(
        carrier_contact_phone="+39 0000 000", support_notes="called twice"
    )
    return VendorOrder.objects.get(pk=sub.pk)


def test_restrict_before_the_active_phase_is_refused() -> None:
    order = place(created=ago(days=700))
    with pytest.raises(ScrubNotDue):
        services.restrict_order(order, ctx=CTX)
    with pytest.raises(ScrubNotDue):
        services.restrict_order(order, ctx=CTX, dry_run=True)


def test_restrict_drops_only_the_non_fiscal_fields_and_audits() -> None:
    order = place(created=MID)
    with_phone(order)
    changeset = services.restrict_order(order, ctx=CTX)
    assert not changeset.is_empty
    sub = order.vendor_orders.get()
    assert (sub.carrier_contact_phone, sub.support_notes) == ("", "")
    order.refresh_from_db()
    assert order.restricted_at is not None
    assert order.email == "buyer@example.com"  # fiscal data stays
    assert order.billing_address["city"] == "Roma"
    entries = AuditLog.objects.filter(action="orders.restrict")
    assert entries.count() == 2  # the sub-order and the order
    assert all("+39" not in str(e.before) + str(e.after) for e in entries)


def test_the_active_phase_setting_can_only_lengthen_it(settings: object) -> None:
    order = place(created=ago(days=30 * 30))  # about 30 months
    settings.ORDER_ACTIVE_PHASE_MONTHS = 36  # type: ignore[attr-defined]
    with pytest.raises(ScrubNotDue):
        services.restrict_order(order, ctx=CTX)
    settings.ORDER_ACTIVE_PHASE_MONTHS = 6  # type: ignore[attr-defined]  # shorter: ignored
    young = place(created=ago(days=200))
    with pytest.raises(ScrubNotDue):
        services.restrict_order(young, ctx=CTX)
    settings.ORDER_ACTIVE_PHASE_MONTHS = 24  # type: ignore[attr-defined]
    services.restrict_order(order, ctx=CTX)


def test_a_dry_run_scrub_writes_nothing() -> None:
    order = place(created=OLD)
    with_phone(order)
    audited = AuditLog.objects.count()
    changeset = services.restrict_order(order, ctx=CTX, dry_run=True)
    assert not changeset.is_empty
    assert order.vendor_orders.get().carrier_contact_phone == "+39 0000 000"
    order.refresh_from_db()
    assert order.restricted_at is None
    assert AuditLog.objects.count() == audited

    changeset = services.anonymise_order(order, ctx=CTX, dry_run=True)
    assert not changeset.is_empty
    order.refresh_from_db()
    assert order.email == "buyer@example.com"
    assert AuditLog.objects.count() == audited


def test_anonymise_before_year_ten_is_refused() -> None:
    order = place(created=MID)
    for state in ("awaiting_payment", "paid"):
        services.transition_order(order, state, ctx=CTX)
    with pytest.raises(ScrubNotDue):
        services.anonymise_order(order, ctx=CTX)
    order.refresh_from_db()
    assert order.anonymised_at is None


def test_anonymise_replaces_personal_fields_and_keeps_money_country_and_rate() -> None:
    order = place(created=OLD)
    with_phone(order)
    before_money = (order.goods_net, order.tax_total, order.grand_total, order.shipping_country)
    services.anonymise_order(order, ctx=CTX)
    order.refresh_from_db()
    assert order.anonymised_at is not None
    assert order.email == engine.ANONYMISED_EMAIL
    assert order.customer_name == engine.ANONYMISED
    assert "Mario" not in str((order.billing_address, order.shipping_address, order.vat_validation))
    assert order.customer is None
    assert (order.goods_net, order.tax_total, order.grand_total, order.shipping_country) == (
        before_money
    )
    sub = order.vendor_orders.get()
    assert sub.carrier_contact_phone == ""
    assert sub.lines.get().tax_rate == Decimal("22.000")
    entries = AuditLog.objects.filter(action="orders.anonymise")
    assert entries.exists()
    assert all("Rossi" not in str(e.before) + str(e.after) for e in entries)
    assert services.anonymise_order(order, ctx=CTX).is_empty  # idempotent


def test_after_anonymisation_the_personal_fields_are_immutable_again() -> None:
    order = place(created=OLD)
    services.anonymise_order(order, ctx=CTX)
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.objects.filter(pk=order.pk).update(email="back@example.com")


# --- CMP.12 2a: the supplier contact frozen in vendor_snapshot ends with the retention ---------


def italian_place(created: dt.datetime) -> Order:
    sub = VendorOrderInput(
        vendor=VendorFactory.create(italian_company=True),
        lines=[
            LineInput(
                product=None,
                sku="S1",
                title="Cup",
                unit_price_net=Decimal("10.00"),
                quantity=1,
                tax_rate=Decimal("22"),
                tax_reason="domestic",
            )
        ],
        commission_snapshot=COMMISSION,
    )
    return place(created=created, vendor_orders=[sub])


def test_anonymisation_drops_the_supplier_contact_and_keeps_the_business_identity() -> None:
    order = italian_place(OLD)
    sub = order.vendor_orders.get()
    frozen = dict(sub.vendor_snapshot)
    assert frozen["registered_office"]["city"] == "Rome"
    assert frozen["contact_email"]
    services.anonymise_order(order, ctx=CTX)
    sub.refresh_from_db()
    assert "registered_office" not in sub.vendor_snapshot
    assert "contact_email" not in sub.vendor_snapshot
    kept = {k: v for k, v in frozen.items() if k not in services.SUPPLIER_CONTACT_KEYS}
    assert sub.vendor_snapshot == kept, "name, VAT number and country stay"
    entries = AuditLog.objects.filter(action="orders.anonymise")
    assert any("supplier_contact" in str(e.after) for e in entries)
    assert all(frozen["contact_email"] not in str(e.before) + str(e.after) for e in entries)


def vendor_snapshot_sql(sub: VendorOrder, mode: str, expression: str) -> None:
    run_sql(
        ("SELECT set_config('mpmv.order_scrub', %s, true)", [mode]),
        (f"UPDATE orders_vendororder SET vendor_snapshot = {expression} WHERE id = %s", [sub.pk]),  # noqa: S608 (expression written in the test, id bound)
    )


DROP_CONTACT = "vendor_snapshot - 'registered_office' - 'contact_email'"


def test_nothing_else_can_edit_the_vendor_snapshot() -> None:
    order = italian_place(OLD)
    sub = order.vendor_orders.get()
    with pytest.raises(IntegrityError):  # outside the scrub
        vendor_snapshot_sql(sub, "", DROP_CONTACT)
    with pytest.raises(IntegrityError):  # the scrub, but the order is not anonymised yet
        vendor_snapshot_sql(sub, "anonymise", DROP_CONTACT)
    services.anonymise_order(order, ctx=CTX)
    sub.refresh_from_db()
    for expression in (
        'vendor_snapshot || \'{"legal_name": "Other"}\'::jsonb',
        "vendor_snapshot - 'vat_number'",
        'vendor_snapshot || \'{"contact_email": "back@example.com"}\'::jsonb',
    ):
        with pytest.raises(IntegrityError):  # even on an anonymised order, only the drop
            vendor_snapshot_sql(sub, "anonymise", expression)
    with pytest.raises(IntegrityError), transaction.atomic():
        VendorOrder.objects.filter(pk=sub.pk).update(vendor_snapshot={})


def test_the_scrub_may_drop_the_contact_of_an_anonymised_order_only() -> None:
    order = italian_place(OLD)
    sub = order.vendor_orders.get()
    run_sql(
        ("SELECT set_config('mpmv.order_scrub', 'anonymise', true)", []),
        (
            "UPDATE orders_order SET email = %s, customer_name = %s, customer_vat_number = %s,"
            " customer_tax_id = %s, billing_address = %s::jsonb, shipping_address = %s::jsonb,"
            " vat_validation = %s::jsonb, privacy_status = 'anonymized', anonymised_at = now()"
            " WHERE id = %s",
            [
                engine.ANONYMISED_EMAIL,
                engine.ANONYMISED,
                engine.ANONYMISED,
                engine.ANONYMISED,
                '{"anonymised": true}',
                '{"anonymised": true}',
                '{"anonymised": true}',
                order.pk,
            ],
        ),
        (f"UPDATE orders_vendororder SET vendor_snapshot = {DROP_CONTACT} WHERE id = %s", [sub.pk]),  # noqa: S608 (constant expression, id bound)
    )
    sub.refresh_from_db()
    assert "contact_email" not in sub.vendor_snapshot


# --- the trigger enforces the gates itself (raw SQL) --------------------------------------------


def scrub_sql(order: Order, mode: str, assignment: str, *params: Any) -> None:
    run_sql(
        ("SELECT set_config('mpmv.order_scrub', %s, true)", [mode]),
        (f"UPDATE orders_order SET {assignment} WHERE id = %s", [*params, order.pk]),  # noqa: S608 (column assignment written in the test, values bound)
    )


def test_raw_anonymise_on_a_young_order_fails() -> None:
    order = place()
    with pytest.raises(IntegrityError):
        scrub_sql(order, "anonymise", "email = %s", engine.ANONYMISED_EMAIL)


def test_raw_anonymise_with_a_wrong_placeholder_fails_even_on_an_old_order() -> None:
    order = place(created=OLD)
    with pytest.raises(IntegrityError):
        scrub_sql(order, "anonymise", "email = %s", "someone@example.com")
    with pytest.raises(IntegrityError):
        scrub_sql(order, "anonymise", "customer_name = %s", "Fake Name")
    with pytest.raises(IntegrityError):
        scrub_sql(order, "anonymise", "billing_address = %s::jsonb", '{"city": "Roma"}')


def test_raw_anonymise_with_the_right_placeholders_works_on_an_old_order() -> None:
    order = place(created=OLD)
    scrub_sql(
        order,
        "anonymise",
        "email = %s, customer_name = %s, customer_vat_number = %s, customer_tax_id = %s,"
        " billing_address = %s::jsonb, shipping_address = %s::jsonb, vat_validation = %s::jsonb,"
        " privacy_status = 'anonymized', anonymised_at = now()",
        engine.ANONYMISED_EMAIL,
        engine.ANONYMISED,
        engine.ANONYMISED,
        engine.ANONYMISED,
        '{"anonymised": true}',
        '{"anonymised": true}',
        '{"anonymised": true}',
    )
    order.refresh_from_db()
    assert order.email == engine.ANONYMISED_EMAIL


def test_raw_restrict_on_a_young_order_fails_and_on_an_old_one_works() -> None:
    young = place()
    with pytest.raises(IntegrityError):
        scrub_sql(
            young, "restrict", "privacy_status = 'restricted_tax_only', restricted_at = now()"
        )
    old = place(created=MID)
    scrub_sql(old, "restrict", "privacy_status = 'restricted_tax_only', restricted_at = now()")
    old.refresh_from_db()
    assert old.restricted_at is not None


# --- MIG.4: a legacy order keeps its original date ----------------------------------------------


def test_a_legacy_order_keeps_its_original_created_at() -> None:
    original = dt.datetime(2014, 5, 6, 9, 0, tzinfo=dt.UTC)
    order = place(state="closed", legacy_wp_order_id=777, placed_at=original)
    assert Order.objects.get(pk=order.pk).created_at == original
    # and its retention clock runs from it: year 10 ended on 31 Dec 2024
    services.anonymise_order(order, ctx=CTX)


def test_a_non_legacy_order_cannot_choose_its_date() -> None:
    with pytest.raises(ValueError, match="legacy"):
        place(placed_at=dt.datetime(2019, 5, 6, tzinfo=dt.UTC))


def test_the_save_guard_and_the_trigger_ignore_a_chosen_date_for_a_new_order() -> None:
    old = dt.datetime(2019, 5, 6, tzinfo=dt.UTC)
    order = OrderFactory.build(created_at=old)
    order.save()
    assert Order.objects.get(pk=order.pk).created_at > ago(minutes=5)
    kwargs = {"number": "2998-000201", "email": "a@example.com", "billing_country": "IT",
              "shipping_country": "IT", "goods_net": 0, "shipping_net": 0, "tax_total": 0,
              "grand_total": 0}  # fmt: skip
    Order.objects.bulk_create([Order(**kwargs, created_at=old)])
    assert Order.objects.get(number="2998-000201").created_at > ago(minutes=5)
    Order.objects.bulk_create(
        [Order(**{**kwargs, "number": "2998-000202"}, legacy_wp_order_id=8, created_at=old)]
    )
    assert Order.objects.get(number="2998-000202").created_at == old


def test_the_legacy_id_cannot_be_set_or_changed_after_insert() -> None:
    order = OrderFactory.create()
    with pytest.raises(IntegrityError):
        run_sql(("UPDATE orders_order SET legacy_wp_order_id = 777 WHERE id = %s", [order.pk]))
    legacy = place(state="closed", legacy_wp_order_id=778)
    with pytest.raises(IntegrityError):
        run_sql(("UPDATE orders_order SET legacy_wp_order_id = NULL WHERE id = %s", [legacy.pk]))


# --- D-30: tax_retention_until, privacy_status, unpaid orders, VIES name -----------------------


def test_tax_retention_until_is_31_december_of_year_ten_in_rome_and_immutable() -> None:
    order = place()
    year = timezone.now().astimezone(zoneinfo.ZoneInfo("Europe/Rome")).year
    assert order.tax_retention_until == dt.date(year + 10, 12, 31)
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.objects.filter(pk=order.pk).update(tax_retention_until=dt.date(2030, 1, 1))


def test_a_legacy_order_counts_the_retention_from_its_original_date() -> None:
    order = place(
        state="closed", legacy_wp_order_id=900, placed_at=dt.datetime(2014, 5, 6, tzinfo=dt.UTC)
    )
    assert order.tax_retention_until == dt.date(2024, 12, 31)
    # a new year in Rome: 23:30 UTC on 31 Dec belongs to the next year
    late = place(
        state="closed",
        legacy_wp_order_id=901,
        placed_at=dt.datetime(2014, 12, 31, 23, 30, tzinfo=dt.UTC),
    )
    assert late.tax_retention_until == dt.date(2025, 12, 31)


# --- CMP.12: the retention year is the year of the latest tax date ----------------------------


def test_an_order_created_on_30_december_and_paid_on_2_january_counts_from_the_payment() -> None:
    order = place(
        state="closed",
        legacy_wp_order_id=902,
        placed_at=dt.datetime(2026, 12, 30, 10, 0, tzinfo=dt.UTC),
        paid_at=dt.datetime(2027, 1, 2, 10, 0, tzinfo=dt.UTC),
    )
    assert order.tax_retention_until == dt.date(2037, 12, 31)

    order.tax_retention_until = dt.date(2036, 12, 31)  # a copy read before v1 was written
    order.save()  # is never written back
    order.refresh_from_db()

    assert order.tax_retention_until == dt.date(2037, 12, 31)


def test_a_paid_order_in_the_same_year_keeps_the_end_of_year_ten() -> None:
    order = place(state="closed", legacy_wp_order_id=904, placed_at=PLACED, paid_at=PLACED)
    assert order.tax_retention_until == dt.date(2037, 12, 31)


def amend(order: Order, *, on: dt.date) -> None:
    """v2 of the order's package with one more unit taxed on `on` (an amendment's tax date)."""
    sub = order.vendor_orders.get()
    v1 = sub.versions.get(number=1)
    snapshot = am.VersionSnapshot.from_json(v1.snapshot)
    [line] = snapshot.lines
    extra = replace(line.portions[0], tax_on=on)
    after = replace(snapshot, lines=(replace(line, quantity=2, portions=(*line.portions, extra)),))
    versions.create_next_version(
        sub,
        after,
        number=v1.number + 1,
        amendment=OrderAmendmentFactory.create(vendor_order=sub, from_version=v1),
        shipping_address=None,
    )


def test_an_amendment_taxed_in_a_later_year_moves_the_retention_on() -> None:
    order = place(state="closed", legacy_wp_order_id=905, placed_at=PLACED, paid_at=PLACED)

    amend(order, on=dt.date(2028, 1, 3))

    order.refresh_from_db()
    assert order.tax_retention_until == dt.date(2038, 12, 31)


def test_an_amendment_in_the_same_year_never_shortens_the_retention() -> None:
    order = place(
        state="closed",
        legacy_wp_order_id=906,
        placed_at=dt.datetime(2026, 12, 30, 10, 0, tzinfo=dt.UTC),
        paid_at=dt.datetime(2027, 1, 2, 10, 0, tzinfo=dt.UTC),
    )

    amend(order, on=dt.date(2027, 1, 5))

    order.refresh_from_db()
    assert order.tax_retention_until == dt.date(2037, 12, 31)


def test_the_retention_date_cannot_be_moved_on_by_hand() -> None:
    order = place()
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.objects.filter(pk=order.pk).update(tax_retention_until=dt.date(2099, 12, 31))


SET_FLAG: tuple[tuple[str, list[Any]], ...] = (
    ("SET LOCAL mpmv.retention_extend = 'version'", []),
    ("SELECT set_config('mpmv.retention_extend', 'version', true)", []),
)


@pytest.mark.parametrize("set_flag", SET_FLAG, ids=["set-local", "set-config"])
def test_a_session_setting_the_extension_flag_itself_cannot_extend_the_retention(
    set_flag: tuple[str, list[Any]],
) -> None:
    """Over-retention: only the version trigger may move the date on, never a client that sets
    the trigger's flag itself (the guard also needs to run inside another trigger)."""
    order = place()
    update = (
        "UPDATE orders_order SET tax_retention_until = '2099-12-31' WHERE id = %s",
        [order.pk],
    )
    with pytest.raises(IntegrityError, match="later tax year"):
        run_sql(set_flag, update)
    order.refresh_from_db()
    assert order.tax_retention_until < dt.date(2099, 12, 31)


def test_a_session_with_the_extension_flag_cannot_shorten_the_retention_either() -> None:
    order = place()
    shorter = order.tax_retention_until.replace(year=order.tax_retention_until.year - 1)
    with pytest.raises(IntegrityError, match="later tax year"):
        run_sql(
            SET_FLAG[0],
            ("UPDATE orders_order SET tax_retention_until = %s WHERE id = %s", [shorter, order.pk]),
        )


def latest_tax_on(snapshot: object) -> dt.date:
    """The database's own reading of a version snapshot (`orders_latest_tax_on`)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT orders_latest_tax_on(%s::jsonb)", [json.dumps(snapshot)])
        row = cursor.fetchone()
    assert row is not None
    value: dt.date = row[0]
    return value


def test_a_live_checkout_paid_in_a_later_year_counts_the_retention_from_the_payment() -> None:
    """The live path: a checkout created last year (backdated) and paid now gets v1 taxed today
    (`_write_version_one`), and the version trigger moves the date to this year + 10."""
    rome = zoneinfo.ZoneInfo("Europe/Rome")
    this_year = timezone.now().astimezone(rome).year
    order = place(created=dt.datetime(this_year - 1, 12, 30, 10, 0, tzinfo=dt.UTC))
    assert order.legacy_wp_order_id is None
    assert order.tax_retention_until == dt.date(this_year + 9, 12, 31)

    services.transition_order(order, "awaiting_payment", ctx=CTX)
    services.transition_order(order, "paid", ctx=CTX)

    order.refresh_from_db()
    assert order.paid_at is not None
    v1 = order.vendor_orders.get().versions.get(number=1)
    assert latest_tax_on(v1.snapshot) == order.paid_at.astimezone(rome).date()
    assert order.tax_retention_until == dt.date(this_year + 10, 12, 31)


def test_a_payment_at_2330_utc_on_31_december_is_taxed_and_retained_in_the_next_year() -> None:
    """A live order paid at 23:30 UTC on 31 December 2027 is paid on 1 January 2028 in the
    business time zone: v1 is taxed then, and the retention ends on 31 December 2038, a year after
    the order's own year (2027 in Rome too). The database stamps `paid_at` at `now()`, so the test
    sets it without the triggers and then runs the live v1 step of the payment."""
    order = place(created=dt.datetime(2027, 12, 31, 20, 0, tzinfo=dt.UTC))
    assert order.tax_retention_until == dt.date(2037, 12, 31)
    paid_at = dt.datetime(2027, 12, 31, 23, 30, tzinfo=dt.UTC)
    with transaction.atomic():
        with unchecked():
            Order.objects.filter(pk=order.pk).update(state="paid", paid_at=paid_at)
        services._write_version_one(order, ChangeSet())

    order.refresh_from_db()
    sub = order.vendor_orders.get()
    assert versions.tax_date(sub) == dt.date(2028, 1, 1)
    assert latest_tax_on(sub.versions.get(number=1).snapshot) == dt.date(2028, 1, 1)
    assert order.tax_retention_until == dt.date(2038, 12, 31)


def test_a_new_order_starts_active() -> None:
    assert place().privacy_status == "active"


def test_privacy_status_moves_forward_only() -> None:
    order = place(created=OLD)
    services.restrict_order(order, ctx=CTX)
    order.refresh_from_db()
    assert order.privacy_status == "restricted_tax_only"
    for back in ("active",):
        with pytest.raises(IntegrityError), transaction.atomic():
            Order.objects.filter(pk=order.pk).update(privacy_status=back)
    services.anonymise_order(order, ctx=CTX)
    order.refresh_from_db()
    assert order.privacy_status == "anonymized"
    for back in ("active", "restricted_tax_only"):
        with pytest.raises(IntegrityError), transaction.atomic():
            Order.objects.filter(pk=order.pk).update(privacy_status=back)


def test_privacy_status_cannot_change_without_the_scrub_service() -> None:
    order = place(created=OLD)
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.objects.filter(pk=order.pk).update(privacy_status="restricted_tax_only")
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.objects.filter(pk=order.pk).update(privacy_status="anonymized")


def test_restricting_for_an_account_erasure_needs_no_waiting() -> None:
    order = place()
    with_phone(order)
    with pytest.raises(ScrubNotDue):
        services.restrict_order(order, ctx=CTX)
    services.restrict_order(order, ctx=CTX, reason="account_erasure")
    order.refresh_from_db()
    assert order.privacy_status == "restricted_tax_only"
    assert order.vendor_orders.get().carrier_contact_phone == ""
    assert order.email == "buyer@example.com"  # still in the snapshot, masked by the UI later


def cancelled_order(**kwargs: Any) -> Order:
    order = place(**kwargs)
    for state in ("awaiting_payment", "cancelled"):
        services.transition_order(order, state, ctx=CTX)
    return order


def test_a_cancelled_order_never_paid_is_anonymised_at_once() -> None:
    order = cancelled_order()
    assert order.paid_at is None
    services.anonymise_order(order, ctx=CTX)
    order.refresh_from_db()
    assert (order.privacy_status, order.email) == ("anonymized", engine.ANONYMISED_EMAIL)
    assert order.grand_total == Decimal("12.20")


def test_a_live_checkout_is_not_anonymised() -> None:
    for state in ("checkout", "awaiting_payment"):
        order = place()
        if state == "awaiting_payment":
            services.transition_order(order, state, ctx=CTX)
        with pytest.raises(ScrubNotDue):
            services.anonymise_order(order, ctx=CTX)
        with pytest.raises(IntegrityError):
            scrub_sql(
                order,
                "anonymise",
                "email = %s, privacy_status = 'anonymized'",
                engine.ANONYMISED_EMAIL,
            )


def test_an_abandoned_checkout_is_anonymised_after_the_frozen_delay() -> None:
    order = place(created=ago(days=engine.ABANDONED_AFTER_DAYS + 1))
    services.transition_order(order, "awaiting_payment", ctx=CTX)
    services.anonymise_order(order, ctx=CTX)
    order.refresh_from_db()
    assert order.privacy_status == "anonymized"


def test_an_anonymised_order_can_never_change_state_again() -> None:
    order = place(created=ago(days=engine.ABANDONED_AFTER_DAYS + 1))
    services.transition_order(order, "awaiting_payment", ctx=CTX)
    services.anonymise_order(order, ctx=CTX)
    with pytest.raises(IntegrityError):
        services.transition_order(order, "paid", ctx=CTX)
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.objects.filter(pk=order.pk).update(state="paid")
    with pytest.raises(IntegrityError):
        run_sql(("UPDATE orders_order SET state = 'cancelled' WHERE id = %s", [order.pk]))


def test_paid_at_is_set_by_the_trigger_when_the_order_is_first_paid() -> None:
    order = place()
    assert order.paid_at is None
    for state in ("awaiting_payment", "paid"):
        services.transition_order(order, state, ctx=CTX)
    paid_at = order.paid_at
    assert paid_at is not None
    for sql in (
        "UPDATE orders_order SET paid_at = NULL WHERE id = %s",
        "UPDATE orders_order SET paid_at = now() + interval '1 day' WHERE id = %s",
    ):
        with pytest.raises(IntegrityError):
            run_sql((sql, [order.pk]))
    young = place()
    with pytest.raises(IntegrityError):
        run_sql(("UPDATE orders_order SET paid_at = now() WHERE id = %s", [young.pk]))


def test_a_new_order_cannot_choose_paid_at_but_a_legacy_one_can() -> None:
    with pytest.raises(ValueError, match="legacy"):
        place(paid_at=dt.datetime(2020, 1, 1, tzinfo=dt.UTC))
    when = dt.datetime(2024, 3, 1, tzinfo=dt.UTC)
    order = place(
        state="cancelled",
        legacy_wp_order_id=950,
        placed_at=dt.datetime(2024, 2, 1, tzinfo=dt.UTC),
        paid_at=when,
    )
    assert order.paid_at == when
    paid_legacy = place(
        state="closed", legacy_wp_order_id=951, placed_at=dt.datetime(2024, 2, 1, tzinfo=dt.UTC)
    )
    assert paid_legacy.paid_at is not None  # a paid-or-later legacy state implies it was paid


def test_a_legacy_order_paid_then_cancelled_is_not_anonymisable_before_its_date() -> None:
    order = place(
        state="cancelled",
        legacy_wp_order_id=952,
        placed_at=dt.datetime(2024, 2, 1, tzinfo=dt.UTC),
        paid_at=dt.datetime(2024, 2, 2, tzinfo=dt.UTC),
    )
    with pytest.raises(ScrubNotDue):
        services.anonymise_order(order, ctx=CTX)
    with pytest.raises(IntegrityError):
        scrub_sql(
            order, "anonymise", "email = %s, privacy_status = 'anonymized'", engine.ANONYMISED_EMAIL
        )


def test_anonymized_without_every_placeholder_is_refused() -> None:
    order = cancelled_order()
    with pytest.raises(IntegrityError):
        scrub_sql(order, "anonymise", "privacy_status = 'anonymized'")
    with pytest.raises(IntegrityError):
        scrub_sql(
            order, "anonymise", "email = %s, privacy_status = 'anonymized'", engine.ANONYMISED_EMAIL
        )


def test_a_paid_order_is_not_anonymised_early() -> None:
    order = place()
    for state in ("awaiting_payment", "paid"):
        services.transition_order(order, state, ctx=CTX)
    with pytest.raises(ScrubNotDue):
        services.anonymise_order(order, ctx=CTX)
    with pytest.raises(IntegrityError):
        scrub_sql(
            order,
            "anonymise",
            "email = %s, privacy_status = 'anonymized', anonymised_at = now()",
            engine.ANONYMISED_EMAIL,
        )


def test_raw_sql_anonymises_a_cancelled_order_but_only_to_placeholders() -> None:
    order = cancelled_order()
    with pytest.raises(IntegrityError):
        scrub_sql(order, "anonymise", "email = %s, privacy_status = 'anonymized'", "x@example.com")
    scrub_sql(
        order,
        "anonymise",
        "email = %s, customer_name = %s, customer_vat_number = %s, customer_tax_id = %s,"
        " billing_address = %s::jsonb, shipping_address = %s::jsonb, vat_validation = %s::jsonb,"
        " privacy_status = 'anonymized', anonymised_at = now()",
        engine.ANONYMISED_EMAIL,
        engine.ANONYMISED,
        engine.ANONYMISED,
        engine.ANONYMISED,
        '{"anonymised": true}',
        '{"anonymised": true}',
        '{"anonymised": true}',
    )


def test_the_vies_log_keeps_the_name_returned_by_vies() -> None:
    order = place()
    assert order.vat_validation["name"] == "ROSSI SRL"
    with pytest.raises(ValueError, match="vat_validation"):
        place(vat_validation={"consultation": "X", "at": "2027-03-15T10:00:00Z"})
    place(vat_validation={})  # no VAT number checked


def test_deleting_the_user_keeps_the_order_snapshot() -> None:
    user = UserFactory.create()
    order = place(customer=user)
    user.delete()
    order.refresh_from_db()
    assert order.customer is None
    assert order.email == "buyer@example.com"
