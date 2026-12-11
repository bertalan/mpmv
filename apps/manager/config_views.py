"""Manager: the "Configuration and tax" section of the platform space (ARC.24, spec 01 §1.3).

Section `platform.config` (CORE.18: the configuration role edits, the platform owner reads; every
other role and every vendor member gets 404). The overview shows the operator version in force,
grouped, and every version, read only. A group of settings is changed on its own page: the form,
then a dry-run preview of `apps.core.services.change_operator_settings` (the fields that differ,
the start; nothing is written), then the confirmation, which needs the `operator_config` session
level and writes a new operator version through the service (it audits before and after).

Slice 1 edits the identity and contact group. The tax position is shown read only until its own
slice; the allowed vendor countries stay with the platform owner (CMP.13).
"""

from typing import Any, Final

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.http.response import HttpResponseBase
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.accounts.decorators import requires_level_method
from apps.core import services
from apps.core.audit import audit_context
from apps.core.countries import non_eu_countries
from apps.core.models import PlatformOperator

from .config_forms import IDENTITY_FIELDS, LABELS, IdentityContactForm
from .country_names import country_label
from .fitment_views import echo, writer
from .middleware import manager_context
from .trust_edit_views import soon
from .views import ManagerView

SECTION: Final = "platform.config"  # a row of roles.MATRIX: configuration edits, owner reads

READ_ONLY_LABELS: Final = {
    "country": gettext_lazy("Country"),
    "vat_number": gettext_lazy("VAT number"),
    "tax_regime": gettext_lazy("VAT regime"),
    "commission_vat_mode": gettext_lazy("VAT on commissions and fees"),
    "dac7_authority_country": gettext_lazy("DAC7 reporting country"),
    "business_time_zone": gettext_lazy("Business time zone"),
    "allowed_vendor_countries": gettext_lazy("A vendor may be based in one of these countries"),
}

#: The model's choice labels are English only: these are the translated ones, by stored value.
CHOICE_LABELS: Final = {
    "tax_regime": {
        PlatformOperator.TaxRegime.STANDARD.value: gettext_lazy("Standard VAT regime"),
        PlatformOperator.TaxRegime.SMALL_BUSINESS.value: gettext_lazy(
            "Small-business / flat-rate scheme (no VAT charged)"
        ),
    },
    "commission_vat_mode": {
        PlatformOperator.CommissionVatMode.NONE.value: gettext_lazy(
            "No VAT on commissions and fees"
        ),
        PlatformOperator.CommissionVatMode.STANDARD.value: gettext_lazy(
            "VAT on commissions and fees under the general rules"
        ),
    },
}
COUNTRY_FIELDS: Final = ("country", "dac7_authority_country", "allowed_vendor_countries")

#: (heading, fields, URL name of the page that edits them or "", note, button label) in page
#: order. The button says what it edits: several groups will have one.
GROUPS: Final = (
    (
        gettext_lazy("Identity and contact"),
        IDENTITY_FIELDS,
        "manager:platform:config_identity",
        "",
        gettext_lazy("Change identity and contact"),
    ),
    (
        gettext_lazy("Tax position"),
        (
            "country",
            "vat_number",
            "tax_regime",
            "commission_vat_mode",
            "dac7_authority_country",
            "business_time_zone",
        ),
        "",
        gettext_lazy("Read only on this page for now."),
        "",
    ),
    (
        gettext_lazy("Set by the platform owner"),
        ("allowed_vendor_countries",),
        "",
        gettext_lazy(
            "A vendor's registered office or permanent establishment must be in one of these "
            "countries. This does not limit where goods ship from or to. Only the platform owner "
            "changes the list; removing a country suspends no vendor already there, "
            "staff review them."
        ),
        "",
    ),
)


def render_value(name: str, value: Any) -> str:
    """A setting as staff read it: translated choice label, country name, list joined by commas."""
    if name in COUNTRY_FIELDS:
        codes = value if isinstance(value, list | tuple) else [value]
        value = ", ".join(country_label(str(code)) for code in codes if code)
    elif name in CHOICE_LABELS:
        value = CHOICE_LABELS[name].get(value, value)
    elif isinstance(value, list | tuple):
        value = ", ".join(str(item) for item in value)
    return str(value) if value not in (None, "") else "—"


def shown(operator: PlatformOperator, name: str) -> str:
    return render_value(name, getattr(operator, name))


def label(name: str) -> str:
    return str(LABELS.get(name) or READ_ONLY_LABELS[name])


