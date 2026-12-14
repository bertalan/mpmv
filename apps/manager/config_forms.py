"""The forms of the "Configuration and tax" pages (ARC.24). Shape only: the rules (validation of
the operator version, its start, the reason for a start in the past) stay in
`apps.core.services.change_operator_settings`, whose messages are put back on the field they
name."""

from typing import Any, Final

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from apps.core import services
from apps.core.models import PlatformOperator
from apps.core.nfc_forms import NFCForm

#: The first editable group: who runs the platform and how to reach it (no tax effect).
IDENTITY_FIELDS: Final = (
    "legal_name",
    "support_email",
    "compliance_email",
    "authority_contact_email",
    "user_contact_url",
)

LABELS: Final = {
    "legal_name": _("Legal name"),
    "support_email": _("Support email"),
    "compliance_email": _("Compliance email"),
    "authority_contact_email": _("Contact email for authorities"),
    "user_contact_url": _("Users' contact form"),
}


class OperatorVersionForm(NFCForm):
    """The fields of one group of operator settings, a start and an optional reason."""

    group_fields: tuple[str, ...] = ()

    valid_from = forms.DateTimeField(
        label=_("Valid from"),
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"],
        help_text=_(
            "The new version starts then and the one in force ends; it is never edited. A start "
            "in the past needs a reason."
        ),
    )
    reason = forms.CharField(
        label=_("Reason"),
        max_length=500,
        required=False,
        help_text=_(
            "Why the settings change, kept in the audit log. Required when the start is in the "
            "past, for example: the registry entry was corrected on 1 March."
        ),
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        own = forms.fields_for_model(
            PlatformOperator,
            fields=self.group_fields,
            labels={name: str(LABELS[name]) for name in self.group_fields},
        )
        self.fields = {**own, **self.fields}
        zone = str(services.business_tz())
        zone_note = gettext("Date and time in the business time zone, %(zone)s.") % {"zone": zone}
        self.fields["valid_from"].help_text = f"{self.fields['valid_from'].help_text} {zone_note}"

    def changes(self) -> dict[str, Any]:
        return {name: self.cleaned_data[name] for name in self.group_fields}

    def put_errors(self, error: ValidationError) -> None:
        """Put the service's messages on the field they name, else on the form."""
        for key, messages in error.message_dict.items():
            for message in messages:
                self.add_error(key if key in self.fields else None, message)


class IdentityContactForm(OperatorVersionForm):
    group_fields = IDENTITY_FIELDS
    nfc_exact_fields = ("support_email", "compliance_email", "authority_contact_email")
