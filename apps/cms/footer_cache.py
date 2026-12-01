"""The cached footer content (CMS.17): one answer per site and language, dropped when a footer
setting, column or profile changes, or when a page is published or unpublished (the links
show page titles and only live pages).

The generation lives in the database (ARC.40, `apps.core.cache_generations`), so a change made
in one worker reaches every worker within a few seconds, not after the hour of the cache."""

from typing import Any

from apps.core import cache_generations

GENERATION = "cms.footer"
FOOTER_CACHE_SECONDS = 3600


def footer_cache_key(site_id: int, language: str) -> str:
    return f"cms:footer:{cache_generations.generation(GENERATION)}:{site_id}:{language}"


def drop_footer_cache(**kwargs: Any) -> None:
    """Start a new generation of cached footers."""
    cache_generations.bump(GENERATION)
