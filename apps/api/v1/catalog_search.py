"""Read-only catalog search of API v1 (AI.3, slices 1 and 2): free text, category, taxonomy term.

A thin adapter over the CAT.8 listing query and the CAT.9 search (`services.search`), so an agent
sees what a visitor sees: published products of active vendors only, with a category's or term's
subtree included; newest first, or best match first with a free-text query. A product with no
published text (in the language or the source language) is not listed: its SKU is never a title.
The answer is an allow-listed set of public fields: no vendor identifier, SKU, stock, cost or
staff data. Input is validated before any query runs.
"""

from decimal import Decimal
from typing import Annotated, Any

from django.db.models import Case, Exists, OuterRef, Value, When
from django.http import HttpRequest
from ninja import Query, Router, Schema
from pydantic import Field

from apps.api.v1.errors import ApiProblem
from apps.catalog import listings, services
from apps.catalog.models import Product, ProductTranslation
from apps.catalog.search_page import QUERY_MAX_LENGTH, clean_query
from apps.core import translations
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
    q: str | None = Field(
        None,
        max_length=QUERY_MAX_LENGTH,
        description="Free text, as in the shop search: a SKU, or words of a title; best match "
        "first. Without it the order is newest first.",
    )
    category: str | None = Field(
        None,
        pattern=rf"^{_SEGMENT}(?:/{_SEGMENT})*$",
        max_length=255,
        description="Slug path of a category from the top of its tree. Its subtree is included.",
    )
    taxonomy: str | None = Field(
        None,
        pattern=rf"^{_SEGMENT}$",
        max_length=100,
        description="Slug of a filterable taxonomy in `language`, e.g. occasion. Needs `term`.",
    )
    term: str | None = Field(
        None,
        pattern=rf"^{_SEGMENT}(?:/{_SEGMENT})*$",
        max_length=255,
        description="Slug path of the term from the top of its tree, e.g. party or party/karaoke. "
        "The products of its child terms are included. Needs `taxonomy`.",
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


def _with_text(products: Any, language: str) -> Any:
    """Only the products with a published text a card can show: in `language`, else the source
    language (`translations.resolve`). Without one a card would fall back to the SKU."""
    published = ProductTranslation.objects.filter(
        product=OuterRef("pk"),
        status=translations.PUBLISHED,
        language__in={language, translations.source_language()},
    )
    return products.filter(Exists(published))


def _by_rank(products: Any, text: str, language: str) -> Any:
    """`products` that match the free text, best match first (CAT.9)."""
    ranked = list(services.search(text, language).values_list("pk", flat=True))
    if not ranked:
        return products.none()
    position = Case(*(When(pk=pk, then=Value(i)) for i, pk in enumerate(ranked)))
    return products.filter(pk__in=ranked).order_by(position)


@router.get(
    "/search",
    response=SearchOut,
    auth=ApiKey(READ),
    summary="Search products by text, category or taxonomy term",
)
def search_products(request: HttpRequest, query: Annotated[SearchQuery, Query()]) -> dict[str, Any]:
    """The public products matching free text (`q`), a category and a taxonomy term (`taxonomy`
    with `term`), all combined, at least one given. Only published products of active vendors
    with a published text are listed. An unknown category, taxonomy or term is a 404. A page past
    the last one is an empty list."""
    language = query.language
    text = clean_query(query.q or "")
    if (query.taxonomy is None) != (query.term is None):
        raise _invalid("`taxonomy` and `term` go together.")
    if not (text or query.category or query.taxonomy):
        raise _invalid("Give `q`, `category` or `taxonomy` with `term`.")
    terms: tuple[tuple[str, tuple[str, ...]], ...] = ()
    if query.taxonomy is not None and query.term is not None:
        if query.taxonomy not in services.listing_term_keys(language):
            raise _not_found("term_not_found", "No such taxonomy or term.")
        terms = ((query.taxonomy, (query.term,)),)
    params = listings.ListingParams(category=query.category, terms=terms, page=query.page)
    resolved = services.resolve_listing_filter(params, language)
    if listings.CATEGORY in resolved.unknown:
        raise _not_found("category_not_found", "No such category.")
    if resolved.unknown:
        raise _not_found("term_not_found", "No such taxonomy or term.")
    products = _with_text(services.listing_products(services.NO_SCOPE, resolved.filters), language)
    if text:
        products = _by_rank(products, text, language)
    window = listings.page_window(total=products.count(), page=query.page, per_page=query.per_page)
    rows: list[Product] = []
    if not window.out_of_range:
        selected = products.select_related("vendor", "brand", "category")
        rows = list(selected[window.offset : window.offset + window.limit])
    cards = services.product_cards(rows, language)
    return {
        "total": window.total,
        "page": window.page,
        "per_page": window.per_page,
        "page_count": window.page_count,
        "items": [_hit(card, request) for card in cards],
    }


def _not_found(code: str, detail: str) -> ApiProblem:
    return ApiProblem(404, code=code, detail=detail)


def _invalid(detail: str) -> ApiProblem:
    return ApiProblem(422, code="invalid_query", detail=detail)
