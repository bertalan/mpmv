"""SEO.6 follow-up (coherence check 58): the page-cache generation is shared by every host.

The pages live in a per-host file cache; the generation number is part of every key and lives in
PostgreSQL (ARC.40). A purge on one host must make the other host miss the old page.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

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
