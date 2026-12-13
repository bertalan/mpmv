"""FIT.8 1/n: the garage predicate on listings and search (spec 17 §17.5.1, §17.5.2).

`fits` and `check` products, `always_visible` ones and exact identifier matches stay; `no` and
`unknown` are filtered; the order of the survivors is the listing's own.
"""

from typing import Any

import pytest
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory

from apps.accounts.tests.factories import UserFactory
from apps.catalog import search_page, services
from apps.catalog.listings import ListingParams
from apps.catalog.models import Product, ProductStatus
from apps.catalog.tests.factories import CategoryFactory
from apps.catalog.tests.factories import ProductFactory as _ProductFactory
from apps.core.audit import AuditContext
from apps.fitment import engine, garage
from apps.fitment import services as services_fitment
from apps.fitment.listing import listing_predicate
from apps.fitment.models import FitmentCategory, FitmentScheme
from apps.fitment.tests.factories import (
    FitmentNodeFactory,
    GarageProfileFactory,
    ProductFitmentFactory,
    ProductFitmentStateFactory,
)
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db


class ProductFactory:
    """Listed products: published, of one active vendor."""

    @staticmethod
    def create(**kwargs: Any) -> Product:
        kwargs.setdefault("status", ProductStatus.PUBLISHED)
        kwargs.setdefault("vendor", VendorFactory.create(status=Vendor.Status.ACTIVE))
        return _ProductFactory.create(**kwargs)


@pytest.fixture
def tree() -> dict[str, Any]:
    make = FitmentNodeFactory.create(name="Acme")
    other = FitmentNodeFactory.create(name="Zeta")
    return {
        "make": make,
        "m1": FitmentNodeFactory.create(name="Roadster", parent=make),
        "m2": FitmentNodeFactory.create(name="Tourer", parent=make),
        "other": FitmentNodeFactory.create(name="Comet", parent=other),
    }


@pytest.fixture
def relevant() -> Any:
    category = CategoryFactory.create()
    FitmentCategory.objects.create(category=category)
    return category


def _request(vehicle: garage.Vehicle | None = None, *, active: int | None = 0) -> Any:
    request = RequestFactory().get("/")
    request.user = AnonymousUser()
    if vehicle is not None:
        value = garage.Garage((vehicle,), active)
        request.COOKIES[garage.COOKIE_NAME] = garage.dumps(value)
    return request


ROADSTER = garage.Vehicle("Acme", "Roadster", "")


def _declare(
    category: Any, node: Any, *, exclusion: bool = False, years: Any = None, **extra: Any
) -> Product:
    product = ProductFactory.create(category=category, **extra)
    state = ProductFitmentStateFactory.create(product=product, mode=engine.SPECIFIC)
    assert state.mode == engine.SPECIFIC
    ProductFitmentFactory.create(product=product, node=node, is_exclusion=exclusion, years=years)
    return product


def _listed(request: Any, **kwargs: Any) -> list[int]:
    return [p.pk for p in services.listing_products(request=request, **kwargs)]


def test_a_garage_keeps_fits_check_and_always_visible_and_hides_no_and_unknown(
    tree: dict[str, Any], relevant: Any
) -> None:
    fits = _declare(relevant, tree["m1"])
    whole_make = _declare(relevant, tree["make"])
    no = _declare(relevant, tree["other"])
    sibling = _declare(relevant, tree["m2"])
    unknown = ProductFactory.create(category=relevant)
    universal = ProductFactory.create(category=relevant)
    ProductFitmentStateFactory.create(product=universal, mode=engine.UNIVERSAL)
    unrelated = ProductFactory.create()  # a category with no fitment meaning
    listed = _listed(_request(ROADSTER))
    assert {fits.pk, whole_make.pk, universal.pk, unrelated.pk} <= set(listed)
    assert not {no.pk, sibling.pk, unknown.pk} & set(listed)


def test_a_row_below_the_profile_is_a_check_and_stays(tree: dict[str, Any], relevant: Any) -> None:
    variant = FitmentNodeFactory.create(name="Variant 1", parent=tree["m1"])
    product = _declare(relevant, variant)
    assert _listed(_request(ROADSTER)) == [product.pk]


def test_an_exclusion_at_or_above_the_node_hides_the_product(
    tree: dict[str, Any], relevant: Any
) -> None:
    excluded = _declare(relevant, tree["make"])
    ProductFitmentFactory.create(product=excluded, node=tree["m1"], is_exclusion=True)
    kept = _declare(relevant, tree["make"])
    ProductFitmentFactory.create(product=kept, node=tree["m2"], is_exclusion=True)
    assert _listed(_request(ROADSTER)) == [kept.pk]


def test_years_decide_with_a_year_and_leave_a_check_without_one(
    tree: dict[str, Any], relevant: Any
) -> None:
    services_fitment.save_scheme(
        {"year_enabled": True}, ctx=AuditContext(actor_label="system:test", source="system")
    )
    from psycopg.types.range import Range

    product = _declare(relevant, tree["m1"], years=Range(2016, 2022))
    assert _listed(_request(garage.Vehicle("Acme", "Roadster", "2019"))) == [product.pk]
    assert _listed(_request(garage.Vehicle("Acme", "Roadster", "2010"))) == []
    assert _listed(_request(ROADSTER)) == [product.pk]  # no year: the product needs a check


def test_no_garage_or_generic_state_changes_nothing(tree: dict[str, Any], relevant: Any) -> None:
    _declare(relevant, tree["other"])
    ProductFactory.create(category=relevant)
    everything = _listed(None)
    assert len(everything) == 2
    assert _listed(_request()) == everything
    assert _listed(_request(ROADSTER, active=None)) == everything
    assert _listed(_request(garage.Vehicle("Nobody", "Unknown", ""))) == everything