class BusinessZoneView(ManagerView):
    """Staff-entered and shown dates are in the business time zone (VEN.9 rule); the service
    compares the converted, aware value."""

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        with timezone.override(services.business_tz()):
            response = super().dispatch(request, *args, **kwargs)
            if isinstance(response, TemplateResponse):
                response.render()  # the template renders lazily: do it inside the zone
            return response

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["zone"] = str(services.business_tz())  # shown next to every date and time
        return context


class ConfigOverviewView(BusinessZoneView):
    section = SECTION
    template_name = "manager/platform/config.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        overlapping: list[PlatformOperator] = []
        try:
            in_force: PlatformOperator | None = services.current_operator()
        except services.NoPlatformOperator:
            in_force = None
        except services.OverlappingPlatformOperators:
            in_force = None
            overlapping = services.overlapping_operators()
        operator = in_force or services.latest_operator()
        can_edit = writer(SECTION)(self.manager)
        groups = []
        if operator is not None:
            for heading, names, url_name, note, action in GROUPS:
                rows = [{"label": label(n), "value": shown(operator, n)} for n in names]
                url = reverse(url_name) if url_name and can_edit else ""
                groups.append(
                    {"heading": heading, "rows": rows, "url": url, "note": note, "action": action}
                )
        stray = non_eu_countries(operator.allowed_vendor_countries) if operator else []
        context.update(
            # CMP.18: stored non-EU codes are shown, never dropped silently
            stray_countries=", ".join(country_label(code) for code in stray),
            operator=operator,
            in_force=in_force,
            overlapping={version.pk for version in overlapping},
            groups=groups,
            versions=PlatformOperator.objects.order_by("-valid_from"),
        )
        return context


class IdentityContactView(BusinessZoneView):
    """The identity and contact group: no tax effect, shown on the public contact page."""

    section = SECTION
    template_name = "manager/platform/config_form.html"
    preview_template_name = "manager/platform/config_preview.html"
    form_class = IdentityContactForm
    heading = gettext_lazy("Identity and contact")
    impact = gettext_lazy(
        "Who runs the platform and how people and authorities reach it, as shown on the public "
        "contact page; staff alerts go to these addresses. No vendor, cart or order is "
        "recalculated."
    )

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        ctx = manager_context(request)
        if ctx is None or not writer(SECTION)(ctx):  # the owner reads on the overview only
            raise Http404("No Manager page here.")
        return super().dispatch(request, *args, **kwargs)

    def latest(self) -> PlatformOperator:
        operator = services.latest_operator()
        if operator is None:
            raise Http404("No operator version to start from.")
        return operator

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        if "form" not in kwargs:
            latest = self.latest()
            initial = {n: getattr(latest, n) for n in self.form_class.group_fields}
            context["form"] = self.form_class(initial={**initial, "valid_from": soon()})
        context.update(
            title=self.heading, impact=self.impact, overview_url=reverse("manager:platform:config")
        )
        return context

    @requires_level_method("operator_config")  # group 2: a passkey once, or an open window
    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        latest = self.latest()
        form = self.form_class(request.POST)
        confirmed = request.POST.get("confirm") == "1"
        if form.is_valid():
            try:
                changes = services.change_operator_settings(
                    form.changes(),
                    valid_from=form.cleaned_data["valid_from"],
                    reason=form.cleaned_data["reason"],
                    ctx=audit_context(request),
                    dry_run=not confirmed,
                )
            except ValidationError as error:
                form.put_errors(error)
            else:
                if confirmed:
                    if changes.is_empty:
                        messages.info(request, _("Nothing changed: no new version was saved."))
                    else:
                        messages.success(request, _("The new configuration version is saved."))
                    return HttpResponseRedirect(reverse("manager:platform:config"))
                return self.render_preview(request, form, changes, latest)
        return self.render_to_response(self.get_context_data(form=form))

    def render_preview(
        self, request: HttpRequest, form: Any, changes: Any, latest: PlatformOperator
    ) -> HttpResponse:
        created = next((c for c in changes.changes if c.op == "create"), None)
        fields = created.fields if created is not None else {}
        diff = [
            {
                "label": label(name),
                "before": shown(latest, name),
                "after": render_value(name, fields[name][1]),
            }
            for name in form.group_fields
            if name in fields
        ]
        start = form.cleaned_data["valid_from"]
        context = self.get_context_data(form=form)
        context.update(
            title=_("Preview of the change"),
            diff=diff,
            valid_from=start,
            in_past=start < timezone.now() - services.PAST_START_TOLERANCE,
            reason=form.cleaned_data["reason"],
            echo=echo(request),
            cancel_url=request.path,
        )
        return self.response_class(
            request=request,
            template=[self.preview_template_name],
            context=context,
            using=self.template_engine,
        )
