"""FIT.8 3/n: the garage predicate in the CMS.10 product grid (spec 17 §17.5.1, §17.5.2).

The grid takes the registered listing predicates through the catalog (cms never imports
fitment): an active garage narrows it, never reorders it, the `check` badge shows on its tiles,
the page graph stays generic (no garage in JSON-LD), and the query count does not grow.
"""

from decimal import Decimal
from typing import Any

import pytest
from bs4 import BeautifulSoup
from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.test import Client, RequestFactory
from django.test.utils import CaptureQueriesContext

from apps.catalog import services as catalog
from apps.catalog.models import Product
from apps.catalog.tests.factories import (
    CategoryFactory,
    TaxonomyFactory,
    TaxonomyTranslationFactory,
    TermFactory,
    TermTranslationFactory,
)
from apps.cms.blocks import ProductGridBlock
from apps.cms.services import SeedReport
from apps.cms.tests.integration.test_product_grid import (
    PUBLISHED,
    _grid,
    _home,
    _titles,
    listed,
)
from apps.core.i18n import primary_language
from apps.fitment import engine, garage
from apps.fitment.models import FitmentCategory
from apps.fitment.tests.factories import (
    FitmentNodeFactory,
    ProductFitmentFactory,
    ProductFitmentStateFactory,
)

pytestmark = pytest.mark.django_db

ROADSTER = garage.Vehicle("Acme", "Roadster", "")


@pytest.fixture
def tree() -> dict[str, Any]:
    make = FitmentNodeFactory.create(name="Acme")
    return {
        "m1": FitmentNodeFactory.create(name="Roadster", parent=make),
        "other": FitmentNodeFactory.create(
            name="Comet", parent=FitmentNodeFactory.create(name="Zeta")
        ),
    }


@pytest.fixture
def term() -> Any:
    taxonomy = TaxonomyFactory.create(code="grid-fit", has_landing=True)
    TaxonomyTranslationFactory.create(
        taxonomy=taxonomy, name="Grid fit", slug="grid-fit", status=PUBLISHED
    )
    found = TermFactory.create(taxonomy=taxonomy)
    TermTranslationFactory.create(term=found, name="Parts", slug="parts", status=PUBLISHED)
    return found


@pytest.fixture
def relevant() -> Any:
    category = CategoryFactory.create()
    FitmentCategory.objects.create(category=category)
    return category


def _declare(title: str, node: Any, category: Any, term: Any, **kwargs: Any) -> Product:
    product = listed(title, category=category, **kwargs)
    product.terms.add(term)
    ProductFitmentStateFactory.create(product=product, mode=engine.SPECIFIC)
    ProductFitmentFactory.create(product=product, node=node)
    return product


def _request(vehicle: garage.Vehicle | None) -> Any:
    request = RequestFactory().get("/")
    request.user = AnonymousUser()
    if vehicle is not None:
        request.COOKIES[garage.COOKIE_NAME] = garage.dumps(garage.Garage((vehicle,), 0))
    return request


def _page_titles(term: Any, vehicle: garage.Vehicle | None, limit: int = 8) -> list[str]:
    home = _home()
    home.body = [_grid("term", term, limit=limit, see_all=False)]
    home.save_revision().publish()
    client = Client()
    if vehicle is not None:
        client.cookies[garage.COOKIE_NAME] = garage.dumps(garage.Garage((vehicle,), 0))
    response = client.get(home.url)
    return _titles(BeautifulSoup(response.content, "html.parser"))


def test_a_garage_narrows_the_grid_and_keeps_the_newest_first_order(
    seeded: SeedReport, tree: dict[str, Any], relevant: Any, term: Any
) -> None:
    older = _declare("Fits older", tree["m1"], relevant, term)
    _declare("Does not fit", tree["other"], relevant, term)
    newer = _declare("Fits newer", tree["m1"], relevant, term)
    listed("No data", category=relevant).terms.add(term)  # unknown: hidden under a garage
    listed("Gift card").terms.add(term)  # a category with no fitment meaning
    assert newer.pk > older.pk
    assert _page_titles(term, None) == [
        "Gift card", "No data", "Fits newer", "Does not fit", "Fits older",
    ]  # fmt: skip
    assert _page_titles(term, ROADSTER) == ["Gift card", "Fits newer", "Fits older"]


