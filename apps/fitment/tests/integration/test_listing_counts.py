"""FIT.8 2/n: the "N of M" counts, the unknown count and the check badge (spec 17 §17.5.1)."""

from typing import Any

import pytest

from apps.catalog import search_page, services
from apps.catalog.listing_predicates import listing_counts
from apps.catalog.listings import ListingParams
from apps.catalog.models import Product
from apps.catalog.tests.factories import CategoryFactory
from apps.fitment import engine
from apps.fitment.listing import check_pks
from apps.fitment.models import FitmentCategory
from apps.fitment.tests.factories import FitmentNodeFactory, ProductFitmentStateFactory
from apps.fitment.tests.integration.test_listing_predicate import (
    ROADSTER,
    ProductFactory,
    _declare,
    _request,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def tree() -> dict[str, Any]:
    make = FitmentNodeFactory.create(name="Acme")
    other = FitmentNodeFactory.create(name="Zeta")
    return {
        "make": make,
        "m1": FitmentNodeFactory.create(name="Roadster", parent=make),
        "other": FitmentNodeFactory.create(name="Comet", parent=other),
    }


@pytest.fixture
def relevant() -> Any:
    category = CategoryFactory.create()
    FitmentCategory.objects.create(category=category)
    return category


def _mixed(tree: dict[str, Any], relevant: Any) -> dict[str, Product]:
    return {
        "fits": _declare(relevant, tree["m1"]),
        "check": _declare(relevant, FitmentNodeFactory.create(name="Sport", parent=tree["m1"])),
        "no": _declare(relevant, tree["other"]),
        "unknown": ProductFactory.create(category=relevant),
        "unrelated": ProductFactory.create(),
    }


def test_the_counts_are_n_of_m_with_the_unknown_count(tree: Any, relevant: Any) -> None:
    _mixed(tree, relevant)
    counts = listing_counts(Product.objects.all(), _request(ROADSTER), [])
    assert counts is not None
    assert (counts.shown, counts.total, counts.unknown) == (3, 5, 1)


def test_no_garage_has_no_counts(tree: Any, relevant: Any) -> None:
    _mixed(tree, relevant)
    assert listing_counts(Product.objects.all(), _request(), []) is None


def test_an_exact_match_is_shown_not_unknown(tree: Any, relevant: Any) -> None:
    made = _mixed(tree, relevant)
    keep = [made["unknown"].pk, made["no"].pk]
    counts = listing_counts(Product.objects.all(), _request(ROADSTER), keep)
    assert counts is not None
    assert (counts.shown, counts.total, counts.unknown) == (5, 5, 0)


def test_the_count_equals_the_rows_listed(tree: Any, relevant: Any) -> None:
    _mixed(tree, relevant)
    request = _request(ROADSTER)
    page = services.listing_page(services.NO_SCOPE, ListingParams(), "en", request=request)
    assert page.counts is not None
    assert page.counts.shown == page.window.total == len(page.products)
    assert page.counts.total == 5


def test_the_count_equals_the_rows_listed_on_every_page(tree: Any, relevant: Any) -> None:
    for _ in range(3):
        _declare(relevant, tree["m1"])
    _declare(relevant, tree["other"])
    request = _request(ROADSTER)
    seen = []
    for number in (1, 2):
        page = services.listing_page(
            services.NO_SCOPE, ListingParams(page=number), "en", per_page=2, request=request
        )
        assert page.counts is not None
        assert page.counts.shown == page.window.total == 3  # counted before the page is cut
        assert page.counts.total == 4
        seen.append(len(page.products))
    assert seen == [2, 1]


def test_the_counts_follow_a_catalog_filter(tree: Any, relevant: Any) -> None:
    from apps.vendors.models import Vendor
    from apps.vendors.tests.factories import VendorFactory

    chosen = VendorFactory.create(status=Vendor.Status.ACTIVE)
    _declare(relevant, tree["m1"], vendor=chosen)
    _declare(relevant, tree["other"], vendor=chosen)
    _declare(relevant, tree["m1"])
    _declare(relevant, tree["m1"])
    request = _request(ROADSTER)
    whole = services.listing_page(services.NO_SCOPE, ListingParams(), "en", request=request)
    narrow = services.listing_page(
        services.NO_SCOPE, ListingParams(vendor=chosen.slug), "en", request=request
    )
    assert whole.counts is not None
    assert narrow.counts is not None
    assert (whole.counts.shown, whole.counts.total) == (3, 4)
    assert (narrow.counts.shown, narrow.counts.total) == (1, 2)
    assert narrow.counts.shown == narrow.window.total


def test_an_always_visible_undeclared_product_is_shown_not_unknown(
    tree: Any, relevant: Any
) -> None:
    pinned = ProductFactory.create(category=relevant)
    ProductFitmentStateFactory.create(product=pinned, mode=engine.UNDECLARED, always_visible=True)
    hidden = ProductFactory.create(category=relevant)
    ProductFitmentStateFactory.create(product=hidden, mode=engine.UNDECLARED)
    counts = listing_counts(Product.objects.all(), _request(ROADSTER), [])
    assert counts is not None
    assert (counts.shown, counts.total, counts.unknown) == (1, 2, 1)


def test_the_operators_own_items_get_no_preference(tree: Any, relevant: Any) -> None:
    """P2B art. 7 (spec 17): a product of the operator's own vendor without fitment data in a
    relevant category is hidden and counted unknown exactly like any other vendor's."""
    from apps.core.tests.factories import PlatformOperatorFactory
    from apps.vendors.models import Vendor
    from apps.vendors.tests.factories import VendorFactory

    operator = PlatformOperatorFactory.create(open_ended=True)
    own = VendorFactory.create(
        status=Vendor.Status.ACTIVE,
        legal_name=operator.legal_name,
        vat_number=operator.vat_number,
        country=operator.country,
    )
    mine = ProductFactory.create(category=relevant, vendor=own)
    theirs = ProductFactory.create(category=relevant)
    request = _request(ROADSTER)
    assert [p.pk for p in services.listing_products(request=request)] == []
    counts = listing_counts(Product.objects.all(), request, [])
    assert counts is not None
    assert (counts.shown, counts.total, counts.unknown) == (0, 2, 2)
    assert {mine.pk, theirs.pk} == set(Product.objects.values_list("pk", flat=True))


def test_the_check_badge_marks_only_the_check_products(tree: Any, relevant: Any) -> None:
    made = _mixed(tree, relevant)
    universal = ProductFactory.create(category=relevant)
    ProductFitmentStateFactory.create(product=universal, mode=engine.UNIVERSAL)
    pks = [p.pk for p in made.values()] + [universal.pk]
    assert check_pks(pks, _request(ROADSTER)) == {made["check"].pk}
    assert check_pks(pks, _request()) == set()


def test_cards_carry_the_badge(tree: Any, relevant: Any) -> None:
    made = _mixed(tree, relevant)
    request = _request(ROADSTER)
    page = services.listing_page(services.NO_SCOPE, ListingParams(), "en", request=request)
    assert page.checks == {made["check"].pk}
    cards = services.product_cards(page.products, "en", checks=page.checks)
    flagged = [c for c, p in zip(cards, page.products, strict=True) if c.needs_check]
    assert len(flagged) == 1


def test_search_counts_cover_the_matches_and_keep_the_exact_match(
    tree: Any,
    relevant: Any,
) -> None:
    _declare(relevant, tree["other"], mpn="AB-1234")
    results = search_page.product_results(
        "AB-1234", "en", ListingParams(), per_page=24, request=_request(ROADSTER)
    )
    assert results.counts is not None
    assert (results.counts.shown, results.counts.total, results.counts.unknown) == (1, 1, 0)
    assert results.checks == set()


def test_search_counts_cover_ranked_rows_the_garage_hides(tree: Any, relevant: Any) -> None:
    _declare(relevant, tree["m1"], sku="ZQXW-1")
    _declare(relevant, tree["other"], sku="ZQXW-2")
    ProductFactory.create(category=relevant, sku="ZQXW-3")  # no fitment data: unknown
    results = search_page.product_results(
        "ZQXW", "en", ListingParams(), per_page=24, request=_request(ROADSTER)
    )
    assert results.counts is not None
    assert (results.counts.shown, results.counts.total, results.counts.unknown) == (1, 3, 1)
    assert results.counts.shown == results.window.total == len(results.products)


def test_the_counts_have_a_constant_query_budget(tree: Any, relevant: Any) -> None:
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    trim = FitmentNodeFactory.create(name="Sport", parent=tree["m1"])  # a row below: check

    def queries(count: int) -> int:
        for _ in range(count):
            _declare(relevant, trim)
        with CaptureQueriesContext(connection) as captured:
            page = services.listing_page(
                services.NO_SCOPE, ListingParams(), "en", request=_request(ROADSTER)
            )
            services.product_cards(page.products, "en", checks=page.checks)
        assert page.counts is not None
        assert page.checks
        return len(captured)

    queries(1)  # warm the process-wide caches (the platform operator)
    few = queries(2)
    assert queries(8) == few  # one aggregate and one rows read, whatever the product count
    assert (
        few <= 14
    )  # measured: the filter's queries, count and page, the aggregate, badge rows, cards


def test_the_banner_and_the_card_show_the_figures(tree: Any, relevant: Any) -> None:
    from django.template.loader import render_to_string

    from apps.catalog.listing_predicates import ListingCounts

    request = _request(ROADSTER)
    counts = ListingCounts(3, 5, 1)
    context = {"request": request, "listing_counts": counts}
    banner = render_to_string("components/garage_banner.html", context, request=request)
    assert 'class="garage-banner-counts"' in banner
    card = services.ProductCard(title="t", url=None, price=None, needs_check=True)
    html = render_to_string(
        "catalog/includes/product_card.html", {"card": card, "currency": "EUR"}, request=request
    )
    assert "data-fit-badge" in html
    plain = services.ProductCard(title="t", url=None, price=None)
    assert "data-fit-badge" not in render_to_string(
        "catalog/includes/product_card.html", {"card": plain, "currency": "EUR"}, request=request
    )
