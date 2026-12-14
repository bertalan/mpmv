"""System checks for the site languages (I18N.15, spec 09).

- core.E911: a language code the product does not know (`mpmv.settings.languages`).
- core.E912: a language listed twice.
- core.E913: LANGUAGE_CODE is not the first language (the primary language is the first one).
- core.E914: settings alone removed a language or changed the primary one (change_languages).
- core.W911 (core.I911 when informational): the gettext catalog of a non-English language is
  missing or incomplete. The msgids
  are English, so every gap would show English text on that language's pages. English needs no
  catalog. German, French and Spanish are still waiting for their catalogs (I18N.7): for them the
  same finding is only informational, so the shipped default configuration stays free of
  warnings until I18N.7 delivers; remove `CATALOG_PENDING` then.
- core.E915 (core.W915 outside LIVE): a configured language other than English and Italian whose
  catalog lacks the review mark (I18N.19): the header line written by
  `tools/i18n_catalog.py mark-reviewed <lang>`.
- core.E916: the primary language has no Wagtail locale, so every page header would fail to
  resolve the active locale (`Locale.get_active()` falls back to it).
"""

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import polib
from django.apps import AppConfig
from django.conf import settings
from django.core import checks

from mpmv.settings.languages import KNOWN_LANGUAGES

from .migration_safety import migrations_pending

# Languages in the default set whose interface catalogs are delivered by I18N.7.
CATALOG_PENDING = frozenset({"de", "fr", "es"})
# The language the msgids are written in: it needs no catalog.
SOURCE_LANGUAGE = "en"
# Customer languages served without the review gate (the default MPMV_LANGUAGES).
UNGATED_LANGUAGES = frozenset({"en", "it"})
# Header line of a catalog whose sensitive entries a translator reviewed (the i18n tool).
REVIEW_HEADER = "# review: sensitive entries reviewed (I18N.19)"