def test_the_limit_counts_the_products_that_pass_the_garage(
    seeded: SeedReport, tree: dict[str, Any], relevant: Any, term: Any
) -> None:
    for n in range(3):
        _declare(f"Fits {n}", tree["m1"], relevant, term)
    for n in range(4):
        _declare(f"No {n}", tree["other"], relevant, term)  # newer, all hidden
    assert len(_page_titles(term, ROADSTER, limit=2)) == 2


def test_a_check_product_wears_the_badge_and_a_fit_does_not(
    seeded: SeedReport, tree: dict[str, Any], relevant: Any, term: Any
) -> None:
    variant = FitmentNodeFactory.create(name="Variant 1", parent=tree["m1"])
    _declare("Below the model", variant, relevant, term)
    _declare("Exact fit", tree["m1"], relevant, term)
    home = _home()
    home.body = [_grid("term", term, see_all=False)]
    home.save_revision().publish()
    client = Client()
    client.cookies[garage.COOKIE_NAME] = garage.dumps(garage.Garage((ROADSTER,), 0))
    html = BeautifulSoup(client.get(home.url).content, "html.parser")
    badged = [
        tile.get_text(" ", strip=True)
        for tile in html.find_all(class_="product-tile")
        if tile.find(class_="badge--check")
    ]
    assert len(badged) == 1
    assert "Below the model" in badged[0]
    generic = BeautifulSoup(Client().get(home.url).content, "html.parser")
    assert generic.find(class_="badge--check") is None


def test_the_page_graph_never_carries_the_garage(
    seeded: SeedReport, tree: dict[str, Any], relevant: Any, term: Any
) -> None:
    """FIT.12: no garage in any JSON-LD. The ItemList is the generic listing, whoever looks."""
    _declare("Fits", tree["m1"], relevant, term)
    _declare("Does not fit", tree["other"], relevant, term)
    block = ProductGridBlock()
    value = block.to_python(
        {"heading": "Picks", "source": [{"type": "term", "value": term.pk}], "limit": 8}
    )
    nodes = block.graph_nodes(value, {"request": _request(ROADSTER), "page": _home()})
    assert nodes[0]["numberOfItems"] == 2


def test_a_grid_with_a_garage_keeps_a_constant_query_budget(
    seeded: SeedReport, tree: dict[str, Any], relevant: Any, term: Any
) -> None:
    def queries(count: int) -> int:
        for n in range(count):
            _declare(f"Bag {n}", tree["m1"], relevant, term, price_net=Decimal(n + 1))
        request = _request(ROADSTER)
        catalog.product_grid(
            catalog.ListingScope(term=term), primary_language(), limit=24, request=request
        )
        request = _request(ROADSTER)
        with CaptureQueriesContext(connection) as captured:
            grid = catalog.product_grid(
                catalog.ListingScope(term=term), primary_language(), limit=24, request=request
            )
        assert len(grid.cards) >= count
        return len(captured)

    few = queries(2)
    many = queries(8)
    assert many == few
    # Measured: 13 (the products with the filter, their texts, the garage lookups: profile or
    # cookie, scheme, relevant categories, and the badge rows). Raise it only with a reason.
    assert few <= 13


def test_the_garage_cookie_can_never_share_a_cached_grid() -> None:
    """A page with a grid differs per visitor under a garage. The page cache (SEO.6) must bypass
    on the garage cookie; this fails when a cache is configured without it."""
    from importlib import import_module

    from django.conf import settings

    cache_middleware = [
        m for m in settings.MIDDLEWARE if "PageCache" in m or "CacheMiddleware" in m
    ]
    bypass = getattr(settings, "PAGE_CACHE_BYPASS_COOKIES", None)
    if cache_middleware:
        assert bypass is not None
        assert garage.COOKIE_NAME in bypass
        for path in cache_middleware:
            module_path, _, name = path.rpartition(".")
            effective = getattr(getattr(import_module(module_path), name), "_bypass_cookies", None)
            if effective is not None:
                assert garage.COOKIE_NAME in effective()
    if bypass is not None:
        assert garage.COOKIE_NAME in bypass
