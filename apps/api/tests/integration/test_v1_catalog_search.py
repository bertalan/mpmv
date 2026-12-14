"""AI.3 (slice 1): `GET /api/v1/catalog/search`, read-only product search by taxonomy term.

Only products a visitor may see (published, of an active vendor) are returned, with an
allow-listed set of fields: no vendor identifier, no stock, no cost, no staff data. The
operation is paginated, validates its input, needs the `catalog:read` scope and counts against
the key's rate limit like every operation.
"""

import itertools
from typing import Any

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from apps.api.tests.factories import ApiClientFactory
from apps.catalog.models import Product
from apps.catalog.tests.factories import (
    ProductFactory,
    ProductTranslationFactory,
    TaxonomyFactory,
    TaxonomyTranslationFactory,
    TermFactory,
    TermTranslationFactory,
)
from apps.core.i18n import primary_language
from apps.core.models import TranslationStatus
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory
from tests.i18n import other_language

pytestmark = pytest.mark.django_db

SEARCH = "/api/v1/catalog/search"
ALLOWED_FIELDS = {"public_id", "title", "url", "seller", "price", "price_note"}
_numbers = itertools.count(1)


@pytest.fixture
def headers() -> dict[str, str]:
    _, key = ApiClientFactory.create_with_key(vendor=None, scopes=["catalog:read"])
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture
def occasion() -> Any:
    taxonomy = TaxonomyFactory.create()
    TaxonomyTranslationFactory.create(
        taxonomy=taxonomy, language=primary_language(), slug="occasion"
    )
    TaxonomyTranslationFactory.create(
        taxonomy=taxonomy, language=other_language(), slug="occasione"
    )
    return taxonomy


def term(taxonomy: Any, slug: str, parent: Any = None, slug_other: str | None = None) -> Any:
    node = TermFactory.create(taxonomy=taxonomy, parent=parent)
    TermTranslationFactory.create(term=node, language=primary_language(), slug=slug)
    if slug_other:
        TermTranslationFactory.create(term=node, language=other_language(), slug=slug_other)
    return node


def listed(*terms: Any, title: str | None = None, **kwargs: Any) -> Product:
    """A published product of an active vendor with a published text, tagged with `terms`."""
    kwargs.setdefault(
        "vendor", VendorFactory.create(status=Vendor.Status.ACTIVE, sells_online=True)
    )
    kwargs.setdefault("status", Product.Status.PUBLISHED)
    product = ProductFactory.create(**kwargs)
    n = next(_numbers)
    for language in (primary_language(), other_language()):
        ProductTranslationFactory.create(
            product=product,
            language=language,
            title=title or f"Item {n}",
            slug=f"item-{n}-{language}",
            status=TranslationStatus.PUBLISHED,
        )
    product.terms.add(*terms)
    return product


def search(client: Client, headers: dict[str, str], **params: Any) -> Any:
    return client.get(SEARCH, params, headers=headers)


def ids(response: Any) -> set[str]:
    return {item["public_id"] for item in response.json()["items"]}


def test_it_finds_the_products_of_a_term_and_of_its_children(
    client: Client, headers: dict[str, str], occasion: Any
) -> None:
    party = term(occasion, "party")
    karaoke = term(occasion, "karaoke", parent=party)
    wedding = term(occasion, "wedding")
    on_party, on_karaoke, on_wedding = listed(party), listed(karaoke), listed(wedding)

    response = search(client, headers, taxonomy="occasion", term="party")

    assert response.status_code == 200, response.content
    assert ids(response) == {str(on_party.public_id), str(on_karaoke.public_id)}
    assert str(on_wedding.public_id) not in ids(response)
    body = response.json()
    assert (body["total"], body["page"], body["page_count"]) == (2, 1, 1)
    # A child is named by its slug path from the top of its tree.
    nested = search(client, headers, taxonomy="occasion", term="party/karaoke")
    assert ids(nested) == {str(on_karaoke.public_id)}


def test_only_published_products_of_active_vendors_are_returned(
    client: Client, headers: dict[str, str], occasion: Any
) -> None:
    party = term(occasion, "party")
    shown = listed(party)
    listed(party, status=Product.Status.DRAFT)
    listed(party, status=Product.Status.RETIRED)
    for status in (
        Vendor.Status.ONBOARDING,
        Vendor.Status.SUSPENDED,
        Vendor.Status.CLOSED,
    ):
        listed(party, vendor=VendorFactory.create(status=status))

    response = search(client, headers, taxonomy="occasion", term="party")

    assert ids(response) == {str(shown.public_id)}
    assert response.json()["total"] == 1


def test_a_vendor_key_sees_the_same_public_data(client: Client, occasion: Any) -> None:
    party = term(occasion, "party")
    product = listed(party)
    other = listed(party)
    _, key = ApiClientFactory.create_with_key(vendor=product.vendor, scopes=["catalog:read"])
    response = search(client, {"Authorization": f"Bearer {key}"}, taxonomy="occasion", term="party")
    assert ids(response) == {str(product.public_id), str(other.public_id)}


