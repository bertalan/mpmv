"""ING.6: images through hash, storage and rendition, with cover protection.

Done when: changed photos are detected by hash. Also: an unchanged photo is not stored again, a
locked cover is never replaced, renditions are queued by the existing core job, a dry run writes
nothing, and a file that fails the image checks is rejected without stopping the others.
"""

import io
import logging
import secrets
from collections.abc import Callable, Sequence

import pytest
from django.core.files.base import ContentFile
from PIL import Image

from apps.catalog import media
from apps.catalog.models import Product, ProductImage
from apps.catalog.tests.factories import ProductFactory, VariantFactory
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


def test_a_decompression_bomb_is_rejected_and_the_rest_of_the_batch_goes_on(  # type: ignore[no-untyped-def]
    licence, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = ProductFactory.create()
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1_000)  # 64x48 is more than twice that
    result = run(product, [photo("bomb", "red")], licence)
    assert result.counts[ie.REJECTED] == 1
    monkeypatch.undo()
    mixed = [photo("bomb", "red"), photo("a", "blue")]
    monkeypatch.setattr(images, "_file_name", _bomb_then_real(images._file_name))
    result = run(product, mixed, licence)
    assert result.counts[ie.REJECTED] == 1
    assert result.counts[ie.ADD] == 1
    assert ProductImage.objects.filter(product=product).count() == 1


def _bomb_then_real(real: Callable[[ie.PlannedImage], str]) -> Callable[[ie.PlannedImage], str]:
    def name(item: ie.PlannedImage) -> str:
        if item.incoming.source_ref.endswith("/bomb.png"):
            raise Image.DecompressionBombError("too many pixels")
        return real(item)

    return name


def test_an_oversized_file_is_rejected_and_the_rest_go_on(licence, settings) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    small, big = photo("small", "red"), photo("big", "blue")
    settings.WAGTAILIMAGES_MAX_UPLOAD_SIZE = len(small.data) + 1
    big = ie.IncomingImage(source_ref=big.source_ref, data=big.data + b"\0" * 5000, title="big")
    result = run(product, [big, small], licence)
    assert result.counts[ie.REJECTED] == 1
    assert result.counts[ie.ADD] == 1


def test_a_non_image_with_an_image_extension_is_rejected(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    fake = ie.IncomingImage(source_ref=REF.format("x"), data=b"\x89PNG\r\n\x1a\nnope", title="x")
    result = run(product, [fake, photo("a", "red")], licence)
    assert result.counts[ie.REJECTED] == 1
    assert ProductImage.objects.filter(product=product).count() == 1


def test_a_hand_uploaded_image_is_a_duplicate_on_every_run(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    media.upload_image(
        product,
        file=ContentFile(png("red"), name="hand.png"),
        title="hand",
        licence=licence,
        author="Vendor A",
        ctx=CTX,
    )
    for _ in range(2):
        result = run(product, [photo("a", "red")], licence)
        assert result.counts[ie.DUPLICATE] == 1
        assert result.counts[ie.REJECTED] == 0
    assert ProductImage.objects.filter(product=product).count() == 1


def test_a_photo_shared_with_another_product_keeps_its_own_identity_and_replaces(licence) -> None:  # type: ignore[no-untyped-def]
    first = ProductFactory.create()
    second = ProductFactory.create(vendor=first.vendor)
    run(first, [photo("a", "red")], licence)
    run(second, [photo("b", "red")], licence)  # same bytes, same vendor, same licence and author
    other = ProductImage.objects.get(product=first)
    mine = ProductImage.objects.get(product=second)
    assert mine.image_id != other.image_id  # no shared library entry
    other_url = other.image.source_url
    result = run(second, [photo("b", "blue")], licence)
    assert result.counts[ie.REPLACE] == 1
    assert ProductImage.objects.get(product=second).source_hash == ie.sha256_hex(png("blue"))
    other.refresh_from_db()
    assert other.image.source_url == other_url
    assert other.source_hash == ie.sha256_hex(png("red"))


def test_the_same_bytes_for_two_vendors_are_stored_twice_and_never_touch_each_other(
    licence: ImageLicence,
) -> None:
    one, two = ProductFactory.create(), ProductFactory.create()
    run(one, [photo("a", "red")], licence)
    run(two, [photo("a", "red")], licence)
    assert MediaImage.objects.count() == 2
    run(two, [photo("a", "blue")], licence)
    row = ProductImage.objects.get(product=one)
    assert row.source_hash == ie.sha256_hex(png("red"))
    assert row.image.source_url == REF.format("a")


def test_a_variant_row_with_the_same_hash_is_never_taken_as_the_new_cover(licence) -> None:  # type: ignore[no-untyped-def]
    variant = VariantFactory.create()
    product = variant.product
    media.upload_image(
        product,
        file=ContentFile(png("red"), name="v.png"),
        title="v",
        licence=licence,
        author="Vendor A",
        variant=variant,
        ctx=CTX,
    )
    run(product, [photo("a", "red")], licence)
    neutral = ProductImage.objects.get(product=product, variant=None)
    assert neutral.is_cover
    assert not ProductImage.objects.get(product=product, variant=variant).is_cover


def test_a_dry_run_returns_the_change_set_it_would_apply_and_writes_nothing(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    run(product, [photo("a", "red")], licence)
    result = run(product, [photo("a", "blue"), photo("b", "green")], licence, dry_run=True)
    summary = result.changes.summary()
    assert summary == {"create": 2, "update": 1, "delete": 1}  # the replacement takes the cover
    assert ProductImage.objects.filter(product=product).count() == 1


def test_a_real_run_returns_the_change_set_of_the_gallery_changes(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    first = run(product, [photo("a", "red")], licence)
    assert first.changes.summary()["create"] == 1
    again = run(product, [photo("a", "red")], licence)
    assert again.changes.is_empty
    replaced = run(product, [photo("a", "blue")], licence)
    assert replaced.changes.summary()["create"] == 1
    assert replaced.changes.summary()["delete"] == 1


def test_a_dry_run_lists_the_cover_update_the_real_run_makes(licence) -> None:  # type: ignore[no-untyped-def]
    product = ProductFactory.create()
    dry = run(product, [photo("a", "red"), photo("b", "green")], licence, dry_run=True)
    assert dry.changes.summary() == {"create": 2, "update": 1, "delete": 0}  # only the first
    real = run(product, [photo("a", "red"), photo("b", "green")], licence)
    assert real.changes.summary()["update"] == dry.changes.summary()["update"]


def test_a_token_in_the_photo_url_reaches_neither_the_change_set_nor_the_log(  # type: ignore[no-untyped-def]
    licence, caplog
) -> None:
    token = secrets.token_urlsafe()
    ref = f"https://user:pw@vendor-a.example.test/p/1/a.png?sig={token}#{token}"
    good = ie.IncomingImage(source_ref=ref, data=png("red"), title="a")
    bad = ie.IncomingImage(source_ref=ref + "x", data=b"not an image", title="b")
    product = ProductFactory.create()
    with caplog.at_level(logging.INFO, logger="apps.ingest.images"):
        dry = run(product, [good], licence, dry_run=True)
        run(product, [bad], licence)
    assert token not in str(dry.changes.to_dict())
    assert "pw@" not in str(dry.changes.to_dict())
    assert "vendor-a.example.test/p/1/a.png" in str(dry.changes.to_dict())
    assert "ingest image rejected" in caplog.text
    assert token not in caplog.text
