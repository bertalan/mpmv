"""ORD.2: the order guard migrations reverse cleanly, leaving working triggers. ORD.29: the
split-shipping migration keeps an existing order exactly. CMP.12: the retention migration
backfills from the tax dates and its reverse restores the guard it found."""

import datetime as dt
import importlib
import re
from decimal import Decimal

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader

from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.orders import services
from apps.orders.services import LineInput, VendorOrderInput
from apps.vendors.tests.factories import VendorFactory

SPLIT_SHIPPING = "0021_ord29_split_shipping_vat"
BEFORE_SPLIT = "0020_ord20_order_events"
# The leaf this test was last checked against: ORD.32 (0022) only adds the staff draft tables,
# which `create_order` never writes, so creating an order at 0020 still works. 0023 only changes
# the state labels (I18N.10 follow-up): no column. 0024 (VEN.20) adds a nullable date that the
# current model writes, so the test lends the 0020 table that column while it creates the order.
# 0028 (CMP.12, renumbered from 0025 after SHP.9 took 0027) replaces the order guard and adds a
# version trigger: no column. 0029 (ORD.41) only replaces the guard function again: no column.
# 0030 (CMP.12 2a, renumbered from 0029 after ORD.41 took it) changes a help text and the vendor
# order guard (the anonymisation scrub may drop the supplier contact from `vendor_snapshot`):
# no column. 0031 (SHP.9 2/4) adds a nullable column to the quote link table only; 0032 (SHP.9
# 3/4) adds `offer`, a column with a default on the same table.
CHECKED_LEAF = "0032_shp9_quote_offer"
# The orders migrations that rewrite `orders_order_guard`, found by name so that neither test
# below needs an edit whichever number each gets (CMP.12 #1225 and ORD.41 #1133 both started as
# 0025), and the clause each one must leave in the guard while it is applied.
RETENTION = "cmp12_retention_from_tax_date"
GUARD_CLAUSES = {
    RETENTION: "pg_trigger_depth() < 2",
    "ord41_trigger_time_zone": "business_time_zone_at(",
}
LATER_COLUMN = "expected_dispatch_on"
TOTALS = (
    "SELECT goods_net, shipping_net, tax_total, gross_total, shipping_tax_rate,"
    " shipping_tax_amount, shipping_tax_reason FROM orders_vendororder ORDER BY id"
)
COMMISSION = {
    "rule_id": "default",
    "version": 1,
    "percent": "10.00",
    "base": "goods",
    "fee_percent": "0",
    "fee_fixed": "0",
    "fee_base": "gross",
}


def _orders_leaf() -> str:
    leaves = MigrationLoader(connection).graph.leaf_nodes("orders")
    assert len(leaves) == 1, f"orders has several migration leaves: {leaves}"
    return str(leaves[0][1])


def migrate(target: str) -> None:
    executor = MigrationExecutor(connection)
    executor.migrate([("orders", target)])


@pytest.mark.django_db(transaction=True)
def test_migrating_back_to_0003_leaves_working_guards_and_forward_again_works() -> None:
    latest = _orders_leaf()
    try:
        migrate("0003_database_guards")
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO orders_order (public_id, created_at, updated_at, number, email,"
                " language, billing_address, billing_country, shipping_address,"
                " shipping_country, customer_tax_status, vat_validation, state, goods_net,"
                " shipping_net, tax_total, grand_total, payment_intent_ref, transfer_group)"
                " VALUES (gen_random_uuid(), now(), now(), '2998-000301', 'a@example.com', 'en',"
                " '{}', 'IT', '{}', 'IT', 'b2c', '{}', 'checkout', 0, 0, 0, 0, '', '')"
            )
            cursor.execute("UPDATE orders_order SET state = 'awaiting_payment'")
            cursor.execute("SELECT count(*) FROM orders_order")
            assert cursor.fetchone() == (1,)
    finally:
        migrate(latest)


def _later_column(*, add: bool) -> None:
    """Add (or drop again) the column a later migration brings, on the older schema."""
    with connection.cursor() as cursor:
        if add:
            cursor.execute(f"ALTER TABLE orders_vendororder ADD COLUMN {LATER_COLUMN} date NULL")
        else:
            cursor.execute(f"ALTER TABLE orders_vendororder DROP COLUMN IF EXISTS {LATER_COLUMN}")


def _totals() -> list[tuple[object, ...]]:
    with connection.cursor() as cursor:
        cursor.execute(TOTALS)
        return list(cursor.fetchall())


