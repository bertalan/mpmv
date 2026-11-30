"""ING.6: images through hash, storage and rendition, with cover protection.

Done when: changed photos are detected by hash. Also: an unchanged photo is not stored again, a
locked cover is never replaced, renditions are queued by the existing core job, a dry run writes
nothing, and a file that fails the image checks is rejected without stopping the others.
"""

import io
from collections.abc import Sequence

import pytest
from PIL import Image

from apps.catalog import media
from apps.catalog.models import Product, ProductImage
from apps.catalog.tests.factories import ProductFactory
from apps.core import images as core_images
from apps.core import tasks as core_tasks
from apps.core.audit import AuditContext
from apps.core.models import ImageLicence, MediaImage
from apps.core.tests.factories import ImageLicenceFactory
from apps.ingest import image_engine as ie
from apps.ingest import images

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="system:ingest-images", source="task")
REF = "https://vendor-a.example.test/p/1/{}.png"


def png(color: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buffer, format="PNG")
    return buffer.getvalue()


def photo(name: str, color: str) -> ie.IncomingImage:
    return ie.IncomingImage(source_ref=REF.format(name), data=png(color), title=name)


@pytest.fixture
def licence():  # type: ignore[no-untyped-def]
    return ImageLicenceFactory.create(code="own-work", name="Own work", source_required=False)


def run(
    product: Product,
    items: Sequence[ie.IncomingImage],
    licence: ImageLicence | None,
    *,
    dry_run: bool = False,
) -> images.ImageImportResult:
    return images.import_product_images(
        product, items, licence=licence, author="Vendor A", ctx=CTX, dry_run=dry_run
    )


def test_a_new_photo_is_stored_with_its_hash_and_renditions_are_queued(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    result = run(product, [photo("a", "red")], licence)
    assert result.counts[ie.ADD] == 1
    row = ProductImage.objects.get(product=product)
    assert row.source_hash == ie.sha256_hex(png("red"))
    assert row.image.source_url == REF.format("a")
    assert row.is_cover
    assert not row.cover_locked
    assert len(core_tasks.list_jobs("core.render_image", status="todo")) == len(
        core_images.RENDER_GROUPS
    )


def test_an_unchanged_photo_is_not_stored_again(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    run(product, [photo("a", "red")], licence)
    result = run(product, [photo("a", "red")], licence)
    assert result.counts[ie.UNCHANGED] == 1
    assert ProductImage.objects.filter(product=product).count() == 1
    assert MediaImage.objects.count() == 1


def test_a_changed_photo_is_detected_by_hash_and_replaces_the_old_one(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    run(product, [photo("a", "red")], licence)
    result = run(product, [photo("a", "blue")], licence)
    assert result.counts[ie.REPLACE] == 1
    row = ProductImage.objects.get(product=product)
    assert row.source_hash == ie.sha256_hex(png("blue"))
    assert row.is_cover
    assert not row.cover_locked


def test_a_locked_cover_survives_a_changed_photo(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    run(product, [photo("a", "red")], licence)
    old = ProductImage.objects.get(product=product)
    media.lock_cover(old, locked=True, ctx=CTX)
    run(product, [photo("a", "blue")], licence)
    old.refresh_from_db()
    assert old.is_cover
    assert old.cover_locked
    assert old.source_hash == ie.sha256_hex(png("red"))
    new = ProductImage.objects.exclude(pk=old.pk).get(product=product)
    assert new.source_hash == ie.sha256_hex(png("blue"))
    assert not new.is_cover


def test_a_dry_run_writes_nothing(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    result = run(product, [photo("a", "red")], licence, dry_run=True)
    assert result.counts[ie.ADD] == 1
    assert not ProductImage.objects.filter(product=product).exists()
    assert not MediaImage.objects.exists()


def test_a_bad_file_is_rejected_and_the_others_go_on(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    bad = ie.IncomingImage(source_ref=REF.format("bad"), data=b"not an image", title="bad")
    result = run(product, [bad, photo("a", "red")], licence)
    assert result.counts[ie.REJECTED] == 1
    assert result.counts[ie.ADD] == 1
    assert ProductImage.objects.filter(product=product).count() == 1
