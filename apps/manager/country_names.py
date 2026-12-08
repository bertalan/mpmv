"""Country names in the page language for the Manager (ARC.24).

There is no country-name library in the stack yet, so the EU-27 (the go-live allowed vendor
countries, CMP.13) are translated through the interface catalogs. A code outside this table is
shown as the bare code, which is still correct, only less friendly.
"""

from typing import Final

from django.utils.translation import gettext_lazy as _

NAMES: Final = {
    "AT": _("Austria"), "BE": _("Belgium"), "BG": _("Bulgaria"), "HR": _("Croatia"),
    "CY": _("Cyprus"), "CZ": _("Czechia"), "DK": _("Denmark"), "EE": _("Estonia"),
    "FI": _("Finland"), "FR": _("France"), "DE": _("Germany"), "GR": _("Greece"),
    "HU": _("Hungary"), "IE": _("Ireland"),
    "IT": _("Italy"),  # country-literal: display name in a table of EU names
    "LV": _("Latvia"), "LT": _("Lithuania"), "LU": _("Luxembourg"), "MT": _("Malta"),
    "NL": _("Netherlands"), "PL": _("Poland"), "PT": _("Portugal"), "RO": _("Romania"),
    "SK": _("Slovakia"), "SI": _("Slovenia"), "ES": _("Spain"), "SE": _("Sweden"),
}  # fmt: skip


def country_label(code: str) -> str:
    """ "Italia (IT)" in the page language; the bare code when the name is not known."""
    name = NAMES.get(code.upper())
    return f"{name} ({code})" if name is not None else code
