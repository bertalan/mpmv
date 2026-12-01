"""SEO.6 2c: each service that writes in bulk purges the public pages after the commit, and its
dry run purges nothing. A queryset update sends no signal, so a deleted or misplaced
`purge_public_pages` call is caught here, not only by the static guard."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.tests.factories import UserFactory
from apps.catalog import brands, media
from apps.catalog import services as catalog_services
from apps.catalog.models import Brand
from apps.catalog.tests.factories import (
    BrandFactory,
    ProductFactory,
    ProductImageFactory,
    ProductTranslationFactory,
)
from apps.core import public_cache
from apps.core.audit import AuditContext
from apps.core.i18n import primary_language
from apps.core.models import AuditLog, ImageLicence
from apps.vendors import engine as vendor_engine
from apps.vendors import services as vendor_services
from apps.vendors.services import PROFILE_REVERT_PERMISSION
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory
from tests.i18n import other_language
from tests.upload_corpus import png

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="system:test", source=AuditLog.Source.TASK)
Commit = Callable[..., Any]
Run = Callable[[bool], object]


@dataclass
class Spy:
    explicit: list[str]  # calls the service makes itself
    heard: list[str]  # what the listener hears (after the commit)


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> Spy:
    seen = Spy([], [])
    monkeypatch.setattr(public_cache, "_listeners", [seen.heard.append])
    real = public_cache.purge_public_pages

    def recording(reason: str) -> None:
        seen.explicit.append(reason)
        real(reason)

    for module in (brands, media, catalog_services, vendor_services):
        monkeypatch.setattr(module, "purge_public_pages", recording)
    return seen


def _pending_brand() -> Brand:
    return BrandFactory.create(status=Brand.Status.PENDING)


def _pair() -> tuple[Any, Any, Any]:
    product = ProductFactory.create()
    return (
        product,
        ProductImageFactory.create(product=product, position=0, is_cover=True),
        ProductImageFactory.create(product=product, position=1),
    )


def reject_brand() -> Run:
    brand = _pending_brand()
    return lambda dry: brands.reject_brand(brand, ctx=CTX, dry_run=dry)


def _batch() -> Any:
    outcome = brands.propose_batch(VendorFactory.create(), ["Alfa", "Beta"], source="r", ctx=CTX)
    return outcome.batch


def reject_batch() -> Run:
    batch = _batch()
    return lambda dry: brands.reject_batch(batch, ctx=CTX, dry_run=dry)


def approve_batch() -> Run:
    batch = _batch()
    return lambda dry: brands.approve_batch(batch, ctx=CTX, dry_run=dry)


def merge_brands() -> Run:
    source, target = BrandFactory.create(), BrandFactory.create()
    return lambda dry: brands.merge_brands(source, target, ctx=CTX, dry_run=dry)


def set_brand_logo() -> Run:
    brand = BrandFactory.create()
    licence = ImageLicence.objects.get(code="own-work")
    return lambda dry: brands.set_brand_logo(
        brand,
        upload=SimpleUploadedFile("logo.png", png()),
        alt="Mark",
        licence=licence,
        author="Author",
        ctx=CTX,
        dry_run=dry,
    )


def set_cover() -> Run:
    _, _, second = _pair()
    return lambda dry: media.set_cover(second, ctx=CTX, dry_run=dry)


def lock_cover() -> Run:
    _, cover, _ = _pair()
    return lambda dry: media.lock_cover(cover, locked=True, ctx=CTX, dry_run=dry)


def set_language() -> Run:
    _, _, second = _pair()
    return lambda dry: media.set_language(second, other_language(), ctx=CTX, dry_run=dry)


def set_ai_origin() -> Run:
    _, cover, _ = _pair()
    return lambda dry: media.set_ai_origin(cover, "generated", ctx=CTX, dry_run=dry)


def delete_image_with_an_heir() -> Run:
    _, cover, _ = _pair()
    return lambda dry: media.delete_image(cover, ctx=CTX, dry_run=dry)


def reorder() -> Run:
    product, first, second = _pair()
    return lambda dry: media.reorder(product, [second, first], ctx=CTX, dry_run=dry)


class _Valid:
    def check(self, prefix: str, number: str) -> str:
        return vendor_engine.VIES_VALID


def check_vat_number() -> Run:
    vendor = VendorFactory.create(country="DE", vat_number="DE123456789")
    return lambda dry: vendor_services.check_vat_number(vendor, _Valid(), ctx=CTX, dry_run=dry)


def set_default_product_role() -> Run:
    member = VendorMemberFactory.create(role="owner")
    return lambda dry: vendor_services.set_default_product_role(
        member.vendor, "producer", actor=member.user, ctx=CTX, dry_run=dry
    )


def revert_logo_change() -> Run:
    vendor = VendorFactory.create()
    owner = VendorMemberFactory.create(vendor=vendor, role="owner").user
    staff = UserFactory.create(permissions=[PROFILE_REVERT_PERMISSION])
    for alt in ("First mark", "Second mark"):
        vendor_services.set_vendor_logo(
            vendor, upload=SimpleUploadedFile("logo.png", png()), alt=alt, actor=owner, ctx=CTX
        )
    entry = AuditLog.objects.filter(action="vendor.logo_changed").latest("id")
    return lambda dry: vendor_services.revert_logo_change(
        entry.public_id, "Not the vendor's own logo.", actor=staff, ctx=CTX, dry_run=dry
    )


def sync_product_slug() -> Run:
    translation = ProductTranslationFactory.create(
        title="Leather Bag", language=primary_language(), slug="old-slug"
    )
    return lambda dry: catalog_services.sync_product_slug(translation, ctx=CTX, dry_run=dry)


# name -> (setup, how many purge calls the service makes itself)
CASES: dict[str, tuple[Callable[[], Run], int]] = {
    "reject_brand": (reject_brand, 1),
    "reject_batch": (reject_batch, 2),
    "approve_batch": (approve_batch, 1),
    "merge_brands": (merge_brands, 1),
    "set_brand_logo": (set_brand_logo, 1),
    "set_cover": (set_cover, 2),
    "lock_cover": (lock_cover, 1),
    "set_language": (set_language, 1),
    "set_ai_origin": (set_ai_origin, 1),
    "delete_image_with_an_heir": (delete_image_with_an_heir, 1),
    "reorder": (reorder, 1),
    "check_vat_number": (check_vat_number, 1),
    "set_default_product_role": (set_default_product_role, 1),
    "revert_logo_change": (revert_logo_change, 1),
    "sync_product_slug": (sync_product_slug, 1),
}


@pytest.mark.parametrize("name", CASES)
def test_the_service_purges_after_the_commit(
    name: str, spy: Spy, django_capture_on_commit_callbacks: Commit
) -> None:
    setup, expected = CASES[name]
    run = setup()
    spy.explicit.clear()  # what the set-up itself purged does not count
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        run(False)
        assert spy.heard == []  # nothing is dropped before the commit
    assert len(spy.explicit) == expected
    for callback in callbacks:
        callback()
    assert spy.heard, "the listener heard no purge after the commit"


@pytest.mark.parametrize("name", CASES)
def test_the_dry_run_purges_nothing(
    name: str, spy: Spy, django_capture_on_commit_callbacks: Commit
) -> None:
    run = CASES[name][0]()
    spy.explicit.clear()
    spy.heard.clear()
    with django_capture_on_commit_callbacks(execute=True):
        run(True)
    assert spy.explicit == []
    assert spy.heard == []