@pytest.mark.django_db(transaction=True)
def test_the_split_shipping_migration_keeps_an_existing_order_exactly() -> None:
    """ORD.29: the migration only relaxes two columns and one check. An order placed before it
    keeps its single rate, its shipping VAT and its totals to the cent (no backfill: every
    existing row is single-rate)."""
    latest = _orders_leaf()
    assert latest == CHECKED_LEAF, f"update this test for the new orders leaf {latest}"
    line = LineInput(
        None,
        "SKU-1",
        "Cup",
        Decimal("50.00"),
        2,
        Decimal("22"),
        "domestic",
    )
    try:
        migrate(BEFORE_SPLIT)
        _later_column(add=True)
        order, _ = services.create_order(
            email="buyer@example.com",
            language="en",
            billing_address={},
            billing_country="IT",
            shipping_address={},
            shipping_country="IT",
            vendor_orders=[
                VendorOrderInput(
                    vendor=VendorFactory.create(),
                    lines=[line],
                    shipping_net=Decimal("9.90"),
                    shipping_tax_rate=Decimal("22"),
                    shipping_tax_reason="domestic",
                    commission_snapshot=COMMISSION,
                )
            ],
            ctx=AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM),
        )
        assert order is not None
        _later_column(add=False)
        before = _totals()
        migrate(SPLIT_SHIPPING)
        after = _totals()
        assert before == [
            (
                Decimal("100.00"),
                Decimal("9.90"),
                Decimal("24.18"),
                Decimal("134.08"),
                Decimal("22.000"),
                Decimal("2.18"),
                "domestic",
            )
        ]
        assert after == before, f"the migration changed an existing order: {before} -> {after}"
    finally:
        _later_column(add=False)
        migrate(latest)


CTX = AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM)


def _orders_chain() -> list[str]:
    """The orders migrations from the leaf back to the first, following the orders parent."""
    graph = MigrationLoader(connection).graph
    chain: list[str] = []
    node: tuple[str, str] | None = ("orders", _orders_leaf())
    while node is not None:
        chain.append(node[1])
        parents = [p.key for p in graph.node_map[node].parents if p.key[0] == "orders"]
        assert len(parents) <= 1, f"orders {node[1]} has several orders parents: {parents}"
        node = parents[0] if parents else None
    return chain


def _named(suffix: str) -> str | None:
    return next((name for name in _orders_chain() if name.endswith(suffix)), None)


def _retention() -> str:
    name = _named(RETENTION)
    assert name is not None
    return name


def _retention_parent() -> str:
    """The orders migration the retention migration starts from (0027, or ORD.41's)."""
    chain = _orders_chain()
    return chain[chain.index(_retention()) + 1]


def _guard_definition() -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_get_functiondef('orders_order_guard'::regproc)")
        row = cursor.fetchone()
    assert row is not None
    return str(row[0])


def _version_trigger_exists() -> bool:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgname = 'orders_vendororderversion_retention'"
        )
        row = cursor.fetchone()
    return bool(row == (1,))


def _legacy_order(number: int, *, placed: dt.datetime, paid: dt.datetime) -> int:
    line = LineInput(None, "SKU-1", "Cup", Decimal("10.00"), 1, Decimal("22"), "domestic")
    order, _ = services.create_order(
        email="buyer@example.com",
        language="en",
        billing_address={},
        billing_country="IT",
        shipping_address={},
        shipping_country="IT",
        vendor_orders=[
            VendorOrderInput(
                vendor=VendorFactory.create(), lines=[line], commission_snapshot=COMMISSION
            )
        ],
        state="closed",
        legacy_wp_order_id=number,
        placed_at=placed,
        paid_at=paid,
        ctx=CTX,
    )
    assert order is not None
    return int(order.pk)


def _retention_until(pk: int) -> dt.date:
    with connection.cursor() as cursor:
        cursor.execute("SELECT tax_retention_until FROM orders_order WHERE id = %s", [pk])
        row = cursor.fetchone()
    assert row is not None
    value: dt.date = row[0]
    return value


