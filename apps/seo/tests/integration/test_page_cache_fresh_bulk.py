"""SEO.6 2c: a bulk write (a queryset update) sends no signal, yet the cached page must be gone."""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from django.core.cache import caches
from django.http import HttpResponse

from apps.catalog import media
from apps.catalog.models import ProductImage
from apps.catalog.tests.factories import ProductFactory, ProductImageFactory
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.seo.tests.integration.test_page_cache import make_middleware, page_request

pytestmark = pytest.mark.django_db

PIPELINE = AuditContext(actor_label="task:test", source=AuditLog.Source.TASK)
Commit = Callable[..., Any]


@pytest.fixture(autouse=True)
def real_cache(settings: Any) -> Iterator[None]:
    settings.PAGE_CACHE_ENABLED = True
    caches["pagecache"].clear()
    yield
    caches["pagecache"].clear()


def test_a_cached_gallery_is_gone_after_a_bulk_reorder(
    django_capture_on_commit_callbacks: Commit,
) -> None:
    """`media.reorder` uses queryset updates, which send no signal: it purges by itself."""
    product = ProductFactory.create()
    first = ProductImageFactory.create(product=product, position=0)
    second = ProductImageFactory.create(product=product, position=1)

    def order() -> list[int]:
        return list(
            ProductImage.objects.filter(product=product)
            .order_by("position")
            .values_list("pk", flat=True)
        )

    middleware = make_middleware(
        lambda request: HttpResponse(
            f"<html><body>{order()}</body></html>", content_type="text/html; charset=utf-8"
        )
    )

    def ask() -> str:
        return str(middleware(page_request()).get("X-Page-Cache"))

    assert ask() == "MISS"
    assert ask() == "HIT"
    with django_capture_on_commit_callbacks(execute=True):
        media.reorder(product, [second, first], ctx=PIPELINE)
    assert ask() == "MISS"
    assert order() == [second.pk, first.pk]
