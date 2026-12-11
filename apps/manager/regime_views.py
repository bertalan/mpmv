"""Manager shop space: the vendor's tax regime change requests (VEN.11 slice 2).

An owner lists the shop's requests with their status, submits a new one and withdraws a pending
one. Thin adapter over `apps.tax.services.request_regime_change` and
`apps.tax.regime_requests.withdraw_regime_change`, which check the `TAX_REGIME` right again and
own every tax rule. Rows are read through `self.scoped`: another shop's request is a 404. A
request only asks; staff review it (TAX.2), so the gate is an everyday session action.
"""

import datetime as dt
import uuid
from dataclasses import replace
from typing import Any

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import gettext as _

from apps.accounts.decorators import requires_level_method
from apps.core.audit import AuditContext, audit_context
from apps.core.models import AuditLog
from apps.core.services import business_tz
from apps.tax import engine, regime_requests, services
from apps.tax.models import TaxRegimeChangeRequest
from apps.vendors.models import Vendor

from .regime_forms import RegimeRequestForm
from .views import ManagerView

SECTION = "shop.tax_regime"
LIST_URL = "manager:shop:tax_regime"
GATE_ACTION = "content_edit"  # group 1: any session, CORE.26 can tighten it (CORE.25)


class _RegimeView(ManagerView):
    section = SECTION

    def vendor(self) -> Vendor:
        if self.manager.vendor is None:
            raise Http404("No vendor selected.")
        return self.manager.vendor

    def audit(self, request: HttpRequest) -> AuditContext:
        return replace(audit_context(request), source=AuditLog.Source.VENDOR)


class RegimeRequestsView(_RegimeView):
    """The shop's requests, newest first, and the form for a new one."""

    template_name = "manager/shop/tax_regime.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        rows = list(self.scoped(TaxRegimeChangeRequest).order_by("-requested_at"))
        pending = [r for r in rows if r.status == engine.PENDING]
        context["pending"] = pending[0] if pending else None
        context["withdraw_url"] = (
            reverse("manager:shop:tax_regime_withdraw", args=[pending[0].public_id])
            if pending
            else ""
        )
        context["history"] = [r for r in rows if r.status != engine.PENDING]
        context["form_action"] = reverse(LIST_URL)
        context.setdefault("form", RegimeRequestForm())
        return context

    @requires_level_method(GATE_ACTION, shop=lambda view, request: view.manager.vendor)
    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        form = RegimeRequestForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        data = form.cleaned_data
        start: dt.date = data["effective_from"]
        row = TaxRegimeChangeRequest(
            vendor=self.vendor(),
            requested_by=request.user,  # type: ignore[misc]  # the section needs a signed-in user
            regime=data["regime"],
            exempt_reason=data["exempt_reason"],
            exempt_country=data["exempt_country"].upper(),
            oss_registered_since=data["oss_registered_since"],
            fiscal_regime=data["fiscal_regime"],
            effective_from=dt.datetime.combine(start, dt.time.min, tzinfo=business_tz()),
            note=data["note"],
            document_reference=data["document_reference"],
        )
        try:
            services.request_regime_change(row, ctx=self.audit(request))
        except ValidationError as error:
            for name, problems in error.message_dict.items():
                form.add_error(name if name in form.fields else None, problems)
            return self.render_to_response(self.get_context_data(form=form))
        except engine.PendingRequestExists:
            messages.error(
                request, _("A request is already waiting for review. Withdraw it first.")
            )
            return HttpResponseRedirect(reverse(LIST_URL))
        except engine.RegimeChangeNotAllowed:
            raise Http404("Not allowed.") from None
        messages.success(request, _("The request is sent. Our staff will review it."))
        return HttpResponseRedirect(reverse(LIST_URL))


class RegimeWithdrawView(_RegimeView):
    """GET asks for the confirmation, POST withdraws the pending request."""

    template_name = "manager/shop/tax_regime_withdraw.html"

    def regime_request(self) -> TaxRegimeChangeRequest:
        public_id: uuid.UUID = self.kwargs["public_id"]
        return get_object_or_404(self.scoped(TaxRegimeChangeRequest), public_id=public_id)

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["regime_request"] = self.regime_request()
        context["title"] = _("Withdraw a request")
        context["list_url"] = reverse(LIST_URL)
        return context

    @requires_level_method(GATE_ACTION, shop=lambda view, request: view.manager.vendor)
    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        row = self.regime_request()
        try:
            regime_requests.withdraw_regime_change(
                row,
                request.user,  # type: ignore[arg-type]  # the section needs a signed-in user
                ctx=self.audit(request),
            )
        except engine.RequestNotPending:
            messages.error(request, _("This request was already reviewed: it cannot be withdrawn."))
        except engine.RegimeChangeNotAllowed:
            raise Http404("Not allowed.") from None
        else:
            messages.success(request, _("The request is withdrawn."))
        return HttpResponseRedirect(reverse(LIST_URL))