def test_each_item_carries_only_the_allow_listed_fields(
    client: Client, headers: dict[str, str], occasion: Any
) -> None:
    party = term(occasion, "party")
    product = listed(party, title="Party hat")

    items = search(client, headers, taxonomy="occasion", term="party").json()["items"]

    assert len(items) == 1
    assert set(items[0]) == ALLOWED_FIELDS
    assert items[0]["title"] == "Party hat"
    assert items[0]["url"].startswith("/")
    assert f"-{primary_language()}" in items[0]["url"]
    raw = str(items[0])
    for private in (product.vendor.public_id, product.vendor.slug, product.sku):
        assert str(private) not in raw


def test_texts_follow_the_language_parameter(
    client: Client, headers: dict[str, str], occasion: Any
) -> None:
    party = term(occasion, "party", slug_other="festa")
    product = listed(party)
    row = product.translations.get(language=other_language())
    row.title = "Cappello"
    row.save()

    response = search(
        client, headers, taxonomy="occasione", term="festa", language=other_language()
    )

    assert response.status_code == 200, response.content
    assert [i["title"] for i in response.json()["items"]] == ["Cappello"]


def test_results_are_paginated_newest_first(
    client: Client, headers: dict[str, str], occasion: Any
) -> None:
    party = term(occasion, "party")
    products = [listed(party) for _ in range(5)]
    newest_first = [str(p.public_id) for p in reversed(products)]

    first = search(client, headers, taxonomy="occasion", term="party", per_page=2).json()
    last = search(client, headers, taxonomy="occasion", term="party", per_page=2, page=3).json()
    beyond = search(client, headers, taxonomy="occasion", term="party", per_page=2, page=4)

    assert [i["public_id"] for i in first["items"]] == newest_first[:2]
    assert (first["total"], first["page_count"], first["per_page"]) == (5, 3, 2)
    assert [i["public_id"] for i in last["items"]] == newest_first[4:]
    assert beyond.status_code == 200
    assert beyond.json()["items"] == []


def test_an_unknown_taxonomy_or_term_is_a_404_problem(
    client: Client, headers: dict[str, str], occasion: Any
) -> None:
    term(occasion, "party")
    for params in (
        {"taxonomy": "nope", "term": "party"},
        {"taxonomy": "occasion", "term": "nope"},
        {"taxonomy": "occasion", "term": "party/nope"},
    ):
        response = search(client, headers, **params)
        assert response.status_code == 404, params
        assert response["Content-Type"].startswith("application/problem+json")


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"taxonomy": "occasion"},
        {"term": "party"},
        {"taxonomy": "occasion", "term": ""},
        {"taxonomy": "Occasion", "term": "party"},
        {"taxonomy": "occasion", "term": "party//x"},
        {"taxonomy": "occasion", "term": "../etc"},
        {"taxonomy": "occasion", "term": "x" * 500},
        {"taxonomy": "occasion", "term": "party", "page": 0},
        {"taxonomy": "occasion", "term": "party", "page": "x"},
        {"taxonomy": "occasion", "term": "party", "page": 10**12},
        {"taxonomy": "occasion", "term": "party", "per_page": 0},
        {"taxonomy": "occasion", "term": "party", "per_page": 51},
        {"taxonomy": "occasion", "term": "party", "language": "xx"},
    ],
)
def test_invalid_input_is_a_422_problem(
    client: Client, headers: dict[str, str], occasion: Any, params: dict[str, Any]
) -> None:
    term(occasion, "party")
    response = search(client, headers, **params)
    assert response.status_code == 422, (params, response.content)
    assert response["Content-Type"].startswith("application/problem+json")


def test_it_needs_a_key_with_the_catalog_read_scope(client: Client, occasion: Any) -> None:
    party = term(occasion, "party")
    listed(party)
    params = {"taxonomy": "occasion", "term": "party"}
    assert client.get(SEARCH, params).status_code == 401
    _, key = ApiClientFactory.create_with_key(vendor=None, scopes=["events:read"])
    wrong = client.get(SEARCH, params, headers={"Authorization": f"Bearer {key}"})
    assert wrong.status_code == 403


def test_it_is_read_only(client: Client, headers: dict[str, str], occasion: Any) -> None:
    term(occasion, "party")
    response = client.post(SEARCH, {}, content_type="application/json", headers=headers)
    assert response.status_code == 405


def test_the_query_count_does_not_grow_with_the_results(
    client: Client, headers: dict[str, str], occasion: Any
) -> None:
    party = term(occasion, "party")
    listed(party)
    search(client, headers, taxonomy="occasion", term="party")  # warm the caches

    def count() -> int:
        with CaptureQueriesContext(connection) as queries:
            response = search(client, headers, taxonomy="occasion", term="party")
        assert response.status_code == 200
        return len(queries)

    one = count()
    for _ in range(7):
        listed(party)
    many = count()

    assert many == one
    assert many <= 25
