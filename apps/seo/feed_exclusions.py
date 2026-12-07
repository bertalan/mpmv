"""Staff settings that keep products out of the Google feed (SEO.27).

`set_feed_exclusion` and `clear_feed_exclusion` are the only writers of `FeedExclusion`: platform
staff only, dry-run, one AuditLog entry per change, and the change shows how many products it
touches (`affected_products`). `feed_facts` reads what the pure predicate
`feed_exclusion_engine.feed_exclusion` needs. Wiring the predicate into the per-pair items and
the report is SEO.21.
"""

from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils.translation import gettext as _

from apps.catalog.models import Category, Product, ProductImage
from apps.core.audit import AuditContext, user_context
from apps.core.changeset import ChangeSet
from apps.core.countries import InvalidCountry, normalize_countries
from apps.core.services import audit_changes
from apps.vendors.scoping import is_platform_staff

from . import feed_exclusion_engine as engine
from .models import FeedExclusion

FEED_EXCLUSION_CHANGED = "seo.feedexclusion.changed"
FEED_EXCLUSION_CLEARED = "seo.feedexclusion.cleared"


def _rule(row: FeedExclusion) -> engine.Rule:
    return engine.Rule(row.mode, frozenset(row.countries))


def affected_products(*, category: Category | None, product: Product | None) -> int:
    """How many products the rule reaches: the product itself, or the products whose main
    category is the category or one of its descendants."""
    if product is not None:
        return 1
    if category is None:
        raise ValueError("Give a category or a product.")
    return Product.objects.filter(category__path__startswith=category.path).count()


def _snapshot(row: FeedExclusion | None, affected: int) -> dict[str, Any]:
    return {
        "mode": row.mode if row else None,
        "countries": list(row.countries) if row else [],
        "affected_products": affected if row else 0,
    }


def _key(category: Category | None, product: Product | None) -> str:
    if (category is None) == (product is None):
        raise ValueError("Give exactly one of category and product.")
    return f"category:{category.pk}" if category is not None else f"product:{product.pk}"  # type: ignore[union-attr]


def _guard(actor: Any) -> None:
    if not is_platform_staff(actor):
        raise PermissionDenied(_("Only platform staff can change the feed exclusions."))


def set_feed_exclusion(
    actor: Any,
    *,
    mode: str,
    countries: list[str] | None = None,
    category: Category | None = None,
    product: Product | None = None,
    ctx: AuditContext | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Create or change the rule of a category or a product; nothing is written on `dry_run`."""
    _guard(actor)
    key = _key(category, product)
    if mode not in engine.MODES:
        raise ValidationError(
            _("Unknown feed rule: %(mode)s."), code="unknown_mode", params={"mode": mode}
        )
    try:
        codes = normalize_countries(countries or [])
    except InvalidCountry as error:
        raise ValidationError(
            _("%(country)s is not a country code (two letters, for example DE)."),
            code="invalid_country",
            params={"country": str(error).split(" is not")[0]},
        ) from error
    if mode == engine.COUNTRIES and not codes:
        raise ValidationError(_("Name at least one country."), code="countries_required")
    if mode != engine.COUNTRIES:
        codes = []
    if mode == engine.ALLOW and product is None:
        raise ValidationError(
            _("A category cannot be allowed: remove its rule instead."), code="category_allow"
        )
    lookup = {"category": category} if category is not None else {"product": product}
    existing = FeedExclusion.objects.filter(**lookup).first()
    affected = affected_products(category=category, product=product)
    row = existing or FeedExclusion(**lookup)
    before = _snapshot(existing, affected)
    row.mode, row.countries = mode, codes
    changes = ChangeSet()
    if existing is None:
        changes.create("seo.feedexclusion", key, _snapshot(row, affected))
    else:
        changes.update("seo.feedexclusion", key, before, _snapshot(row, affected))
    if dry_run or changes.is_empty:
        return changes
    row.save()
    audit_changes(changes, ctx=ctx or user_context(actor, ip=None), action=FEED_EXCLUSION_CHANGED)
    return changes


def clear_feed_exclusion(
    actor: Any,
    *,
    category: Category | None = None,
    product: Product | None = None,
    ctx: AuditContext | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Remove the rule of a category or a product (no rule: nothing to change)."""
    _guard(actor)
    key = _key(category, product)
    lookup = {"category": category} if category is not None else {"product": product}
    existing = FeedExclusion.objects.filter(**lookup).first()
    changes = ChangeSet()
    if existing is None:
        return changes
    changes.delete(
        "seo.feedexclusion",
        key,
        _snapshot(existing, affected_products(category=category, product=product)),
    )
    if dry_run:
        return changes
    existing.delete()
    audit_changes(changes, ctx=ctx or user_context(actor, ip=None), action=FEED_EXCLUSION_CLEARED)
    return changes


def cover_size(product: Product) -> tuple[int, int] | None:
    """Original pixel size of the product's cover (never a rendition, so never upscaled): the
    language-neutral cover first, then any cover; None when it has none."""
    covers = list(
        ProductImage.objects.filter(product=product, variant__isnull=True, is_cover=True)
        .select_related("image")
        .order_by("language", "position")
    )
    if not covers:
        return None
    image = covers[0].image
    return (int(image.width), int(image.height))


def feed_facts(product: Product) -> engine.FeedFacts:
    """The facts of one product for `feed_exclusion_engine.feed_exclusion`."""
    own = FeedExclusion.objects.filter(product=product).first()
    chain: list[FeedExclusion] = []
    category = product.category
    if category is not None:
        paths = [*category.get_ancestors().values_list("path", flat=True), category.path]
        by_path = {
            str(row.category.path): row  # type: ignore[union-attr]
            for row in FeedExclusion.objects.filter(category__path__in=paths).select_related(
                "category"
            )
        }
        chain = [by_path[path] for path in reversed(paths) if path in by_path]
    return engine.FeedFacts(
        product_rule=_rule(own) if own else None,
        category_rules=tuple(_rule(row) for row in chain),
        cover_size=cover_size(product),
    )
