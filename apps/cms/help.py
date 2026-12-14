"""The help lookup (ARC.32): which entry answers a screen, per language, cached.

`help_for(route_name, page_type, language)` tries the route name, then the page type, then the
general entry (`engine.pick_help_row`), in the language and else in the primary one. The answer,
or its absence, is cached per (language, route, page type) in the process's own cache, under a
generation number that an entry's save or delete bumps. The number lives in the database (ARC.40,
`apps.core.cache_generations`): the worker that saves sees the change at once, the other workers
within `cache_generations.MEMO_SECONDS`. With no entry at all the answer is None: callers show a
polite empty message, never an error.
"""

import hashlib
from dataclasses import dataclass, replace
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from wagtail.rich_text import expand_db_html

from apps.core import cache_generations

from . import engine, help_files
from .models import HELP_FEATURES, HelpEntry

GENERATION = "cms.help"
TIMEOUT = 3600
_MISSING = "-"  # a cached "no entry": the cache cannot tell None from a miss


@dataclass(frozen=True)
class HelpContent:
    title: str
    html: str
    vendor_guide: bool
    source: str  # "route", "page_type" or "general"


def _generation() -> int:
    return cache_generations.generation(GENERATION)


def drop_cache(**kwargs: Any) -> None:
    """`post_save` and `post_delete` of an entry: start a new generation of cached answers."""
    cache_generations.bump(GENERATION)


def _rows(candidates: list[tuple[str, str]], languages: set[str]) -> list[tuple[Any, HelpEntry]]:
    query = Q()
    for kind, key in candidates:
        query |= Q(kind=kind, key=key)
    entries = HelpEntry.objects.filter(query, locale__language_code__in=languages).select_related(
        "locale"
    )
    return [
        (
            engine.HelpRow(
                kind=entry.kind,
                key=entry.key,
                language=entry.locale.language_code,
                title=entry.title,
                body=entry.body,
                vendor_guide=entry.show_vendor_guide,
            ),
            entry,
        )
        for entry in entries
    ]


def _known_keys() -> frozenset[tuple[str, str]]:
    """The (kind, key) pairs that have an entry in some language, cached per generation. A
    request key outside it can match nothing, so it never makes a cache entry of its own."""
    key = f"cms:help:{_generation()}:known"
    known: frozenset[tuple[str, str]] | None = cache.get(key)
    if known is None:
        known = frozenset(HelpEntry.objects.values_list("kind", "key").distinct())
        cache.set(key, known, TIMEOUT)
    return known


def _filled(content: HelpContent) -> HelpContent:
    """The cached text with the operator's placeholders filled now (ARC.36): the cache keeps the
    template, so a changed operator value shows at once."""
    return replace(
        content,
        title=help_files.render_placeholders(content.title),
        html=help_files.render_placeholders(content.html),
    )


def help_for(route_name: str, page_type: str, language: str) -> HelpContent | None:
    """The help that answers a screen in `language`, or None when nothing is configured."""
    known = _known_keys()
    candidates = [c for c in engine.help_candidates(route_name, page_type) if c in known]
    if not candidates or candidates[-1] != (engine.HELP_GENERAL, ""):
        candidates.append((engine.HELP_GENERAL, ""))
    primary = settings.LANGUAGE_CODE
    wanted = ",".join(f"{kind}={value}" for kind, value in candidates)
    digest = hashlib.sha256(wanted.encode()).hexdigest()[:32]  # keys can be 120 characters each
    key = f"cms:help:{_generation()}:{language}:{digest}"
    cached = cache.get(key)
    if cached is not None:
        return None if cached == _MISSING else _filled(cached)
    pairs = _rows(candidates, {language, primary})
    row = engine.pick_help_row((r for r, _e in pairs), candidates, language, primary)
    content = (
        None
        if row is None
        else HelpContent(
            title=row.title,
            # Sanitised again here: a row written by `update()`, `bulk_create` or `loaddata`
            # skips the save hook (CMS.12).
            html=str(expand_db_html(engine.sanitise_rich_text(row.body, HELP_FEATURES))),
            vendor_guide=row.vendor_guide,
            source=row.kind,
        )
    )
    cache.set(key, _MISSING if content is None else content, TIMEOUT)
    return None if content is None else _filled(content)
