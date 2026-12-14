"""Cache generation of the reusable content snippets (CMS.14), the pattern of `footer_cache`.

Any page or fragment cache that renders a `content_snippet` block (SEO.6's anonymous page cache,
a fragment cache) puts `generation()` in its key. The generation moves when a snippet is
published, unpublished or deleted, which are the only moments the live text changes; a draft
save or a submission for moderation changes nothing a visitor sees.

The number lives in the database (ARC.40, `apps.core.cache_generations`): a change in one worker
reaches every worker within `cache_generations.MEMO_SECONDS`.
"""

from typing import Any

from apps.core import cache_generations

GENERATION = "cms.snippet"


def generation() -> int:
    return cache_generations.generation(GENERATION)


def fragment_key(site_id: int, language: str) -> str:
    return f"cms:snippet:{generation()}:{site_id}:{language}"


def drop_snippet_cache(**kwargs: Any) -> None:
    """Start a new generation of cached pages and fragments that show snippets."""
    cache_generations.bump(GENERATION)
