"""System checks of the consent provider (SEO.9).

- seo.E001: `MPMV_CONSENT_PROVIDER` names no registered provider, or its class cannot be loaded.
- seo.W001: the provider needs a script origin that `SECURE_CSP` does not allow.
- seo.W003: the page cache is on but its directory cannot be written (a check never creates it).
- seo.W002: the platform operator has no logo (SEO.16), so its `Organization` node has none.
"""

import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from django.apps import AppConfig
from django.conf import settings
from django.core import checks
from django.core.exceptions import ImproperlyConfigured

from .providers import get_provider


def check_consent_provider(
    app_configs: Iterable[AppConfig] | None, **kwargs: Any
) -> list[checks.CheckMessage]:
    try:
        provider = get_provider()
    except ImproperlyConfigured as exc:
        return [
            checks.Error(
                str(exc),
                hint=(
                    "Use a name from MPMV_CONSENT_PROVIDERS or 'self-hosted' "
                    "(docs/dev/consent-providers.md)."
                ),
                id="seo.E001",
            )
        ]
    allowed = {str(s) for s in (getattr(settings, "SECURE_CSP", {}) or {}).get("script-src", [])}
    missing = [origin for origin in provider.csp_origins() if origin not in allowed]
    if missing:
        return [
            checks.Warning(
                f"Consent provider {provider.name!r} needs {', '.join(missing)} in the "
                "script-src of SECURE_CSP.",
                hint="Add the origin by its own reviewed change (spec 14 section 14.5).",
                id="seo.W001",
            )
        ]
    return []


def check_operator_logo(
    app_configs: Iterable[AppConfig] | None, databases: Iterable[str] | None = None, **kwargs: Any
) -> list[checks.CheckMessage]:
    """SEO.16, a database check (it runs with `migrate` and `check --database`): Google wants a
    logo on the site's `Organization`; without one the rich result has no logo."""
    if not databases:
        return []
    from django.db import DatabaseError

    from apps.core.services import (
        NoPlatformOperator,
        OverlappingPlatformOperators,
        current_operator,
    )

    try:
        operator = current_operator()
    except (NoPlatformOperator, DatabaseError):  # a fresh install or no tables yet
        return []
    except OverlappingPlatformOperators:  # the exclusion constraint refuses it; never crash
        return []
    if operator.logo_id is not None:
        return []
    return [
        checks.Warning(
            "The platform operator has no logo, so search engines get none for the site.",
            hint="Pick one in the admin: Platform operator > Logo (from 'Logos and icons').",
            id="seo.W002",
        )
    ]


def _is_private_and_ours(path: Path) -> bool:
    info = path.stat()
    return info.st_uid == os.geteuid() and info.st_mode & 0o077 == 0


def check_page_cache_writable(
    app_configs: Iterable[AppConfig] | None, **kwargs: Any
) -> list[checks.CheckMessage]:
    """SEO.6: read-only (a check never creates a directory). With the cache on, warn when the
    nearest existing parent of its directory is not writable; the cache then just misses."""
    if not getattr(settings, "PAGE_CACHE_ENABLED", False):
        return []
    location = Path(str(settings.CACHES.get("pagecache", {}).get("LOCATION", "")))
    probe = location
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    usable = probe.is_dir() and os.access(probe, os.W_OK | os.X_OK)
    if usable and (probe != location or _is_private_and_ours(probe)):
        return []
    return [
        checks.Warning(
            "The page cache is on but its directory cannot be used (missing, read-only, not a "
            "directory, or open to other users), so every page is a miss.",
            hint="Set MPMV_PAGE_CACHE_DIR to a private writable directory (docs/dev/page-cache.md).",  # noqa: E501
            id="seo.W003",
        )
    ]
