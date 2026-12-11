"""I18N.4 first slice: the translation queue of the Manager platform space."""

import re

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.catalog.models import ProductTranslation
from apps.catalog.tests.factories import ProductFactory, ProductTranslationFactory
from apps.core import translations
from apps.core.models import TranslationStatus
from apps.vendors.tests.factories import VendorFactory
from tests.i18n import other_language

pytestmark = pytest.mark.django_db

QUEUE = "/manager/platform/translations/"
PRODUCT_LINK = re.compile(r"/catalog/products/[0-9a-f-]{36}")


def sign_in(client: Client, role: str) -> None:
    verified_login(client, UserFactory.create(platform_role=role))


def make(
    sku: str, language: str, status: str = "machine", vendor: object = None
) -> ProductTranslation:
    product = ProductFactory.create(
        sku=sku,
        languages=[translations.source_language()],
        **({"vendor": vendor} if vendor else {}),
    )
    return ProductTranslationFactory.create(
        product=product, language=language, status=status, title=f"Title {sku}"
    )


@pytest.mark.parametrize(
    ("role", "code"),
    [("catalog", 200), ("owner", 200), ("support", 200), ("finance", 404), ("config", 404)],
)
def test_role_access(client: Client, role: str, code: int) -> None:
    sign_in(client, role)
    assert client.get(QUEUE).status_code == code


def test_anonymous_and_non_staff_are_refused(client: Client) -> None:
    assert client.get(QUEUE).status_code in (302, 403, 404)
    verified_login(client, UserFactory.create())
    assert client.get(QUEUE).status_code in (403, 404)


def test_the_default_queue_holds_drafts_and_outdated_rows_not_the_source(client: Client) -> None:
    language = other_language()
    make("DRAFT-1", language, "machine")
    make("DONE-1", language, "published")
    stale = make("STALE-1", language, "published")
    source = ProductTranslation.objects.get(
        product=stale.product, language=translations.source_language()
    )
    source.title = "Changed source text"
    source.save()  # the published row goes back to "needs review"
    sign_in(client, "catalog")
    page = client.get(QUEUE).text
    assert "DRAFT-1" in page
    assert "STALE-1" in page
    assert "DONE-1" not in page
    assert f"/manager/platform/catalog/products/{stale.product.public_id}/" in page


def test_filters(client: Client) -> None:
    language = other_language()
    a, b = VendorFactory.create(), VendorFactory.create()
    make("ALPHA-1", language, "machine", vendor=a)
    make("BETA-2", language, "published", vendor=b)
    sign_in(client, "catalog")
    by_vendor = client.get(QUEUE, {"vendor": str(a.public_id), "status": "published"}).text
    assert "ALPHA-1" not in by_vendor
    assert "BETA-2" not in by_vendor
    assert "ALPHA-1" in client.get(QUEUE, {"vendor": str(a.public_id)}).text
    assert "BETA-2" not in client.get(QUEUE, {"vendor": str(a.public_id)}).text
    published = client.get(QUEUE, {"status": TranslationStatus.PUBLISHED}).text
    assert "BETA-2" in published
    assert "ALPHA-1" not in published
    assert "ALPHA-1" in client.get(QUEUE, {"language": language}).text
    # a language that is not a choice (the source one) is ignored, like any unknown value
    assert "ALPHA-1" in client.get(QUEUE, {"language": translations.source_language()}).text


def test_pagination_and_query_count(client: Client) -> None:
    language = other_language()
    for n in range(30):
        make(f"PAGE-{n:02d}", language)
    sign_in(client, "catalog")
    with CaptureQueriesContext(connection) as page_one:
        first = client.get(QUEUE)
    second = client.get(QUEUE, {"page": 2})
    assert len(PRODUCT_LINK.findall(first.text)) == 25
    assert len(PRODUCT_LINK.findall(second.text)) == 5
    assert "page=2" in first.text
    assert len(page_one) <= 25  # session and role lookups, count, one page: not one per row
