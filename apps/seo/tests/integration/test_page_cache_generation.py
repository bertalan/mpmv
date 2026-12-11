"""SEO.6 follow-up (coherence check 58): the page-cache generation is shared by every host.

The pages live in a per-host file cache; the generation number is part of every key and lives in
PostgreSQL (ARC.40). A purge on one host must make the other host miss the old page.
"""

import datetime as dt
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory, override_settings

from apps.core import cache_generations
from apps.core.models import CacheGeneration
from apps.seo import page_cache

pytestmark = pytest.mark.django_db


@contextmanager
def host(directory: Path) -> Iterator[None]:
    """Another host: its own page cache directory, and a generation memo that has expired."""
    cache_generations.forget()
    with override_settings(
        CACHES={
            "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
            "pagecache": {
                "BACKEND": "apps.seo.page_cache.LazyFileBasedCache",
                "LOCATION": str(directory),
            },
        }
    ):
        yield
    cache_generations.forget()


def _request() -> HttpRequest:
    return RequestFactory().get("/", HTTP_HOST="testserver")


def test_a_purge_bumps_the_generation_in_the_database() -> None:
    cache_generations.forget()
    page_cache.invalidate()
    first = CacheGeneration.objects.get(name=page_cache.GENERATION).value
    page_cache.invalidate()
    assert CacheGeneration.objects.get(name=page_cache.GENERATION).value == first + 1


def test_a_purge_on_one_host_makes_another_host_miss_the_old_page(tmp_path: Path) -> None:
    request = _request()
    with host(tmp_path / "a"):
        page_cache.store(request, HttpResponse("old price"), timeout=60)
        assert page_cache.lookup(request) is not None
    with host(tmp_path / "b"):
        page_cache.store(request, HttpResponse("old price"), timeout=60)
        assert page_cache.lookup(request) is not None
        page_cache.invalidate()  # a publish or a price change on host B
        assert page_cache.lookup(request) is None
    with host(tmp_path / "a"):  # host A: its own cache still holds the page, the number moved
        assert page_cache.lookup(request) is None


def test_a_purge_in_a_rolled_back_transaction_leaves_the_pages_alone(tmp_path: Path) -> None:
    request = _request()
    with host(tmp_path / "a"):
        page_cache.store(request, HttpResponse("page"), timeout=60)
        try:
            with transaction.atomic():
                page_cache.invalidate()
                raise IntegrityError("the change failed")
        except IntegrityError:
            pass
        cache_generations.forget()
        assert page_cache.lookup(request) is not None


def test_a_purge_that_fails_after_commit_raises_an_ops_alert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, django_capture_on_commit_callbacks: Any
) -> None:
    from django.db import DatabaseError

    from apps.core.models import OutboxEmail
    from apps.core.tests.factories import PlatformOperatorFactory

    PlatformOperatorFactory.create(
        open_ended=True,
        valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC),
        support_email="help@platform.example",
    )

    def broken(name: str) -> None:
        raise DatabaseError("connection lost")

    monkeypatch.setattr(cache_generations, "bump", broken)
    with (
        host(tmp_path / "a"),
        django_capture_on_commit_callbacks(execute=True) as callbacks,
        transaction.atomic(),
    ):
        page_cache.invalidate_on_commit()
    assert len(callbacks) == 1  # the callback ran and did not raise
    email = OutboxEmail.objects.get()
    assert email.context_data["key"] == "page_cache:purge_failed"


def test_a_purge_that_fails_with_any_error_still_raises_the_alert_and_never_escapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, django_capture_on_commit_callbacks: Any
) -> None:
    from apps.core.models import OutboxEmail
    from apps.core.tests.factories import PlatformOperatorFactory

    PlatformOperatorFactory.create(
        open_ended=True,
        valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC),
        support_email="help@platform.example",
    )

    def broken(name: str) -> None:
        raise RuntimeError("cache backend exploded")

    monkeypatch.setattr(cache_generations, "bump", broken)
    with (
        host(tmp_path / "a"),
        django_capture_on_commit_callbacks(execute=True) as callbacks,
        transaction.atomic(),
    ):
        page_cache.invalidate_on_commit()
    assert len(callbacks) == 1  # the callback ran and did not raise
    assert OutboxEmail.objects.get().context_data["key"] == "page_cache:purge_failed"


def test_a_purge_after_commit_that_works_raises_no_alert(
    tmp_path: Path, django_capture_on_commit_callbacks: Any
) -> None:
    from apps.core.models import OutboxEmail

    request = _request()
    with host(tmp_path / "a"):
        page_cache.store(request, HttpResponse("page"), timeout=60)
        with django_capture_on_commit_callbacks(execute=True), transaction.atomic():
            page_cache.invalidate_on_commit()
        assert page_cache.lookup(request) is None
    assert not OutboxEmail.objects.exists()
