"""AI.3 (slice 2): free text and category filters of `GET /api/v1/catalog/search`, combined with
the taxonomy filter, and the products with no published text that are never listed."""

import itertools
from typing import Any

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from apps.api.tests.factories import ApiClientFactory
from apps.api.tests.integration.test_v1_catalog_search import (
    ALLOWED_FIELDS,
    SEARCH,
    ids,
    listed,
    occasion,  # noqa: F401  (fixture)
    search,
    term,
)
from apps.catalog.models import Product
from apps.catalog.tests.factories import (
    CategoryFactory,
    CategoryTranslationFactory,
    ProductFactory,
    ProductTranslationFactory,
)
from apps.core.i18n import primary_language
from apps.core.models import TranslationStatus
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

_numbers = itertools.count(1)


@pytest.fixture
def headers() -> dict[str, str]:
    _, key = ApiClientFactory.create_with_key(vendor=None, scopes=["catalog:read"])
    return {"Authorization": f"Bearer {key}"}


def category(slug: str, parent: Any = None) -> Any:
    node = CategoryFactory.create(parent=parent)
    CategoryTranslationFactory.create(
        category=node, language=primary_language(), slug=slug, name=slug.title(),
        status=TranslationStatus.PUBLISHED,
    )  # fmt: skip
    return node


def test_free_text_finds_products_by_title_best_match_first(
    client: Client, headers: dict[str, str]
) -> None:
    cup = listed(title="Karaoke microphone")
    listed(title="Garden hose")

    response = search(client, headers, q="microphone")

    assert response.status_code == 200, response.content
    assert ids(response) == {str(cup.public_id)}
    assert response.json()["total"] == 1


def test_free_text_finds_a_product_by_sku_and_returns_no_sku(
    client: Client, headers: dict[str, str]
) -> None:
    product = listed(title="Plain thing", sku="ZXQ  90417")

    response = search(client, headers, q="zxq 90417")

    assert ids(response) == {str(product.public_id)}
    assert "ZXQ" not in response.content.decode()


def test_free_text_with_no_match_or_too_short_is_an_empty_list(
    client: Client, headers: dict[str, str]
) -> None:
    listed(title="Karaoke microphone")
    for text in ("nothingmatchesthis", "a", "!!!"):
        response = search(client, headers, q=text)
        assert response.status_code == 200, text
        assert response.json()["items"] == [], text
        assert response.json()["total"] == 0, text


def test_free_text_never_finds_hidden_products_or_vendors(
    client: Client, headers: dict[str, str]
) -> None:
    shown = listed(title="Findable lamp")
    listed(title="Findable lamp draft", status=Product.Status.DRAFT)
    for status in (Vendor.Status.ONBOARDING, Vendor.Status.SUSPENDED, Vendor.Status.CLOSED):
        listed(title="Findable lamp hidden", vendor=VendorFactory.create(status=status))

    response = search(client, headers, q="findable")

    assert ids(response) == {str(shown.public_id)}
    assert response.json()["total"] == 1


def test_category_filter_includes_the_subtree(client: Client, headers: dict[str, str]) -> None:
    audio = category("audio")
    mics = category("mics", parent=audio)
    toys = category("toys")
    in_audio = listed(category=audio)
    in_mics = listed(category=mics)
    listed(category=toys)

    top = search(client, headers, category="audio")
    nested = search(client, headers, category="audio/mics")

    assert ids(top) == {str(in_audio.public_id), str(in_mics.public_id)}
    assert ids(nested) == {str(in_mics.public_id)}


def test_text_category_and_term_combine(
    client: Client,
    headers: dict[str, str],
    occasion: Any,  # noqa: F811
) -> None:
    party = term(occasion, "party")
    audio, toys = category("audio"), category("toys")
    match = listed(party, category=audio, title="Party speaker")
    listed(party, category=toys, title="Party speaker toy")  # wrong category
    listed(category=audio, title="Party speaker plain")  # no term
    listed(party, category=audio, title="Garden hose")  # wrong text

    response = search(
        client, headers, q="speaker", category="audio", taxonomy="occasion", term="party"
    )

    assert response.status_code == 200, response.content
    assert ids(response) == {str(match.public_id)}


