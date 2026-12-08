"""CMP.12 2a: the supplier contact frozen in `vendor_snapshot`, and its end after retention.

Since CMP.12 2a the vendor order's `vendor_snapshot` also holds the vendor's registered office and
contact e-mail of the order day: the supplier's postal and electronic address in the records of
facilitated supplies (Reg. 282/2011 art. 54c(2)). For a sole proprietor they are personal data,
needed only for the tax retention (spec 11, "Retention per data type"). So:

- The help text names the new contents (never the tax code or the IBAN).
- `orders_vendororder_guard` keeps `vendor_snapshot` immutable with one narrow exception: the
  anonymisation scrub (`mpmv.order_scrub` = 'anonymise', set by `apps.orders.services` only) of a
  vendor order whose order is already anonymised (the order guard lets that happen only after
  `tax_retention_until`, or at once for an order never paid) may drop exactly the
  `registered_office` and `contact_email` keys. Any other change, and that one outside the scrub
  or on an order that is not anonymised, is refused; the comparisons are `IS DISTINCT FROM`, so a
  NULL setting or status fails closed.
- The guard runs with `search_path = pg_catalog, public` and reads `public.orders_order`.

The guard is a text transform of the 0005 function (no later migration changed it), so it fails
loudly if that function changes shape. Reverse restores the 0005 guard; dropped keys stay dropped.
"""

import importlib
import re

from django.db import migrations, models

_fiscal = importlib.import_module("apps.orders.migrations.0005_fiscal_guards")

_IMMUTABLE = "       OR NEW.vendor_snapshot IS DISTINCT FROM OLD.vendor_snapshot\n"
_STATE_BLOCK = "    IF NEW.state IS DISTINCT FROM OLD.state AND (OLD.state, NEW.state) NOT IN ("
_CONTACT_BLOCK = """\
    -- CMP.12: the anonymisation scrub of an anonymised order drops the supplier's registered
    -- office and contact e-mail, and nothing else; the snapshot is otherwise immutable.
    IF NEW.vendor_snapshot IS DISTINCT FROM OLD.vendor_snapshot
       AND (current_setting('mpmv.order_scrub', true) IS DISTINCT FROM 'anonymise'
            OR (SELECT o.privacy_status FROM public.orders_order o WHERE o.id = NEW.order_id)
               IS DISTINCT FROM 'anonymized'
            OR NEW.vendor_snapshot IS DISTINCT FROM
               (OLD.vendor_snapshot - 'registered_office' - 'contact_email')) THEN
        RAISE EXCEPTION 'orders_vendororder: vendor_snapshot is immutable'
            USING ERRCODE = 'check_violation';
    END IF;
"""


def _guard_0005() -> str:
    match = re.search(
        r"CREATE OR REPLACE FUNCTION orders_vendororder_guard\(\).*?\$\$ LANGUAGE plpgsql;",
        _fiscal.FORWARD,
        re.S,
    )
    if match is None:
        raise RuntimeError("orders_vendororder_guard not found in 0005")
    return match.group(0)


_LANGUAGE = "$$ LANGUAGE plpgsql;"
_PINNED = "$$ LANGUAGE plpgsql SET search_path = pg_catalog, public;"


def with_contact_scrub(guard: str) -> str:
    """The vendor order guard with the exception above and a fixed `search_path` (as orders
    0028). Fails loudly on a changed shape."""
    for snippet in (_IMMUTABLE, _STATE_BLOCK, _LANGUAGE):
        if guard.count(snippet) != 1:
            raise RuntimeError(f"vendor order guard: expected one {snippet.strip()!r}")
    return (
        guard.replace(_IMMUTABLE, "")
        .replace(_STATE_BLOCK, _CONTACT_BLOCK + _STATE_BLOCK)
        .replace(_LANGUAGE, _PINNED)
    )


class Migration(migrations.Migration):
    dependencies = [("orders", "0028_cmp12_retention_from_tax_date")]

    operations = [
        migrations.AlterField(
            model_name="vendororder",
            name="vendor_snapshot",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text=(
                    "The vendor when ordered: display and legal name, VAT number, country, "
                    "registered office and contact e-mail (CMP.12), never the tax code or IBAN. "
                    "Immutable; anonymisation drops the office and e-mail."
                ),
            ),
        ),
        migrations.RunSQL(with_contact_scrub(_guard_0005()), reverse_sql=_guard_0005()),
    ]
