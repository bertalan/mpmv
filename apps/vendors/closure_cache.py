"""Cache generation of a vendor's closure notice (VEN.20), the pattern of `cms.snippet_cache`.

A page or fragment cache that shows the vendor's notice (SEO.6's anonymous page cache: the
storefront, the product pages and the cart of the vendor) puts `generation(vendor_id)` in its key,
or `vendor.closure_generation` when it has the vendor row already. The notice also changes with
the calendar, so such a cache must expire no later than the notice's first or last day (spec 04):
that part belongs to the page cache itself.

The number is a column of the vendor (ARC.40), bumped with `F() + 1` in the closure change's own
transaction: every process reads the same number, a rolled-back change leaves it alone, and no
reader sees the new number before the closure itself is committed.
"""

from django.db.models import F

from .models import Vendor


def generation(vendor_id: int) -> int:
    rows = Vendor.objects.filter(pk=vendor_id).values_list("closure_generation", flat=True)
    return rows.first() or 0


def drop_closure_cache(vendor_id: int) -> None:
    """Start a new generation for the vendor, in the caller's transaction."""
    Vendor.objects.filter(pk=vendor_id).update(closure_generation=F("closure_generation") + 1)
