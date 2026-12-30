"""Manager platform space: staff download the VAT records of facilitated supplies (CMP.12 2/2).

Finance and the platform owner (row `platform.tax_reports`, spec 02) pick a vendor and a period
and get the CSV that `compliance.supply_records` builds from the order snapshots (art. 242a VAT
directive, art. 54c(2) Reg. 282/2011). Nothing is recomputed here. The download is the sensitive
`export` action (CORE.25 group 2): a passkey once, or an open window. The service audits each
export with the actor, the vendor and the period (counts only, never the contents).

Every vendor is listed, a closed one too: the records are kept 10 years after the shop is gone.
"""

import datetime as dt
from dataclasses import replace
from typing import Any, Final

from django import forms
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.decorators import requires_level_method
from apps.compliance import supply_records
from apps.compliance import supply_records_engine as engine
from apps.core.audit import audit_context
from apps.core.models import AuditLog
from apps.core.services import business_tz
from apps.vendors.models import Vendor

from .views import ManagerView

SECTION: Final = "platform.tax_reports"  # a row of roles.MATRIX
# Days outside this range are refused by the form: they would overflow the period arithmetic.
EARLIEST: Final = dt.date(2000, 1, 1)
MAX_DAYS_AHEAD: Final = 366


class _VendorChoice(forms.ModelChoiceField):  # type: ignore[type-arg]
    def label_from_instance(self, obj: Vendor) -> str:
        return str(obj.display_name)


class SupplyRecordsForm(forms.Form):
    """The vendor (by public id) and the inclusive period, both days required."""

    vendor = _VendorChoice(
        queryset=Vendor.objects.none(), to_field_name="public_id", label=_("Vendor")
    )
    first = forms.DateField(label=_("First day"))
    last = forms.DateField(label=_("Last day"))

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["vendor"].queryset = _vendors()  # type: ignore[attr-defined]

    def clean(self) -> dict[str, Any] | None:
        data = super().clean()
        latest = timezone.localdate(timezone=business_tz()) + dt.timedelta(days=MAX_DAYS_AHEAD)
        for name in ("first", "last"):
            day = (data or {}).get(name)
            if isinstance(day, dt.date) and not EARLIEST <= day <= latest:
                self.add_error(name, _("Enter a day between 2000 and next year."))
        first, last = (data or {}).get("first"), (data or {}).get("last")
        if isinstance(first, dt.date) and isinstance(last, dt.date) and last < first:
            self.add_error("last", _("The last day cannot be before the first day."))
        return data


def _vendors() -> QuerySet[Vendor]:
    return Vendor.objects.order_by("display_name", "id")


class SupplyRecordsView(ManagerView):
    section = SECTION
    template_name = "manager/platform/supply_records.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.setdefault("form", SupplyRecordsForm())
        return context

    # Group 2 (CORE.25, spec 02: CSV exports are sensitive); a read, so Finance and the owner
    # (read cell) both download.
    @requires_level_method("export")
    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        form = SupplyRecordsForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        vendor: Vendor = form.cleaned_data["vendor"]
        first, last = form.cleaned_data["first"], form.cleaned_data["last"]
        rows = supply_records.export_supply_records(
            vendor, first, last, ctx=replace(audit_context(request), source=AuditLog.Source.ADMIN)
        )
        response = HttpResponse(engine.to_csv(rows), content_type="text/csv; charset=utf-8")
        name = f"supply-records-{vendor.public_id}-{first.isoformat()}_{last.isoformat()}.csv"
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
