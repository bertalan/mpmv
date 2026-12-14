"""Read-only catalog search of API v1 (AI.3, slice 1): products by taxonomy term.

A thin adapter over the CAT.8 listing query (`services.listing_page`), so an agent sees exactly
what a visitor sees in a term listing: published products of active vendors only, newest first,
with the term's subtree included. The answer is an allow-listed set of public fields: no vendor
identifier, stock, cost or staff data. Input is validated before any query runs.
"""

from decimal import Decimal
from typing import Annotated, Any

from django.http import HttpRequest
from ninja import Query, Router, Schema
from pydantic import Field

from apps.api.v1.errors import ApiProblem
from apps.catalog import listings, services
from apps.seo import seller
from apps.tax.prices import PriceUnavailable, consumer_price

from .catalog import READ, LanguageQuery
from .security import ApiKey

router = Router(tags=["catalog"])

PER_PAGE_DEFAULT = 24
PER_PAGE_MAX = 50
PAGE_MAX = 100_000

# The shapes of `listings` slugs: one segment, and a path of segments from the top of a tree.
_SEGMENT = r"[a-z0-9]+(?:[-_][a-z0-9]+)*"


class SearchQuery(LanguageQuery):
    taxonomy: str = Field(
        pattern=rf"^{_SEGMENT}$",
        max_length=100,
        description="Slug of a filterable taxonomy in `language`, e.g. occasion.",
    )
    term: str = Field(
        pattern=rf"^{_SEGMENT}(?:/{_SEGMENT})*$",
        max_length=255,
        description="Slug path of the term from the top of its tree, e.g. party or party/karaoke. "
        "The products of its child terms are included.",
    )
    page: int = Field(1, ge=1, le=PAGE_MAX)
    per_page: int = Field(PER_PAGE_DEFAULT, ge=1, le=PER_PAGE_MAX)


class SearchHitOut(Schema):
    public_id: str
    title: str
    url: str | None = Field(description="Path of the product page, in the language of the text.")
    seller: str | None = Field(
        description="The vendor's public seller name; null when it has none that may be shown."
    )
    price: Decimal | None = Field(
        description="The consumer price as the shop shows it (TAX.12); null for a product on "
        "request or when no price can be shown."
    )
    price_note: str = ""


class SearchOut(Schema):
    total: int
    page: int
    per_page: int
    page_count: int
    items: list[SearchHitOut]


def _hit(card: services.ProductCard, request: HttpRequest) -> dict[str, Any]:
    price = None
    if card.price is not None and card.vendor is not None:
        try:
            price = consumer_price(
                card.price, card.fiscal_category, vendor=card.vendor, request=request
            )
        except PriceUnavailable:
            price = None
    return {
        "public_id": str(card.public_id),
        "title": card.title,
        "url": card.url,
        "seller": seller.public_name(card.vendor) if card.vendor is not None else None,
        "price": None if price is None else price.amount,
        "price_note": "" if price is None else price.note,
    }


@router.get(
    "/search",
    response=SearchOut,
    auth=ApiKey(READ),
    summary="Search products by taxonomy term",
)
def search_products(request: HttpRequest, query: Annotated[SearchQuery, Query()]) -> dict[str, Any]:
    """The public products tagged with a taxonomy term or any term below it, newest first and
    paginated. Only published products of active vendors are listed; an unknown taxonomy or
    term is a 404. A page past the last one is an empty list."""
    language = query.language
    if query.taxonomy not in services.listing_term_keys(language):
        raise _not_found()
    params = listings.ListingParams(terms=((query.taxonomy, (query.term,)),), page=query.page)
    found = services.listing_page(services.NO_SCOPE, params, language, per_page=query.per_page)
    if found.unknown:
        raise _not_found()
    cards = services.product_cards(found.products, language)
    window = found.window
    return {
        "total": window.total,
        "page": window.page,
        "per_page": window.per_page,
        "page_count": window.page_count,
        "items": [_hit(card, request) for card in cards],
    }


def _not_found() -> ApiProblem:
    return ApiProblem(404, code="term_not_found", detail="No such taxonomy or term.")