def test_a_missing_scheme_row_is_the_generic_state_not_an_error(
    tree: dict[str, Any], relevant: Any
) -> None:
    ProductFactory.create(category=relevant)
    FitmentScheme.objects.all().delete()
    assert len(_listed(_request(ROADSTER))) == 1


def test_a_missing_scheme_row_is_the_generic_state_for_a_signed_in_customer_too(
    tree: dict[str, Any], relevant: Any
) -> None:
    user = UserFactory.create()
    GarageProfileFactory.create(user=user, node=tree["m1"], is_active=True)
    _declare(relevant, tree["m1"])
    _declare(relevant, tree["other"])
    FitmentScheme.objects.all().delete()
    request = RequestFactory().get("/")
    request.user = user
    assert len(_listed(request)) == 2


def test_the_survivors_keep_the_listing_order(tree: dict[str, Any], relevant: Any) -> None:
    products = [_declare(relevant, tree["m1"]) for _ in range(3)]
    _declare(relevant, tree["other"])
    unfiltered = _listed(None)
    expected = [pk for pk in unfiltered if pk in {p.pk for p in products}]
    assert _listed(_request(ROADSTER)) == expected
    assert str(services.listing_products(request=_request(ROADSTER)).query).count("ORDER BY") == 1


def test_the_signed_in_active_profile_filters(tree: dict[str, Any], relevant: Any) -> None:
    user = UserFactory.create()
    GarageProfileFactory.create(user=user, node=tree["m1"], is_active=True)
    fits = _declare(relevant, tree["m1"])
    _declare(relevant, tree["other"])
    request = RequestFactory().get("/")
    request.user = user
    assert _listed(request) == [fits.pk]


def test_search_keeps_an_exact_mpn_match_that_does_not_fit(
    tree: dict[str, Any], relevant: Any
) -> None:
    hidden = _declare(relevant, tree["other"], mpn="AB-1234")
    shown = _declare(relevant, tree["m1"], mpn="AB-9999")
    results = search_page.product_results(
        "AB-1234", "en", ListingParams(), per_page=24, request=_request(ROADSTER)
    )
    assert [p.pk for p in results.products] == [hidden.pk]
    assert shown.pk not in [p.pk for p in results.products]


def test_the_garage_predicate_is_registered_by_fitment() -> None:
    from apps.catalog import listing_predicates

    assert "fitment" in listing_predicates.registered_listing_predicates()


def test_the_predicate_is_a_pure_narrowing_of_the_given_queryset(
    tree: dict[str, Any], relevant: Any
) -> None:
    fits = _declare(relevant, tree["m1"])
    _declare(relevant, tree["other"])
    narrowed = listing_predicate(Product.objects.all(), _request(ROADSTER), [])
    assert list(narrowed.values_list("pk", flat=True)) == [fits.pk]


def _page_view(request: Any) -> int:
    page = services.listing_page(services.NO_SCOPE, ListingParams(), "en", request=request)
    return len(page.products)


def _search_view(request: Any) -> int:
    results = search_page.product_results(
        "AB-1234", "en", ListingParams(), per_page=24, request=request
    )
    return len(results.products)


def _signed_in(tree: dict[str, Any]) -> Any:
    user = UserFactory.create()
    GarageProfileFactory.create(user=user, node=tree["m1"], is_active=True)
    request = RequestFactory().get("/")
    request.user = user
    return request


@pytest.mark.parametrize("view", [_page_view, _search_view], ids=["listing", "search"])
@pytest.mark.parametrize("signed_in", [False, True], ids=["cookie", "profile"])
def test_the_predicate_has_a_constant_query_budget(
    tree: dict[str, Any], relevant: Any, view: Any, signed_in: bool
) -> None:
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    request = _signed_in(tree) if signed_in else _request(ROADSTER)

    def queries(count: int) -> int:
        for _ in range(count):
            _declare(relevant, tree["m1"], mpn="AB-1234")
        with CaptureQueriesContext(connection) as captured:
            assert view(request) >= 1
        return len(captured)

    queries(1)  # warm the process-wide caches
    few = queries(2)
    many = queries(8)
    assert many == few  # the Exists filter is one query shape, whatever the product count
    # Measured: the listing runs 7 (the profile or cookie lookup, the scheme, the relevant
    # categories, the filter's page and count, the aggregate and the badge rows); the search 12
    # (the FTS ranking and the exact-identifier lookups on top). Raise it only with a reason.
    assert few <= (7 if view is _page_view else 12)


def test_the_garage_cookie_can_never_share_a_cached_listing() -> None:
    """Listings differ per visitor under a garage (FIT.8). No page cache stores them today; the
    day one does (SEO.6, FIT.12), the garage cookie must bypass or key it. This fails then, so
    the rule cannot be forgotten."""
    from importlib import import_module

    from django.conf import settings

    cache_middleware = [
        m for m in settings.MIDDLEWARE if "PageCache" in m or "CacheMiddleware" in m
    ]
    bypass = getattr(settings, "PAGE_CACHE_BYPASS_COOKIES", None)
    if cache_middleware:
        assert bypass is not None
        assert garage.COOKIE_NAME in bypass
        # SEO.6: the middleware's effective bypass list (setting plus constants) is the truth.
        for path in cache_middleware:
            module_path, _, name = path.rpartition(".")
            effective = getattr(getattr(import_module(module_path), name), "_bypass_cookies", None)
            if effective is not None:
                assert garage.COOKIE_NAME in effective()
    if bypass is not None:
        assert garage.COOKIE_NAME in bypass
