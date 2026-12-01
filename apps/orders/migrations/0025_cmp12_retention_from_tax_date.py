"""CMP.12: the retention date counts from the year of the latest tax date, not of the order.

Spec 11 "Retention per data type": the records of facilitated supplies are kept 10 years from the
end of the year of the transaction. An order created on 30 December and paid on 2 January has its
tax date (`tax_on` of v1: the payment day in the business time zone) in the next year, and so has
an amendment portion dated in a later year; counting from `created_at` would anonymise them a year
early. So:

- `orders_vendororderversion_retention` (AFTER INSERT on a version) moves the order's
  `tax_retention_until` to 31 December of (the year of the latest `tax_on` in the version's
  snapshot + 10) when that is later. v1 is written when the payment succeeds, so the payment
  year rules; an amendment's later tax date rules from its version on.
- The order guard keeps the INSERT value (from `created_at`, the floor) and lets the date move
  only later, and only from that trigger: `mpmv.retention_extend` is set for its own UPDATE, and
  the guard also needs `pg_trigger_depth() > 1` (it runs inside another trigger), so a client
  that sets the flag itself cannot extend the date (over-retention). A shorter date is refused.
- The existing orders are moved forward from their versions, with the guard disabled for that
  one UPDATE (a migration statement is not inside a trigger), never to an earlier date.
- The new and rewritten functions run with `search_path = pg_catalog, public` and read
  schema-qualified tables, like ORD.41's `business_time_zone_at`.

The tax dates are business-zone dates already (`versions.tax_date`), so no time zone is read here
and ORD.41's rewrite of the zone expressions (#1133, `_reading_the_operator`) applies on top:
`with_retention_from_tax_date` is a text transform that commutes with it. `_guard_before()` is
the guard this migration starts from; forward installs the transform of it and reverse restores
it exactly, so neither direction drops the other migration's rewrite. Whichever of the two lands
second takes the next number, depends on the other, and composes (PR #1225 body, "Merge order"):
if this one is second, `_guard_before()` becomes ORD.41's `_reading_the_operator(_guard_0010())`.
Reverse drops the version trigger and restores `_guard_before()`; moved dates stay (only later).
"""

import importlib

from django.db import migrations, models

_previous = importlib.import_module("apps.orders.migrations.0010_paid_at_guards")

_IMMUTABLE = "       OR NEW.tax_retention_until IS DISTINCT FROM OLD.tax_retention_until\n"
_PAID_AT_BLOCK = "    -- paid_at: set here when the order first becomes paid; never changes afterwards.\n"
_RETENTION_BLOCK = """\
    -- CMP.12: the retention date moves only later, and only from the version trigger (the year
    -- of a later tax date; see orders_vendororderversion_retention): the flag it sets AND a
    -- nested trigger, so a client setting the flag itself is refused.
    IF NEW.tax_retention_until IS DISTINCT FROM OLD.tax_retention_until
       AND (NEW.tax_retention_until IS NULL
            OR NEW.tax_retention_until < OLD.tax_retention_until
            OR COALESCE(current_setting('mpmv.retention_extend', true), '') <> 'version'
            OR pg_trigger_depth() < 2) THEN
        RAISE EXCEPTION 'orders_order: tax_retention_until moves only to a later tax year'
            USING ERRCODE = 'check_violation';
    END IF;

"""


_LANGUAGE = "$$ LANGUAGE plpgsql;"
_PINNED = "$$ LANGUAGE plpgsql SET search_path = pg_catalog, public;"


def with_retention_from_tax_date(guard: str) -> str:
    """The order guard with the retention rule above in place of `tax_retention_until` among the
    immutable columns, and a fixed `search_path`. Fails loudly when the guard it is given has
    changed shape. It touches no time-zone expression, so it commutes with ORD.41's rewrite."""
    for snippet in (_IMMUTABLE, _PAID_AT_BLOCK, _LANGUAGE):
        if guard.count(snippet) != 1:
            raise RuntimeError(f"order guard: expected one {snippet.strip()!r}")
    return (
        guard.replace(_IMMUTABLE, "")
        .replace(_PAID_AT_BLOCK, _RETENTION_BLOCK + _PAID_AT_BLOCK)
        .replace(_LANGUAGE, _PINNED)
    )


