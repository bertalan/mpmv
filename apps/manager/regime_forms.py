"""The vendor's tax regime change request form (VEN.11 slice 2)."""

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.core.nfc_forms import NFCForm
from apps.tax.models import ExemptReason, VatRegime
from apps.vendors.models import FiscalRegime


class RegimeRequestForm(NFCForm):
    """The fields of a `TaxRegimeChangeRequest` a vendor owner fills in. Staff review it; the
    tax service owns every consistency rule, this form only collects the values."""

    regime = forms.ChoiceField(
        label=_("New VAT regime"),
        choices=VatRegime.choices,
        help_text=_("The VAT regime you ask to apply from the date below. Required."),
    )
    exempt_reason = forms.ChoiceField(
        label=_("Reason for the exemption"),
        choices=[("", "---------"), *ExemptReason.choices],
        required=False,
        help_text=_("Only for the exempt regime: the legal basis of the exemption."),
    )
    exempt_country = forms.CharField(
        label=_("Country of the exemption law"),
        max_length=2,
        required=False,
        help_text=_(
            "Only for an 'Other' exemption: the country of the law named in the legal note,"
            " as a two-letter code. It must be the country of your VAT number."
        ),
    )
    oss_registered_since = forms.DateField(
        label=_("OSS registered since"),
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text=_("Only for the OSS regime: the date you registered for OSS."),
    )
    fiscal_regime = forms.ChoiceField(
        label=_("Fiscal regime on invoices"),
        choices=[("", _("Unchanged")), *FiscalRegime.choices],
        required=False,
        help_text=_(
            "The fiscal regime you will declare on invoices. Leave it unchanged unless the"
            " new VAT regime needs another one, for example when you leave the flat-rate scheme."
        ),
    )
    effective_from = forms.DateField(
        label=_("Applies from"),
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text=_("The first day on which the new regime applies. Required."),
    )
    note = forms.CharField(
        label=_("Explanation for the review"),
        widget=forms.Textarea(attrs={"rows": 4}),
        required=False,
        help_text=_("Tell our staff why the regime changes. Optional."),
    )
    document_reference = forms.CharField(
        label=_("Supporting document"),
        max_length=200,
        required=False,
        help_text=_("For example an OSS registration or a tax office reference. Optional."),
    )
