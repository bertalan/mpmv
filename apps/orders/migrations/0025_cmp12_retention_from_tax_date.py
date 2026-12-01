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
  only later, and only from that trigger (`mpmv.retention_extend` is set for its own UPDATE).
  A shorter date is refused as before.
- The existing orders are moved forward from their versions.

The tax dates are business-zone dates already (`versions.tax_date`), so no time zone is read here
and ORD.41's rewrite of the zone expressions applies on top: `with_retention_from_tax_date` is a
text transform of the 0010 guard that composes with it, whichever migration lands second.
Reverse drops the version trigger and restores the 0010 guard; moved dates stay (only later).
"""

import importlib

from django.db import migrations, models

_previous = importlib.import_module("apps.orders.migrations.0010_paid_at_guards")

_IMMUTABLE = "       OR NEW.tax_retention_until IS DISTINCT FROM OLD.tax_retention_until\n"
_PAID_AT_BLOCK = "    -- paid_at: set here when the order first becomes paid; never changes afterwards.\n"
_RETENTION_BLOCK = """\
    -- CMP.12: the retention date moves only later, and only from the version trigger (the year
    -- of a later tax date); see orders_vendororderversion_retention.
    IF NEW.tax_retention_until IS DISTINCT FROM OLD.tax_retention_until
       AND (NEW.tax_retention_until IS NULL
            OR NEW.tax_retention_until < OLD.tax_retention_until
            OR COALESCE(current_setting('mpmv.retention_extend', true), '') <> 'version') THEN
        RAISE EXCEPTION 'orders_order: tax_retention_until moves only to a later tax year'
            USING ERRCODE = 'check_violation';
    END IF;

"""


def with_retention_from_tax_date(guard: str) -> str:
    """The order guard with the retention rule above in place of `tax_retention_until` among the
    immutable columns. Fails loudly when the guard it is given has changed shape."""
    for snippet in (_IMMUTABLE, _PAID_AT_BLOCK):
        if guard.count(snippet) != 1:
            raise RuntimeError(f"order guard: expected one {snippet.strip()!r}")
    return guard.replace(_IMMUTABLE, "").replace(_PAID_AT_BLOCK, _RETENTION_BLOCK + _PAID_AT_BLOCK)


def _guard_0010() -> str:
    return str(_previous.FUNCTION).replace("__ARROWS__", str(_previous._arrows))


VERSION_TRIGGER = """
CREATE FUNCTION orders_latest_tax_on(snapshot jsonb) RETURNS date AS $$
    SELECT max((tax_on #>> '{}')::date) FROM (
        SELECT jsonb_path_query(snapshot, 'lax $.lines[*].portions[*].tax_on') AS tax_on
        UNION ALL
        SELECT jsonb_path_query(snapshot, 'lax $.shipping.portions[*].tax_on')
    ) AS dates;
$$ LANGUAGE sql IMMUTABLE;

CREATE FUNCTION orders_vendororderversion_retention() RETURNS trigger AS $$
DECLARE
    latest date := orders_latest_tax_on(NEW.snapshot);
    until date;
BEGIN
    IF latest IS NULL THEN
        RETURN NULL;
    END IF;
    until := make_date(EXTRACT(year FROM latest)::int + 10, 12, 31);
    PERFORM set_config('mpmv.retention_extend', 'version', true);
    UPDATE orders_order o SET tax_retention_until = until
      FROM orders_vendororder v
     WHERE v.id = NEW.vendor_order_id AND o.id = v.order_id AND o.tax_retention_until < until;
    PERFORM set_config('mpmv.retention_extend', '', true);
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER orders_vendororderversion_retention
    AFTER INSERT ON orders_vendororderversion
    FOR EACH ROW EXECUTE FUNCTION orders_vendororderversion_retention();
"""

BACKFILL = """
SELECT set_config('mpmv.retention_extend', 'version', true);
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
SELECT set_config('mpmv.retention_extend', '', true);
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
            with_retention_from_tax_date(_guard_0010()) + VERSION_TRIGGER + BACKFILL,
            reverse_sql=BACKWARD + _guard_0010(),
        )
    ]
