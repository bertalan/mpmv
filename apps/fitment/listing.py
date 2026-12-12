"""The garage as a listing predicate (FIT.8 1/n, spec 17 §17.5.1 and §17.5.2).

Registered on the catalog's listing predicate registry from `FitmentConfig.ready()`. With an
active garage vehicle, a listing keeps the products that `fit` or need a `check`, the
`always_visible` ones (universal, or a category with no fitment) and the exact identifier matches
of a search; `no` and `unknown` products are left out. It is a filter on the queryset: it never
orders. The SQL below is `engine.answer` read the other way (the engine stays the reference; the
parity test compares them).
"""

from collections.abc import Collection
from typing import cast

from django.db.models import Count, Exists, OuterRef, Q, QuerySet
from django.http import HttpRequest

from apps.catalog.listing_predicates import ListingCounts
from apps.catalog.models import Product

from . import engine, garage_state, services
from .models import FitmentNode, GarageProfile, ProductFitment

_MEMO = "_fitment_listing_profile"


def active_profile(request: HttpRequest) -> engine.Profile | None:
    """The node and year the request's garage has active; None for the generic state (no
    vehicle, none active, or the garage off). The garage never comes from a parameter.

    A listing asks three times (the filter, the counts, the badge): the answer is kept on the
    request, which a listing never changes."""
    if _MEMO not in request.__dict__:
        request.__dict__[_MEMO] = _read_active_profile(request)
    return cast("engine.Profile | None", request.__dict__[_MEMO])


def _read_active_profile(request: HttpRequest) -> engine.Profile | None:
    try:
        account = garage_state.account_garage_on(request)
        vehicle = None if account else services.read_garage(request).active_snapshot()
    except services.FitmentError:
        # No scheme row (migrations not run, or a flushed test database): the garage is off, as
        # in the header (garage_state), so a listing never fails on the garage.
        return None
    if account:
        profile = (
            GarageProfile.objects.filter(user_id=cast(int, request.user.pk), is_active=True)
            .select_related("node")
            .first()
        )
        return None if profile is None else engine.Profile(profile.node.path, profile.year)
    if vehicle is None:
        return None
    root = (
        FitmentNode.objects.filter(depth=1, normalized_name=engine.normalize_name(vehicle["make"]))
        .order_by("path")
        .first()
    )
    child = (
        None
        if root is None
        else root.get_children()
        .filter(normalized_name=engine.normalize_name(vehicle["model"]))
        .order_by("path")
        .first()
    )
    if child is None:
        return None
    year = vehicle["year"]
    return engine.Profile(child.path, int(year) if year.isdigit() else None)


def _fits_or_check(profile: engine.Profile) -> Q:
    """Products with an include row at the profile's node, above it, or below it, in a year that
    is not excluded for the profile, and no exclusion at or above the node in the profile's year."""
    path = profile.node_path
    step = engine.STEP_LENGTH
    covering = Q(node_path__in=[path[:end] for end in range(step, len(path) + 1, step)])
    year = profile.year
    in_year = (
        Q(years__isnull=True) if year is None else Q(years__isnull=True) | Q(years__contains=year)
    )
    rows = ProductFitment.objects.filter(product=OuterRef("pk"))
    includes = rows.filter(is_exclusion=False).filter(
        covering | Q(node_path__startswith=path), in_year if year is not None else Q()
    )
    excluded = rows.filter(is_exclusion=True).filter(covering, in_year)
    return Q(fitment_state__mode=engine.SPECIFIC) & Exists(includes) & ~Exists(excluded)


def _visible(profile: engine.Profile, keep: Collection[int]) -> Q:
    relevant = services.relevant_category_ids()
    visible = (
        Q(fitment_state__always_visible=True)
        | Q(fitment_state__mode=engine.UNIVERSAL)
        | (Q(fitment_state__isnull=True) & ~Q(category_id__in=relevant))
        | _fits_or_check(profile)
    )
    if keep:
        visible |= Q(pk__in=list(keep))
    return visible


def listing_predicate(
    products: "QuerySet[Product]", request: HttpRequest, keep: Collection[int]
) -> "QuerySet[Product]":
    profile = active_profile(request)
    if profile is None:
        return products
    return products.filter(_visible(profile, keep))


def listing_counter(
    products: "QuerySet[Product]", request: HttpRequest, keep: Collection[int]
) -> ListingCounts | None:
    """N of M in one aggregate over the un-narrowed products. `unknown` are the products the
    filter hides for want of data: a declaration-less product of a fitment-relevant category (or
    an `undeclared` one), except the exact matches and the `always_visible` ones, which stay."""
    profile = active_profile(request)
    if profile is None:
        return None
    no_data = Q(fitment_state__isnull=True) | Q(fitment_state__mode=engine.UNDECLARED)
    unknown = (
        no_data
        & Q(category_id__in=services.relevant_category_ids())
        & ~Q(pk__in=list(keep))
        & ~Q(
            fitment_state__always_visible=True
        )  # the predicate shows these, so they are not hidden
    )
    found = products.aggregate(
        total=Count("pk"),
        shown=Count("pk", filter=_visible(profile, keep)),
        unknown=Count("pk", filter=unknown),
    )
    return ListingCounts(found["shown"], found["total"], found["unknown"])


def check_pks(pks: Collection[int], request: HttpRequest) -> set[int]:
    """Among `pks`, the products whose answer for the active vehicle is `check` (spec 17 §17.5.1:
    the badge "Check the fit"). The engine is the judge: one query reads the rows of the page."""
    profile = active_profile(request)
    if profile is None or not pks:
        return set()
    rows: dict[int, list[engine.Row]] = {}
    for found in ProductFitment.objects.filter(
        product_id__in=pks, product__fitment_state__mode=engine.SPECIFIC
    ):
        rows.setdefault(found.product_id, []).append(
            engine.Row(found.node_path, found.is_exclusion, found.year_from, found.year_to)
        )
    return {pk for pk, group in rows.items() if engine.check(engine.SPECIFIC, group, profile)}