def _is_reviewed(code: str) -> bool:
    for root in settings.LOCALE_PATHS:
        path = Path(root) / code.replace("-", "_") / "LC_MESSAGES" / "django.po"
        if path.is_file():
            with path.open(encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("msgid"):
                        return False
                    if line.rstrip("\n") == REVIEW_HEADER:
                        return True
            return False
    return False


def is_language_gated(code: str) -> bool:
    """A listed language whose sensitive strings are not yet reviewed (I18N.19): customers do
    not get it as a feed or page language until `mark-reviewed` has been run for it."""
    return code not in UNGATED_LANGUAGES and not _is_reviewed(code)


def _catalog_gap(code: str) -> tuple[int, int] | None:
    """`(missing, total)` of the first catalog found for `code`; None when no catalog exists."""
    for root in settings.LOCALE_PATHS:
        path = Path(root) / code.replace("-", "_") / "LC_MESSAGES" / "django.po"
        if path.is_file():
            entries = [entry for entry in polib.pofile(str(path)) if not entry.obsolete]
            missing = [entry for entry in entries if not entry.translated()]
            return len(missing), len(entries)
    return None


def check_language_settings(
    app_configs: Iterable[AppConfig] | None, **kwargs: Any
) -> list[checks.CheckMessage]:
    messages: list[checks.CheckMessage] = []
    codes = [str(code) for code, _name in settings.LANGUAGES]
    for code in sorted({c for c in codes if c not in KNOWN_LANGUAGES}):
        messages.append(
            checks.Error(
                f"MPMV_LANGUAGES: unknown language code {code!r}.",
                hint="Known codes: " + ", ".join(KNOWN_LANGUAGES) + ".",
                id="core.E911",
            )
        )
    for code in sorted({c for c in codes if codes.count(c) > 1}):
        messages.append(checks.Error(f"MPMV_LANGUAGES: {code!r} is listed twice.", id="core.E912"))
    if codes and codes[0] != settings.LANGUAGE_CODE:
        messages.append(
            checks.Error(
                f"LANGUAGE_CODE {settings.LANGUAGE_CODE!r} is not the first language "
                f"({codes[0]!r}): the primary language is the first of MPMV_LANGUAGES.",
                id="core.E913",
            )
        )
    for code in dict.fromkeys(codes):
        if code == SOURCE_LANGUAGE or code not in KNOWN_LANGUAGES:
            continue
        gap = _catalog_gap(code)
        if gap is None:
            problem = "has no interface catalog"
        elif gap[0]:
            problem = f"has an incomplete interface catalog ({gap[0]} of {gap[1]} untranslated)"
        else:
            continue
        message = (
            f"Language {code!r} {problem}: its pages would show English text where it is missing."
        )
        if code in CATALOG_PENDING:
            messages.append(checks.Info(message, hint="Delivered by I18N.7.", id="core.I911"))
        else:
            messages.append(
                checks.Warning(
                    message,
                    hint=f"Translate locale/{code}/LC_MESSAGES/django.po, then compilemessages.",
                    id="core.W911",
                )
            )
    return messages


def check_language_review(
    app_configs: Iterable[AppConfig] | None, **kwargs: Any
) -> list[checks.CheckMessage]:
    """core.E915 / core.W915: a listed language whose catalog lacks the review mark (I18N.19)."""
    messages: list[checks.CheckMessage] = []
    for code in dict.fromkeys(str(code) for code, _name in settings.LANGUAGES):
        if code in UNGATED_LANGUAGES or code not in KNOWN_LANGUAGES or _is_reviewed(code):
            continue
        text = (
            f"Language {code!r} is listed but its sensitive strings are not marked as reviewed "
            "(I18N.19): it is still gated."
        )
        hint = (
            f"Have a translator review `tools/i18n_catalog.py review-export {code}`, then run "
            f"`tools/i18n_catalog.py mark-reviewed {code}`; or remove it from MPMV_LANGUAGES."
        )
        if settings.LIVE_DATA:
            messages.append(checks.Error(text, hint=hint, id="core.E915"))
        else:
            messages.append(checks.Warning(text, hint=hint, id="core.W915"))
    return messages


def check_language_state(
    app_configs: Iterable[AppConfig] | None, databases: Iterable[str] | None = None, **kwargs: Any
) -> list[checks.CheckMessage]:
    """core.E914: removing a language or changing the primary one in settings alone (I18N.15).

    Compares `MPMV_LANGUAGES` with the languages last applied (`SiteLanguages`). Adding a
    language is accepted. Without a conflict, core.E916 checks the primary language's Wagtail
    locale. Runs only when the database is checked, and stays silent while the tables do not
    exist yet (before the first migration) or the database is not reachable.
    """
    if not databases or migrations_pending("core", "wagtailcore"):  # CORE.27
        return []
    from django.db.utils import DatabaseError

    from .language_engine import settings_conflict
    from .language_services import configured_codes, recorded_codes, removed_codes

    try:
        recorded = recorded_codes()
    except DatabaseError:
        return []
    problem = settings_conflict(recorded, configured_codes(), removed_codes())
    if problem is None:
        return _missing_primary_locale()
    return [
        checks.Error(
            problem,
            hint="Removing a language or changing the primary one is a command, not a setting: "
            "run `manage.py change_languages --to <codes>` (dry run, then --apply), then set "
            "MPMV_LANGUAGES to the same list.",
            id="core.E914",
        )
    ]


def _missing_primary_locale() -> list[checks.CheckMessage]:
    """core.E916: the primary language has no Wagtail locale (the header menu would fail)."""
    from django.core.exceptions import ImproperlyConfigured
    from django.db.utils import DatabaseError
    from wagtail.models import Locale

    try:
        Locale.get_default()
    except (ImproperlyConfigured, DatabaseError):  # content languages not in LANGUAGES; no DB
        return []
    except (Locale.DoesNotExist, LookupError):
        return [
            checks.Error(
                f"The primary language {settings.LANGUAGE_CODE!r} has no Wagtail locale: every "
                "page header fails to resolve the active locale.",
                hint="Create the locale before serving pages, e.g. in `manage.py shell`: "
                f"Locale.objects.create(language_code={settings.LANGUAGE_CODE!r}).",
                id="core.E916",
            )
        ]
    return []
