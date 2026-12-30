"""Manager: "Countries and languages" of Configuration and tax (ARC.24 part 4), read only.

The site languages are set by the server environment (`MPMV_LANGUAGES`); removing one or changing
the primary one is the audited `change_languages` command (I18N.15), which redirects the old URLs.
Selling and destination countries have no model of their own yet: the page shows the countries
that are configured (the operator's, the vendor establishment countries owned by the platform
owner, CMP.13) and the Google feed's target pairs (SEO.20). Nothing here writes, so there is no
form, preview or session gate; a page that edits any of it comes with its own model and service.
"""

from typing import Any, Final

from django.conf import settings
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.core.language_checks import is_language_gated
from apps.core.language_engine import url_prefix
from apps.core.language_services import configured_codes, recorded_codes, removed_codes
from apps.core.models import PlatformOperator
from apps.core.services import (
    NoPlatformOperator,
    OverlappingPlatformOperators,
    current_operator,
    latest_operator,
)
from apps.seo.feed_pairs import current_pairs

from .config_views import SECTION, render_value
from .views import ManagerView

__all__ = ["RegionsView"]

COUNTRY_ROWS: Final = (
    ("country", gettext_lazy("Platform country")),
    ("dac7_authority_country", gettext_lazy("DAC7 reporting country")),
)


def language_rows() -> list[dict[str, Any]]:
    codes = configured_codes()
    primary = codes[0] if codes else ""
    names = dict(settings.LANGUAGES)
    return [
        {
            "code": code,
            "name": names.get(code, code),
            "primary": code == primary,
            "prefix": url_prefix(code, primary),
            "gated": is_language_gated(code),
        }
        for code in codes
    ]


def language_drift(recorded: list[str], configured: list[str], removed: list[str]) -> str:
    """How the settings and the applied set differ; "" when they agree.

    Only the primary language and the set matter: the order of the others changes no address.
    "added": the settings only add languages that were never removed by the command (applied at
    the next migration, nothing to run).
    "other": a language is missing from the settings, or the primary differs. That is what the
    settings look like before `MPMV_LANGUAGES` follows a `change_languages --apply`, and also
    what a mistaken edit looks like, so the page cannot tell which side is right.
    """
    if not recorded or (recorded[:1] == configured[:1] and set(recorded) == set(configured)):
        return ""
    if set(configured) & set(removed):
        return "other"  # the command removed it: settings_conflict refuses it, it is never applied
    if recorded[:1] == configured[:1] and set(recorded) <= set(configured):
        return "added"
    return "other"


def operator_in_force() -> tuple[PlatformOperator | None, bool]:
    """The version in force now, or (as the overview does) the latest one with `True` when
    none or several are in force: a version that starts later is not in force."""
    try:
        return current_operator(), False
    except (NoPlatformOperator, OverlappingPlatformOperators):
        return latest_operator(), True


class RegionsView(ManagerView):
    section = SECTION
    template_name = "manager/platform/config_regions.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        operator, fallback = operator_in_force()
        recorded = recorded_codes()
        pairs = sorted(current_pairs(), key=lambda pair: (pair.country, pair.language))
        context.update(
            title=_("Countries and languages"),
            languages=language_rows(),
            drift=language_drift(recorded, configured_codes(), removed_codes()),
            recorded=", ".join(recorded),
            configured=", ".join(configured_codes()),
            fallback=fallback and operator is not None,
            countries=(
                [
                    {"label": label, "value": render_value(name, getattr(operator, name))}
                    for name, label in COUNTRY_ROWS
                ]
                if operator
                else []
            ),
            vendor_countries=(
                render_value("allowed_vendor_countries", operator.allowed_vendor_countries)
                if operator
                else ""
            ),
            pairs=pairs,
            overview_url=reverse("manager:platform:config"),
        )
        return context
