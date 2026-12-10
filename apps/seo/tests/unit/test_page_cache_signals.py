"""SEO.6: the cache signals are connected per content model, never to every model."""

import pytest
from django.db.models.signals import post_delete, post_save
from wagtail.models import Locale, Page, PageViewRestriction, Site

from apps.core.models import AuditLog
from apps.seo import page_cache, signals


def test_content_models_have_the_receivers_and_unrelated_models_do_not() -> None:
    for model in (Site, Page, Locale, PageViewRestriction):
        assert post_save.has_listeners(model)
        assert post_delete.has_listeners(model)
    # A receiver without a sender would disable Django's fast delete for every model.
    assert not post_delete.has_listeners(AuditLog)
    assert not post_save.has_listeners(AuditLog)


def test_drop_cache_purges_through_the_alerting_on_commit_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed purge after commit must raise `page_cache:purge_failed`, which only
    `invalidate_on_commit()` does (a bare `on_commit(..., robust=True)` only logs)."""
    calls: list[str] = []
    monkeypatch.setattr(page_cache, "invalidate_on_commit", lambda: calls.append("on_commit"))
    monkeypatch.setattr(page_cache, "invalidate", lambda: calls.append("direct"))
    signals.drop_cache()
    assert calls == ["on_commit"]
