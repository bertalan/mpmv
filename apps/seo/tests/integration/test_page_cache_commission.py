"""SEO.6 follow-up: the page cache and the platform's commission rule (coherence check 69 f1).

The `commission_terms` block (CMS.19) reads the default `CommissionRule` on each request, so a
cached page must not outlive a new, closed or about-to-start rule.
"""

import datetime as dt
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from django.core.cache import caches
from django.http import HttpRequest, HttpResponse

from apps.seo import page_cache
from apps.seo.tests.integration.test_page_cache import make_middleware, page_request
from apps.vendors.models import CommissionRule
from apps.vendors.tests.factories import CommissionRuleFactory

pytestmark = pytest.mark.django_db

Commit = Callable[..., Any]


@pytest.fixture(autouse=True)
def real_cache(settings: Any) -> Iterator[None]:
    settings.PAGE_CACHE_ENABLED = True
    caches["pagecache"].clear()
    yield
    caches["pagecache"].clear()


def _terms() -> str:
    """What the commission_terms block shows: the open default rule's percent."""
    now = dt.datetime.now(dt.UTC)
    rule = (
        CommissionRule.objects.filter(vendor=None, plan=None, valid_from__lte=now)
        .order_by("-valid_from")
        .first()
    )
    return f"commission {rule.percent if rule else 'none'}"


def _view() -> Callable[[HttpRequest], HttpResponse]:
    middleware = make_middleware(
        lambda request: HttpResponse(
            f"<html><body>{_terms()}</body></html>", content_type="text/html; charset=utf-8"
        )
    )
    return lambda request: middleware(request)


def _ask(view: Callable[[HttpRequest], HttpResponse]) -> tuple[str, str]:
    response = view(page_request())
    return str(response.get("X-Page-Cache")), response.content.decode()


def test_a_new_default_rule_purges_a_cached_page(
    django_capture_on_commit_callbacks: Commit,
) -> None:
    now = dt.datetime.now(dt.UTC)
    CommissionRuleFactory.create(
        valid_from=now - dt.timedelta(days=30), valid_to=now - dt.timedelta(days=1), version=1
    )
    view = _view()
    assert _ask(view)[0] == "MISS"
    assert _ask(view)[0] == "HIT"
    with django_capture_on_commit_callbacks(execute=True):
        CommissionRuleFactory.create(
            valid_from=now - dt.timedelta(days=1), valid_to=None, percent="15.00", version=2
        )
    status, body = _ask(view)
    assert status == "MISS"
    assert "15.00" in body


def test_closing_a_default_rule_purges_a_cached_page(
    django_capture_on_commit_callbacks: Commit,
) -> None:
    now = dt.datetime.now(dt.UTC)
    rule = CommissionRuleFactory.create(
        valid_from=now - dt.timedelta(days=30), valid_to=None, percent="20.00"
    )
    view = _view()
    _ask(view)
    assert _ask(view)[0] == "HIT"
    with django_capture_on_commit_callbacks(execute=True):
        rule.valid_to = now + dt.timedelta(days=5)
        rule.save(update_fields=["valid_to", "updated_at"])
    assert _ask(view)[0] == "MISS"


def test_deleting_a_rule_purges_a_cached_page(django_capture_on_commit_callbacks: Commit) -> None:
    rule = CommissionRuleFactory.build(
        valid_from=dt.datetime.now(dt.UTC) - dt.timedelta(days=30), valid_to=None
    )
    rule.save()
    view = _view()
    _ask(view)
    assert _ask(view)[0] == "HIT"
    from django.db.models.signals import post_delete

    with django_capture_on_commit_callbacks(execute=True):
        post_delete.send(sender=CommissionRule, instance=rule)
    assert _ask(view)[0] == "MISS"


def test_a_stored_page_expires_before_a_rule_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    now = dt.datetime.now(dt.UTC)
    CommissionRuleFactory.create(
        valid_from=now + dt.timedelta(seconds=90), valid_to=None, version=1
    )
    lifetimes: list[int] = []
    real = page_cache.store

    def spy(request: HttpRequest, response: HttpResponse, **kwargs: Any) -> None:
        lifetimes.append(kwargs["timeout"])
        real(request, response, **kwargs)

    monkeypatch.setattr(page_cache, "store", spy)
    _ask(_view())
    assert 80 <= lifetimes[0] <= 90


def test_a_stored_page_expires_before_a_rule_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    now = dt.datetime.now(dt.UTC)
    CommissionRuleFactory.create(
        valid_from=now - dt.timedelta(days=1), valid_to=now + dt.timedelta(seconds=60)
    )
    lifetimes: list[int] = []
    real = page_cache.store

    def spy(request: HttpRequest, response: HttpResponse, **kwargs: Any) -> None:
        lifetimes.append(kwargs["timeout"])
        real(request, response, **kwargs)

    monkeypatch.setattr(page_cache, "store", spy)
    _ask(_view())
    assert 50 <= lifetimes[0] <= 60