@pytest.mark.django_db(transaction=True)
def test_the_retention_migration_moves_existing_orders_to_their_latest_tax_year() -> None:
    """The backfill: an order created on 30 December 2026 and paid on 2 January 2027 before the
    migration keeps the creation year (2036) until it runs, then gets 2037. An order paid in its
    own year keeps its date, and a later date is never shortened."""
    latest = _orders_leaf()
    try:
        migrate(_retention_parent())
        assert not _version_trigger_exists()
        moved = _legacy_order(
            8101,
            placed=dt.datetime(2026, 12, 30, 10, 0, tzinfo=dt.UTC),
            paid=dt.datetime(2027, 1, 2, 10, 0, tzinfo=dt.UTC),
        )
        same_year = _legacy_order(
            8102,
            placed=dt.datetime(2027, 3, 1, 10, 0, tzinfo=dt.UTC),
            paid=dt.datetime(2027, 3, 2, 10, 0, tzinfo=dt.UTC),
        )
        later = _legacy_order(
            8103,
            placed=dt.datetime(2026, 12, 30, 10, 0, tzinfo=dt.UTC),
            paid=dt.datetime(2027, 1, 2, 10, 0, tzinfo=dt.UTC),
        )
        with connection.cursor() as cursor:  # a date already past its versions' year
            cursor.execute("ALTER TABLE orders_order DISABLE TRIGGER orders_order_guard")
            cursor.execute(
                "UPDATE orders_order SET tax_retention_until = '2040-12-31' WHERE id = %s",
                [later],
            )
            cursor.execute("ALTER TABLE orders_order ENABLE TRIGGER orders_order_guard")
        assert _retention_until(moved) == dt.date(2036, 12, 31)
        assert _retention_until(same_year) == dt.date(2037, 12, 31)

        migrate(_retention())

        assert _version_trigger_exists()
        assert _retention_until(moved) == dt.date(2037, 12, 31)
        assert _retention_until(same_year) == dt.date(2037, 12, 31)
        assert _retention_until(later) == dt.date(2040, 12, 31)
    finally:
        migrate(latest)


@pytest.mark.django_db(transaction=True)
def test_every_order_guard_rewrite_survives_every_reverse_step_in_either_merge_order() -> None:
    """CMP.12 and ORD.41 (#1133) both rewrite `orders_order_guard`; whichever lands second must
    compose, forward and reverse. Walk back from the actual leaf one migration at a time to the
    parent of the first of them, then forward again one at a time. At every step the guard holds
    each rewrite's clause exactly while that migration is applied (and the version trigger exists
    exactly while CMP.12 is), and each forward step installs exactly what the reverse of the next
    one restored. So a reverse that drops the other's clause fails here in either merge order,
    with no constant to update."""
    chain = _orders_chain()
    present = {s: n for s in GUARD_CLAUSES if (n := _named(s)) is not None}
    assert RETENTION in present
    steps = chain[: max(chain.index(n) for n in present.values()) + 2]
    seen: dict[str, str] = {}
    try:
        for i, target in enumerate(steps):
            migrate(target)
            applied = set(chain[i:])
            definition = _guard_definition()
            for suffix, name in present.items():
                assert (GUARD_CLAUSES[suffix] in definition) == (name in applied), (
                    f"at {target}: the guard and {name} disagree on {GUARD_CLAUSES[suffix]!r}"
                )
            assert _version_trigger_exists() == (present[RETENTION] in applied), target
            seen[target] = definition
        for target in reversed(steps[:-1]):
            migrate(target)
            assert _guard_definition() == seen[target], f"{target} forward != its child's reverse"
    finally:
        migrate(chain[0])


TRIGGER_ZONE = "0029_ord41_trigger_time_zone"
BEFORE_TRIGGER_ZONE = "0028_cmp12_retention_from_tax_date"


def _guard_source() -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT prosrc FROM pg_proc WHERE proname = 'orders_order_guard'")
        [(source,)] = cursor.fetchall()
    return str(source)


def _body_of_the_previous_guard() -> str:
    """The body (`prosrc`) of the guard that migration 0029 restores on reverse."""
    migration = importlib.import_module(f"apps.orders.migrations.{TRIGGER_ZONE}")
    match = re.search(r"AS \$\$(.*)\$\$ LANGUAGE", migration._guard_0028(), re.S)
    assert match is not None
    return match.group(1)


def _zone_function_exists() -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pg_proc WHERE proname = 'business_time_zone_at'")
        row = cursor.fetchone()
    return bool(row == (1,))


@pytest.mark.django_db(transaction=True)
def test_the_trigger_zone_migration_reverses_to_the_frozen_zone_and_forward_again() -> None:
    """ORD.41: back to 0028 the guard is CMP.12's function again, frozen zone included; core
    back to 0037 drops `business_time_zone_at`; forward, both read the operator."""
    latest = _orders_leaf()
    executor = MigrationExecutor(connection)
    try:
        migrate(BEFORE_TRIGGER_ZONE)
        assert _guard_source() == _body_of_the_previous_guard()
        assert "AT TIME ZONE 'Europe/Rome'" in _guard_source()
        executor.loader.build_graph()
        executor.migrate([("core", "0037_cache_generation")])
        assert not _zone_function_exists()
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
    assert latest == CHECKED_LEAF  # the leaf is no longer ORD.41 itself (CMP.12 2a follows it)
    assert _zone_function_exists()
    source = _guard_source()
    assert "AT TIME ZONE '" not in source
    assert source.count("business_time_zone_at(") == 3
