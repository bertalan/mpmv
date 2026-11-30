"""Manager shop space: the owner changes the shop address (VEN.37).

A thin adapter over `vendors.services.change_vendor_slug`. A GET with `?slug=` is a dry-run
preview (the old and the new URL, or the service's refusal); nothing is stored. The change is a
POST and the group 2 session action `vendor_slug_change` (CORE.25): the old address keeps
answering a 301, so a mistaken change is public at once.
"""

from dataclasses import replace
from typing import Any

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import get_language
from django.utils.translation import gettext as _

from apps.accounts.decorators import requires_level_method
from apps.accounts.models import User
from apps.catalog import slugs
from apps.core.audit import audit_context
from apps.core.models import AuditLog
from apps.vendors import services
from apps.vendors.models import Vendor

from .forms import ShopSlugForm
from .views import ManagerView

SECTION = "shop.slug"


def _shop_path(slug: str) -> str:
    language = get_language() or settings.LANGUAGE_CODE
    return slugs.vendor_path(language, slug, default_language=settings.LANGUAGE_CODE)


class ShopSlugView(ManagerView):
    section = SECTION
    template_name = "manager/shop/shop_slug.html"

    def _vendor(self) -> Vendor:
        vendor = self.manager.vendor
        if vendor is None:
            raise Http404("No vendor selected.")
        return vendor

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        vendor = self._vendor()
        context["old_url"] = _shop_path(vendor.slug)
        context.setdefault("form", ShopSlugForm())
        context.setdefault("preview_url", "")
        context.setdefault("error", "")
        return context

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        wanted = request.GET.get("slug")
        if not wanted:
            return super().get(request, *args, **kwargs)
        form = ShopSlugForm({"slug": wanted})
        preview_url, error = "", ""
        if form.is_valid():
            try:  # dry run: validates and stores nothing
                changes = services.change_vendor_slug(
                    self._vendor(),
                    form.cleaned_data["slug"],
                    ctx=audit_context(request),
                    dry_run=True,
                )
            except ValidationError as refusal:
                error = "; ".join(refusal.messages)
            else:
                if changes.is_empty:
                    error = _("That is already the address of your shop.")
                else:
                    preview_url = _shop_path(form.cleaned_data["slug"])
        else:
            error = "; ".join(str(m) for errors in form.errors.values() for m in errors)
        return self.render_to_response(
            self.get_context_data(form=form, preview_url=preview_url, error=error)
        )

    # Group 2 (CORE.25); the shop owner confirms it, once or in a window (D-32 amendment).
    @requires_level_method("vendor_slug_change", shop=lambda view, request: view.manager.vendor)
    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        vendor, actor = self._vendor(), self.manager.user
        if not isinstance(actor, User):
            raise Http404("No vendor selected.")
        form = ShopSlugForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        ctx = replace(audit_context(request), source=AuditLog.Source.VENDOR)
        try:
            services.change_vendor_slug(vendor, form.cleaned_data["slug"], ctx=ctx)
        except ValidationError as refusal:
            form.add_error("slug", refusal.messages)
            return self.render_to_response(self.get_context_data(form=form))
        except PermissionDenied:
            return self.render_to_response(self.get_context_data(form=form), status=403)
        messages.success(request, _("The address of your shop is changed."))
        return HttpResponseRedirect(reverse("manager:shop:shop_slug"))