def _guard_0010() -> str:
    return str(_previous.FUNCTION).replace("__ARROWS__", str(_previous._arrows))


def _guard_before() -> str:
    """The order guard as the previous migration leaves it: forward transforms it, reverse
    restores it. Today the 0010 text; once ORD.41 (#1133) is merged first, its
    `_reading_the_operator(_guard_0010())` (see the module docstring)."""
    return _guard_0010()


VERSION_TRIGGER = """
CREATE FUNCTION orders_latest_tax_on(snapshot jsonb) RETURNS date
LANGUAGE sql STABLE SET search_path = pg_catalog, public AS $$
    SELECT max((tax_on #>> '{}')::date) FROM (
        SELECT jsonb_path_query(snapshot, 'lax $.lines[*].portions[*].tax_on') AS tax_on
        UNION ALL
        SELECT jsonb_path_query(snapshot, 'lax $.shipping.portions[*].tax_on')
    ) AS dates;
$$;

CREATE FUNCTION orders_vendororderversion_retention() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
DECLARE
    latest date := public.orders_latest_tax_on(NEW.snapshot);
    until date;
BEGIN
    IF latest IS NULL THEN
        RETURN NULL;
    END IF;
    until := make_date(EXTRACT(year FROM latest)::int + 10, 12, 31);
    PERFORM set_config('mpmv.retention_extend', 'version', true);
    UPDATE public.orders_order o SET tax_retention_until = until
      FROM public.orders_vendororder v
     WHERE v.id = NEW.vendor_order_id AND o.id = v.order_id AND o.tax_retention_until < until;
    PERFORM set_config('mpmv.retention_extend', '', true);
    RETURN NULL;
END;
$$;

CREATE TRIGGER orders_vendororderversion_retention
    AFTER INSERT ON orders_vendororderversion
    FOR EACH ROW EXECUTE FUNCTION orders_vendororderversion_retention();
"""

# A migration statement runs outside any trigger, so the guard (which lets the date move only
# from inside the version trigger) is disabled for this one UPDATE; `<` never shortens a date.
# The UPDATE queues the deferred order checks, which must run (as in 0010) before the guard can be
# enabled again: PostgreSQL refuses ALTER TABLE on a table with pending trigger events.
BACKFILL = """
ALTER TABLE orders_order DISABLE TRIGGER orders_order_guard;
UPDATE orders_order o SET tax_retention_until = latest.until
  FROM (
    SELECT v.order_id,
           make_date(EXTRACT(year FROM max(orders_latest_tax_on(ver.snapshot)))::int + 10, 12, 31)
               AS until
      FROM orders_vendororderversion ver
      JOIN orders_vendororder v ON v.id = ver.vendor_order_id
     GROUP BY v.order_id
  ) AS latest
 WHERE o.id = latest.order_id AND o.tax_retention_until < latest.until;
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE orders_order ENABLE TRIGGER orders_order_guard;
"""

BACKWARD = """
DROP TRIGGER IF EXISTS orders_vendororderversion_retention ON orders_vendororderversion;
DROP FUNCTION IF EXISTS orders_vendororderversion_retention();
DROP FUNCTION IF EXISTS orders_latest_tax_on(jsonb);
"""


class Migration(migrations.Migration):
    dependencies = [("orders", "0024_ven20_expected_dispatch_on")]

    operations = [
        migrations.AlterField(
            model_name="order",
            name="tax_retention_until",
            field=models.DateField(
                editable=False,
                help_text=(
                    "31 December of the year of the latest tax date + 10 (the order year until it "
                    "is paid), in the business time zone; set by the database, moves only later "
                    "(CMP.12)."
                ),
            ),
        ),
        migrations.RunSQL(
            with_retention_from_tax_date(_guard_before()) + VERSION_TRIGGER + BACKFILL,
            reverse_sql=BACKWARD + _guard_before(),
        )
    ]
