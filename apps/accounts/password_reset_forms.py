"""The forms of the customer password reset pages (CORE.33, 2/2).

The new password is checked against the site validators (the breached-password check included)
by `password_reset.complete_reset`, which is the one place that sets it; the form only checks that
the two entries match. Passwords are never stripped: they may start or end with a space.
"""

from django import forms
from django.utils.translation import gettext_lazy as _

PASSWORD_MAX = 128
EMAIL_MAX = 254


class ResetRequestForm(forms.Form):
    email = forms.EmailField(
        label=_("Email"),
        help_text=_("The address you signed up with. If we know it, we send you a link there."),
        max_length=EMAIL_MAX,
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}),
    )


class ResetSetForm(forms.Form):
    new_password1 = forms.CharField(
        label=_("New password"),
        help_text=_("Pick one you do not use anywhere else. A longer phrase is better."),
        max_length=PASSWORD_MAX,
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password", "data-password-toggle": _("Show password")}
        ),
    )
    new_password2 = forms.CharField(
        label=_("New password, again"),
        help_text=_("Type the same password once more."),
        max_length=PASSWORD_MAX,
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password", "data-password-toggle": _("Show password")}
        ),
    )

    def clean(self) -> dict[str, str]:
        data: dict[str, str] = super().clean() or {}
        first, second = data.get("new_password1"), data.get("new_password2")
        if first and second and first != second:
            self.add_error("new_password2", _("The two passwords are not the same."))
        return data
