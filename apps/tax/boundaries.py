"""The next moment a tax version starts or ends (SEO.6 2b).

`TaxRate` and `VendorTaxProfile` are versioned: the gross price a visitor sees changes at
`valid_from` / `valid_to` with no write. The public page cache reads this (through the registry in
`apps.core.public_cache`) so a stored page expires no later than that moment.
"""

import datetime as dt

from django.db.models import Min, Q

from .models import TaxRate, VendorTaxProfile


def next_validity_boundary(now: dt.datetime) -> dt.datetime | None:
    """The nearest future `valid_from` or `valid_to` of a rate or a vendor tax profile, or None."""
    found: list[dt.datetime] = []
    for model in (TaxRate, VendorTaxProfile):
        row = model.objects.aggregate(
            start=Min("valid_from", filter=Q(valid_from__gt=now)),
            end=Min("valid_to", filter=Q(valid_to__gt=now)),
        )
        found.extend(value for value in (row["start"], row["end"]) if value is not None)
    return min(found) if found else None
