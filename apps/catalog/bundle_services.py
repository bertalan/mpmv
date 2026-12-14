"""CAT.16 (slice 1): audited bundle components (spec 03 §3.2, cross-vendor bundles)."""

from typing import Any

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils.translation import gettext as _

from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.services import audit_changes
from apps.vendors import services as vendors_services
from apps.vendors.models import VendorMember
from apps.vendors.scoping import is_platform_staff

from .bundles import Bundle, BundleComponent, component_error
from .models import Product
from .services import require_catalog_editor

BUNDLE_COMPONENT_MODEL = "catalog.bundlecomponent"
BUNDLE_COMPONENT_ADDED = "catalog.bundle.component_added"
BUNDLE_MODEL = "catalog.bundle"
BUNDLE_SAVED = "catalog.bundle.saved"
BUNDLE_TERMS = (
    "list_price",
    "discount_type",
    "discount_value",
    "valid_from",
    "valid_to",
    "max_uses",
    "max_uses_per_customer",
)


def _terms(bundle: Bundle) -> dict[str, Any]:
    return {name: getattr(bundle, name) for name in BUNDLE_TERMS}


def _require_bundle_vendor(bundle: Bundle, ctx: AuditContext) -> None:
    """Raise PermissionDenied when a vendor member acts on another vendor's bundle.

    Platform staff and actors without a user (commands, pipelines) are not vendor-scoped."""
    if ctx.actor_id is None:
        return
    user = get_user_model().objects.filter(pk=ctx.actor_id).first()
    if user is None or is_platform_staff(user):
        return
    if VendorMember.objects.filter(user_id=user.pk).exists() and (
        vendors_services.member_role(user, bundle.product.vendor) is None
    ):
        raise PermissionDenied("You cannot change another vendor's bundle.")


def save_bundle(bundle: Bundle, *, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Create or update the list price and discount of `bundle`, audited (CAT.16).

    Raises ValidationError (also on dry-run) when the terms break a rule the database also
    enforces. Slice 1 stores the terms only: no price is computed from them.
    """
    require_catalog_editor(ctx)
    _require_bundle_vendor(bundle, ctx)
    bundle.full_clean()
    changes = ChangeSet()
    key = str(bundle.public_id)
    if bundle._state.adding:
        changes.create(
            BUNDLE_MODEL, key, {"product": str(bundle.product.public_id), **_terms(bundle)}
        )
    else:
        stored = Bundle.objects.get(pk=bundle.pk)
        changes.update(BUNDLE_MODEL, key, _terms(stored), _terms(bundle))
    if dry_run or changes.is_empty:
        return changes
    with transaction.atomic():
        bundle.save()
        audit_changes(changes, ctx=ctx, action=BUNDLE_SAVED)
    return changes


def add_component(
    bundle: Bundle, product: Product, quantity: int = 1, *, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Add `product` to `bundle`.

    Refused with ValidationError (also on dry-run) when the product is the bundle itself, is
    already a component, has a quantity below 1, or belongs to another vendor than the bundle's
    whose `CrossVendorConsent.in_bundles` is not in force; also when it is a bundle, not published
    or of a vendor that is not active (later changes to a component are CAT.17's).
    One AuditLog row per component.
    """
    require_catalog_editor(ctx)
    _require_bundle_vendor(bundle, ctx)
    errors: dict[str, str] = {}
    if quantity < 1:
        errors["quantity"] = _("The quantity must be at least 1.")
    if product.pk == bundle.product_id:
        errors["product"] = _("A bundle cannot contain itself.")
    elif BundleComponent.objects.filter(bundle=bundle, product=product).exists():
        errors["product"] = _("This product is already in the bundle.")
    else:
        message = component_error(bundle.product.vendor_id, product)
        if message:
            errors["product"] = message
    if errors:
        raise ValidationError(errors)
    changes = ChangeSet()
    component = BundleComponent(bundle=bundle, product=product, quantity=quantity)
    changes.create(
        BUNDLE_COMPONENT_MODEL,
        str(component.public_id),
        {
            "bundle": str(bundle.public_id),
            "product": str(product.public_id),
            "vendor": str(product.vendor.public_id),
            "quantity": quantity,
        },
    )
    if dry_run:
        return changes
    try:
        with transaction.atomic():
            component.save()
            audit_changes(changes, ctx=ctx, action=BUNDLE_COMPONENT_ADDED)
    except IntegrityError as exc:  # a race with another add, or a rule only the database holds
        raise ValidationError(
            {"product": _("This product cannot be added to the bundle.")}
        ) from exc
    return changes


def bundle_publication_messages(product: Product) -> list[str]:
    """Why a `bundle` product cannot go live yet: it needs terms and at least two components.

    Registered as a publication check. Until CAT.17 (price and checkout of bundles) a bundle
    product must not be published, so nobody can buy it as if it were a simple product."""
    if product.kind != Product.Kind.BUNDLE:
        return []
    messages: list[str] = []
    if not Bundle.objects.filter(product=product).exists():
        messages.append(_("A bundle needs its list price and discount terms."))
    if BundleComponent.objects.filter(bundle__product=product).count() < 2:
        messages.append(_("A bundle needs at least two components."))
    return messages
