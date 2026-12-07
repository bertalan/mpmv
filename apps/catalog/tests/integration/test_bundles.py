"""CAT.16 slice 1: bundle product type, terms and components (spec 03 §3.2, Q-32)."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.catalog.bundle_services import add_component, save_bundle
from apps.catalog.models import Bundle, BundleComponent, Product
from apps.catalog.tests.factories import ProductFactory
from apps.core.audit import AuditContext, user_context
from apps.core.models import AuditLog
from apps.vendors.models import Vendor
from apps.vendors.services import set_cross_vendor_consent

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_id=1, actor_label="staff:catalog", source="admin", ip="127.0.0.1")
PRICE = Decimal("50.00")


def _bundle(vendor: Vendor | None = None, **terms: Any) -> Bundle:
    product = ProductFactory.create(
        kind=Product.Kind.BUNDLE, **({"vendor": vendor} if vendor else {})
    )
    return Bundle(product=product, **{"list_price": PRICE, **terms})


def _saved(**terms: Any) -> Bundle:
    bundle = _bundle(**terms)
    bundle.save()
    return bundle


def _opt_in(vendor: Vendor) -> None:
    set_cross_vendor_consent(vendor, in_bundles=True, ctx=CTX)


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
    own = ProductFactory.create(vendor=bundle.product.vendor)
    other = ProductFactory.create()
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
    other = ProductFactory.create()
    with pytest.raises(ValidationError) as error:
        add_component(bundle, other, ctx=CTX)
    assert "product" in error.value.message_dict
    assert not bundle.components.exists()
    with pytest.raises(ValidationError):
        BundleComponent(bundle=bundle, product=other).full_clean()


def test_suggestion_opt_in_alone_is_not_bundle_opt_in() -> None:
    bundle = _saved()
    other = ProductFactory.create()
    set_cross_vendor_consent(other.vendor, in_suggestions=True, ctx=CTX)
    with pytest.raises(ValidationError):
        add_component(bundle, other, ctx=CTX)


def test_later_opt_out_keeps_an_existing_component() -> None:
    bundle = _saved()
    other = ProductFactory.create()
    _opt_in(other.vendor)
    add_component(bundle, other, ctx=CTX)
    set_cross_vendor_consent(
        other.vendor, in_bundles=False, valid_from=timezone.now() + dt.timedelta(seconds=1), ctx=CTX
    )
    assert bundle.components.count() == 1


def test_component_rules() -> None:
    bundle = _saved()
    own = ProductFactory.create(vendor=bundle.product.vendor)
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
            bundle=bundle, product=ProductFactory.create(vendor=bundle.product.vendor), quantity=0
        )


def test_add_component_dry_run_and_audit() -> None:
    bundle = _saved()
    own = ProductFactory.create(vendor=bundle.product.vendor)
    changes = add_component(bundle, own, ctx=CTX, dry_run=True)
    assert changes.summary()["create"] == 1
    assert not bundle.components.exists()
    assert not AuditLog.objects.filter(action="catalog.bundle.component_added").exists()
    add_component(bundle, own, ctx=CTX)
    assert AuditLog.objects.filter(action="catalog.bundle.component_added").count() == 1


def test_add_component_needs_a_catalog_editor() -> None:
    bundle = _saved()
    own = ProductFactory.create(vendor=bundle.product.vendor)
    support = user_context(UserFactory.create(platform_role="support"), None)
    with pytest.raises(PermissionDenied):
        add_component(bundle, own, ctx=support)
    with pytest.raises(PermissionDenied):
        save_bundle(bundle, ctx=support)
    assert not BundleComponent.objects.exists()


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