def test_an_unknown_category_is_a_404_problem(client: Client, headers: dict[str, str]) -> None:
    category("audio")
    response = search(client, headers, category="nope", q="x")
    assert response.status_code == 404
    assert response["Content-Type"].startswith("application/problem+json")
    assert response.json()["code"] == "category_not_found"


@pytest.mark.parametrize(
    "params",
    [
        {"taxonomy": "occasion", "q": "lamp"},  # taxonomy without term
        {"term": "party", "q": "lamp"},  # term without taxonomy
        {"q": ""},
        {"q": "   "},
        {"q": "x" * 101},
        {"category": "Bad Slug"},
        {"category": "a//b"},
        {"language": "en"},  # a language alone is no filter
    ],
)
def test_invalid_combinations_are_a_422_problem(
    client: Client, headers: dict[str, str], params: dict[str, Any]
) -> None:
    response = search(client, headers, **params)
    assert response.status_code == 422, (params, response.content)
    assert response["Content-Type"].startswith("application/problem+json")


def test_a_product_with_no_published_text_is_not_listed_and_never_shows_its_sku(
    client: Client,
    headers: dict[str, str],
    occasion: Any,  # noqa: F811
) -> None:
    party = term(occasion, "party")
    shown = listed(party, title="Has text")
    bare = ProductFactory.create(
        vendor=shown.vendor, status=Product.Status.PUBLISHED, sku="SECRET-SKU-77"
    )
    drafted = ProductFactory.create(
        vendor=shown.vendor, status=Product.Status.PUBLISHED, sku="DRAFT-SKU-88"
    )
    ProductTranslationFactory.create(
        product=drafted, language=primary_language(), title="Draft text",
        slug="draft-text", status=TranslationStatus.REVIEWED,
    )  # fmt: skip
    bare.terms.add(party)
    drafted.terms.add(party)

    by_term = search(client, headers, taxonomy="occasion", term="party")
    by_text = search(client, headers, q="secret sku 77")

    assert ids(by_term) == {str(shown.public_id)}
    assert by_term.json()["total"] == 1
    assert by_text.json()["items"] == []
    for response in (by_term, by_text):
        assert "SECRET" not in response.content.decode()
        assert "DRAFT-SKU" not in response.content.decode()


def test_items_carry_only_the_allow_listed_fields(client: Client, headers: dict[str, str]) -> None:
    listed(title="Allowlisted lamp")
    items = search(client, headers, q="allowlisted").json()["items"]
    assert items
    assert set(items[0]) == ALLOWED_FIELDS


def test_the_query_count_does_not_grow_with_the_results(
    client: Client,
    headers: dict[str, str],
    occasion: Any,  # noqa: F811
) -> None:
    party = term(occasion, "party")
    audio = category("audio")
    listed(party, category=audio, title="Counted lamp")

    def count() -> int:
        with CaptureQueriesContext(connection) as queries:
            response = search(
                client, headers, q="counted", category="audio", taxonomy="occasion", term="party"
            )
        assert response.status_code == 200
        return len(queries)

    count()  # warm the caches
    one = count()
    for _ in range(7):
        listed(party, category=audio, title="Counted lamp")
    many = count()

    assert many == one
    assert many <= 25


def test_it_still_needs_the_catalog_read_scope(client: Client) -> None:
    assert client.get(SEARCH, {"q": "lamp"}).status_code == 401
    _, key = ApiClientFactory.create_with_key(vendor=None, scopes=["events:read"])
    assert (
        client.get(SEARCH, {"q": "lamp"}, headers={"Authorization": f"Bearer {key}"}).status_code
        == 403
    )
