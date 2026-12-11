"""CAT.16 slice 1: bundle product type, terms and components (spec 03 §3.2, Q-32)."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.catalog.bundle_services import (
    add_component,
    bundle_publication_messages,
    save_bundle,
)
from apps.catalog.models import Bundle, BundleComponent, Product
from apps.catalog.services import delete_product, set_products_status
from apps.catalog.tests.factories import BundleComponentFactory, BundleFactory, ProductFactory
from apps.core.audit import AuditContext, user_context
from apps.core.models import AuditLog
from apps.vendors.models import Vendor
from apps.vendors.services import set_cross_vendor_consent
from apps.vendors.tests.factories import VendorMemberFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_id=1, actor_label="staff:catalog", source="admin", ip="127.0.0.1")
PRICE = Decimal("50.00")


def _bundle(vendor: Vendor | None = None, **terms: Any) -> Bundle:
    product = ProductFactory.create(
        kind=Product.Kind.BUNDLE, **({"vendor": vendor} if vendor else {"vendor__status": "active"})
    )
    return Bundle(product=product, **{"list_price": PRICE, **terms})


def _component(vendor: Vendor | None = None, **fields: Any) -> Product:
    """A published product of an active vendor: what a bundle accepts."""
    owner: dict[str, Any] = {"vendor": vendor} if vendor else {"vendor__status": "active"}
    return ProductFactory.create(status="published", **owner, **fields)


def _saved(**terms: Any) -> Bundle:
    bundle = _bundle(**terms)
    bundle.save()
    return bundle


def _opt_in(vendor: Vendor) -> None:
    # started in the past: the database judges 'in force' on its own clock, not the test host's
    set_cross_vendor_consent(
        vendor, in_bundles=True, valid_from=timezone.now() - dt.timedelta(hours=1), ctx=CTX
    )


def test_bundle_is_a_product_kind() -> None:
    assert Product.Kind.BUNDLE.value == "bundle"
    ProductFactory.create(kind=Product.Kind.BUNDLE).full_clean()


@pytest.mark.parametrize(
    "terms",
    [
        {"list_price": Decimal("0.00")},
        {"discount_type": "percent"},
        {"discount_value": Decimal("5.00")},
        {"discount_type": "percent", "discount_value": Decimal("0.00")},
        {"discount_type": "percent", "discount_value": Decimal("100.01")},
        {"discount_type": "fixed", "discount_value": PRICE},
        {"discount_type": "other", "discount_value": Decimal("1.00")},
        {"valid_from": dt.datetime(2030, 1, 1, tzinfo=dt.UTC)},
        {"max_uses": 3},
        {
            "discount_type": "fixed",
            "discount_value": Decimal("5.00"),
            "valid_from": dt.datetime(2030, 2, 1, tzinfo=dt.UTC),
            "valid_to": dt.datetime(2030, 1, 1, tzinfo=dt.UTC),
        },
        {"discount_type": "fixed", "discount_value": Decimal("5.00"), "max_uses": 0},
        {"discount_type": "fixed", "discount_value": Decimal("5.00"), "max_uses_per_customer": 0},
    ],
)
def test_database_refuses_invalid_terms(terms: dict[str, Any]) -> None:
    bundle = _bundle(**terms)
    with pytest.raises(IntegrityError), transaction.atomic():
        bundle.save()


def test_valid_terms_with_window_and_limits_are_stored_and_clean() -> None:
    start = timezone.now()
    bundle = _saved(
        discount_type="percent",
        discount_value=Decimal("15.00"),
        valid_from=start,
        valid_to=start + dt.timedelta(days=7),
        max_uses=100,
        max_uses_per_customer=1,
    )
    bundle.full_clean()
    assert isinstance(bundle.list_price, Decimal)


def test_bundle_without_discount_is_allowed() -> None:
    _saved().full_clean()


def test_terms_only_on_a_bundle_product() -> None:
    simple = ProductFactory.create()
    with pytest.raises(IntegrityError), transaction.atomic():
        Bundle.objects.create(product=simple, list_price=PRICE)
    with pytest.raises(ValidationError):
        Bundle(product=simple, list_price=PRICE).full_clean()


def test_a_product_with_terms_cannot_stop_being_a_bundle() -> None:
    bundle = _saved()
    with pytest.raises(IntegrityError), transaction.atomic():
        Product.objects.filter(pk=bundle.product_id).update(kind=Product.Kind.SIMPLE)


def test_components_from_several_vendors_with_opt_in() -> None:
    bundle = _saved()
    own = _component(bundle.product.vendor)
    other = _component()
    _opt_in(other.vendor)
    add_component(bundle, own, 2, ctx=CTX)
    add_component(bundle, other, ctx=CTX)
    assert bundle.components.count() == 2
    assert {c.product.vendor_id for c in bundle.components.all()} == {
        own.vendor_id,
        other.vendor_id,
    }


def test_vendor_without_bundle_opt_in_cannot_be_added() -> None:
    bundle = _saved()
    other = _component()
    with pytest.raises(ValidationError) as error:
        add_component(bundle, other, ctx=CTX)
    assert "product" in error.value.message_dict
    assert not bundle.components.exists()
    with pytest.raises(ValidationError):
        BundleComponent(bundle=bundle, product=other).full_clean()


def test_suggestion_opt_in_alone_is_not_bundle_opt_in() -> None:
    bundle = _saved()
    other = _component()
    set_cross_vendor_consent(other.vendor, in_suggestions=True, ctx=CTX)
    with pytest.raises(ValidationError):
        add_component(bundle, other, ctx=CTX)


def test_later_opt_out_keeps_an_existing_component() -> None:
    bundle = _saved()
    other = _component()
    _opt_in(other.vendor)
    add_component(bundle, other, ctx=CTX)
    set_cross_vendor_consent(
        other.vendor, in_bundles=False, valid_from=timezone.now() + dt.timedelta(seconds=1), ctx=CTX
    )
    assert bundle.components.count() == 1


def test_component_rules() -> None:
    bundle = _saved()
    own = _component(bundle.product.vendor)
    with pytest.raises(ValidationError):
        add_component(bundle, bundle.product, ctx=CTX)
    with pytest.raises(ValidationError):
        add_component(bundle, own, 0, ctx=CTX)
    add_component(bundle, own, ctx=CTX)
    with pytest.raises(ValidationError):
        add_component(bundle, own, ctx=CTX)
    with pytest.raises(IntegrityError), transaction.atomic():
        BundleComponent.objects.create(bundle=bundle, product=own)
    with pytest.raises(IntegrityError), transaction.atomic():
        BundleComponent.objects.create(bundle=bundle, product=bundle.product)
    with pytest.raises(IntegrityError), transaction.atomic():
        BundleComponent.objects.create(
            bundle=bundle, product=_component(bundle.product.vendor), quantity=0
        )


def test_add_component_dry_run_and_audit() -> None:
    bundle = _saved()
    own = _component(bundle.product.vendor)
    changes = add_component(bundle, own, ctx=CTX, dry_run=True)
    assert changes.summary()["create"] == 1
    assert not bundle.components.exists()
    assert not AuditLog.objects.filter(action="catalog.bundle.component_added").exists()
    add_component(bundle, own, ctx=CTX)
    assert AuditLog.objects.filter(action="catalog.bundle.component_added").count() == 1


def test_add_component_needs_a_catalog_editor() -> None:
    bundle = _saved()
    own = _component(bundle.product.vendor)
    support = user_context(UserFactory.create(platform_role="support"), None)
    with pytest.raises(PermissionDenied):
        add_component(bundle, own, ctx=support)
    with pytest.raises(PermissionDenied):
        save_bundle(bundle, ctx=support)
    assert not BundleComponent.objects.exists()


def test_a_vendor_member_cannot_change_another_vendors_bundle() -> None:
    bundle = _saved()
    own = _component(bundle.product.vendor)
    outsider = user_context(VendorMemberFactory.create().user, None)
    with pytest.raises(PermissionDenied):
        add_component(bundle, own, ctx=outsider)
    with pytest.raises(PermissionDenied):
        save_bundle(bundle, ctx=outsider)
    assert not BundleComponent.objects.exists()
    member = user_context(VendorMemberFactory.create(vendor=bundle.product.vendor).user, None)
    add_component(bundle, own, ctx=member)
    assert BundleComponent.objects.count() == 1


def test_save_bundle_audits_creation_and_change_with_dry_run() -> None:
    bundle = _bundle()
    assert save_bundle(bundle, ctx=CTX, dry_run=True).summary()["create"] == 1
    assert not Bundle.objects.exists()
    save_bundle(bundle, ctx=CTX)
    bundle.list_price = Decimal("60.00")
    save_bundle(bundle, ctx=CTX)
    assert AuditLog.objects.filter(action="catalog.bundle.saved").count() == 2
    bundle.discount_type = "percent"
    with pytest.raises(ValidationError):
        save_bundle(bundle, ctx=CTX)


def _staff_ctx() -> AuditContext:
    return user_context(UserFactory.create(is_staff=True, is_superuser=True), None)


def test_a_bundle_cannot_be_a_component_and_nesting_is_refused_both_ways() -> None:
    a, b = _saved(), _saved(vendor=None)
    a_vendor_component = _component(a.product.vendor)
    add_component(a, a_vendor_component, ctx=CTX)
    with pytest.raises(ValidationError):
        add_component(a, b.product, ctx=CTX)
    with pytest.raises(ValidationError):
        add_component(b, a.product, ctx=CTX)
    with pytest.raises(ValidationError):
        BundleComponent(bundle=a, product=b.product).full_clean()
    with pytest.raises(IntegrityError), transaction.atomic():
        BundleComponent.objects.create(bundle=a, product=b.product)
    with pytest.raises(IntegrityError), transaction.atomic():
        BundleComponent.objects.create(bundle=b, product=a.product)


def test_a_component_cannot_become_a_bundle() -> None:
    bundle = _saved()
    own = _component(bundle.product.vendor)
    add_component(bundle, own, ctx=CTX)
    with pytest.raises(IntegrityError), transaction.atomic():
        Product.objects.filter(pk=own.pk).update(kind=Product.Kind.BUNDLE)


def test_the_database_enforces_opt_in_on_create_and_bulk_create() -> None:
    bundle = _saved()
    other = _component()
    with pytest.raises(IntegrityError), transaction.atomic():
        BundleComponent.objects.create(bundle=bundle, product=other)
    with pytest.raises(IntegrityError), transaction.atomic():
        BundleComponent.objects.bulk_create([BundleComponent(bundle=bundle, product=other)])
    _opt_in(other.vendor)
    BundleComponent.objects.bulk_create([BundleComponent(bundle=bundle, product=other)])
    set_cross_vendor_consent(
        other.vendor, in_bundles=False, valid_from=timezone.now() + dt.timedelta(seconds=1), ctx=CTX
    )
    BundleComponent.objects.filter(bundle=bundle).update(quantity=3)  # update: not re-checked
    assert bundle.components.get().quantity == 3


@pytest.mark.parametrize("state", ["draft", "retired", "vendor_suspended"])
def test_a_component_must_be_published_of_an_active_vendor(state: str) -> None:
    bundle = _saved()
    own = _component(bundle.product.vendor)
    if state == "vendor_suspended":
        Vendor.objects.filter(pk=own.vendor_id).update(status="suspended")
        own.vendor.refresh_from_db()
    else:
        own.status = state
    with pytest.raises(ValidationError):
        add_component(bundle, own, ctx=CTX)
    with pytest.raises(ValidationError):
        BundleComponent(bundle=bundle, product=own).full_clean()


def test_deleting_a_component_product_is_refused_cleanly() -> None:
    bundle = _saved()
    own = _component(bundle.product.vendor)
    add_component(bundle, own, ctx=CTX)
    with pytest.raises(ValidationError):
        delete_product(own, ctx=_staff_ctx())
    assert Product.objects.filter(pk=own.pk).exists()
    with pytest.raises(ProtectedError):  # the ORM keeps the database-level guarantee
        own.delete()


def test_add_component_turns_a_database_refusal_into_a_validation_error() -> None:
    bundle = _saved()
    stale = _component(bundle.product.vendor)  # still `simple` in memory
    Product.objects.filter(pk=stale.pk).update(kind=Product.Kind.BUNDLE)  # a concurrent change
    with pytest.raises(ValidationError):
        add_component(bundle, stale, ctx=CTX)
    assert not bundle.components.exists()


def test_save_bundle_dry_run_writes_nothing() -> None:
    bundle = _bundle()
    save_bundle(bundle, ctx=CTX)
    bundle.list_price = Decimal("70.00")
    changes = save_bundle(bundle, ctx=CTX, dry_run=True)
    assert changes.summary()["update"] == 1
    assert Bundle.objects.get(pk=bundle.pk).list_price == PRICE
    assert AuditLog.objects.filter(action="catalog.bundle.saved").count() == 1


def test_a_vendor_member_actor_can_add_own_but_not_unconsented_foreign_products() -> None:
    bundle = _saved()
    member = user_context(UserFactory.create(), None)
    add_component(bundle, _component(bundle.product.vendor), ctx=member)
    with pytest.raises(ValidationError):
        add_component(bundle, _component(), ctx=member)  # forged cross-vendor add
    assert bundle.components.count() == 1
    log = AuditLog.objects.get(action="catalog.bundle.component_added")
    assert log.actor_id == member.actor_id


def test_a_bundle_product_is_not_publishable_before_it_is_complete() -> None:
    bundle = _saved()
    product = bundle.product
    with pytest.raises(ValidationError):
        set_products_status([product], "published", ctx=_staff_ctx())
    add_component(bundle, _component(product.vendor), ctx=CTX)
    with pytest.raises(ValidationError):
        set_products_status([product], "published", ctx=_staff_ctx())
    add_component(bundle, _component(product.vendor), ctx=CTX)
    assert bundle_publication_messages(product) == []


def test_the_factories_build_a_bundle_with_a_component_of_its_vendor() -> None:
    component = BundleComponentFactory.create()
    bundle = BundleFactory.create()
    assert component.product.vendor_id == component.bundle.product.vendor_id
    assert bundle.product.kind == Product.Kind.BUNDLE
