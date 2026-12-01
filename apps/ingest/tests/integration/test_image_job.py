"""ING.6 slice 2: the `ingest.images` job, run counters and retirement of dropped photos.

Done when (ING.6): changed photos are detected by hash, a locked cover is never replaced, a bad
file is rejected without stopping the others; also: the counters of a run say what happened, a
photo the source no longer offers is detached on a full import (never a locked cover nor a hand
upload) with an audit row, and a source that cannot be fetched fails the job for good.
"""

import io
from collections.abc import Mapping
from typing import Any

import pytest
from django.core.files.base import ContentFile
from PIL import Image
from wagtail.models import Collection

from apps.catalog import media
from apps.catalog.models import Product, ProductImage
from apps.catalog.tests.factories import ProductFactory
from apps.core.audit import AuditContext
from apps.core.models import AuditLog, ImageLicence
from apps.core.tasks import PermanentJobError
from apps.core.tests.factories import ImageLicenceFactory
from apps.ingest import image_engine as ie
from apps.ingest import image_job, tasks
from apps.ingest.models import ImportRun
from apps.ingest.tests.factories import ImportRunFactory, SupplierSourceFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="system:ingest-images", source="task")
REF = "https://vendor-a.example.test/p/1/{}.png"


def png(color: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeFetcher:
    def __init__(self, files: dict[str, bytes | Exception]) -> None:
        self.files = files

    def fetch(self, ref: str) -> bytes:
        got = self.files[ref]
        if isinstance(got, Exception):
            raise got
        return got


def setup() -> tuple[ImageLicence, Product, ImportRun]:
    Collection.get_first_root_node() or Collection.add_root(name="Root")
    licence = ImageLicenceFactory.create(code="own-work", name="Own work", source_required=False)
    source = SupplierSourceFactory.create(write_enabled=True)
    product = ProductFactory.create(vendor=source.vendor)
    run = ImportRunFactory.create(source=source, kind=ImportRun.Kind.IMAGES, dry_run=False)
    return licence, product, run


def batch(product: Product, names: list[str], full: bool = False) -> list[dict[str, Any]]:
    return [
        {
            "product_id": product.pk,
            "images": [{"ref": REF.format(n), "title": n} for n in names],
            "full": full,
        }
    ]


def go(
    run: ImportRun,
    product: Product,
    names: list[str],
    files: Mapping[str, bytes | Exception],
    licence: ImageLicence,
    full: bool = False,
) -> ImportRun:
    tasks.images.func(
        run_id=run.pk,
        batch=batch(product, names, full),
        licence_code=licence.code,
        fetcher=FakeFetcher({REF.format(n): files[n] for n in files}),
    )
    run.refresh_from_db()
    return run


def test_the_run_counts_added_unchanged_replaced_duplicate_and_rejected() -> None:
    licence, product, run = setup()
    files = {"a": png("red"), "b": png("blue"), "c": png("red"), "bad": b"not an image"}
    go(run, product, ["a", "b", "c", "bad"], files, licence)
    assert run.status == "succeeded"
    assert (run.seen, run.created, run.unchanged, run.updated, run.skipped, run.errors) == (
        4,
        2,
        0,
        0,
        1,
        1,
    )
    assert "rejected" in run.log
    assert REF.format("bad") in run.log
    run2 = ImportRunFactory.create(source=run.source, kind=ImportRun.Kind.IMAGES, dry_run=False)
    go(run2, product, ["a", "b"], {"a": png("red"), "b": png("green")}, licence)
    assert (run2.unchanged, run2.updated, run2.created) == (1, 1, 0)


def test_a_fetch_failure_is_counted_and_does_not_retire_the_photo() -> None:
    licence, product, run = setup()
    go(run, product, ["a"], {"a": png("red")}, licence)
    run2 = ImportRunFactory.create(source=run.source, kind=ImportRun.Kind.IMAGES, dry_run=False)
    go(run2, product, ["a"], {"a": image_job.FetchError("timeout")}, licence, full=True)
    assert run2.errors == 1
    assert ProductImage.objects.filter(product=product).count() == 1


def test_a_full_import_retires_a_photo_the_source_no_longer_offers_with_an_audit_row() -> None:
    licence, product, run = setup()
    go(run, product, ["a", "b"], {"a": png("red"), "b": png("blue")}, licence)
    run2 = ImportRunFactory.create(source=run.source, kind=ImportRun.Kind.IMAGES, dry_run=False)
    go(run2, product, ["b"], {"b": png("blue")}, licence, full=True)
    rows = ProductImage.objects.filter(product=product)
    assert [r.image.source_url for r in rows] == [REF.format("b")]
    assert "retired: 1" in run2.log
    assert AuditLog.objects.filter(action=media.IMAGE_DELETED).exists()


def test_a_partial_import_retires_nothing() -> None:
    licence, product, run = setup()
    go(run, product, ["a", "b"], {"a": png("red"), "b": png("blue")}, licence)
    run2 = ImportRunFactory.create(source=run.source, kind=ImportRun.Kind.IMAGES, dry_run=False)
    go(run2, product, ["b"], {"b": png("blue")}, licence, full=False)
    assert ProductImage.objects.filter(product=product).count() == 2


def test_retirement_keeps_a_locked_cover_and_a_hand_upload() -> None:
    licence, product, run = setup()
    go(run, product, ["a", "b"], {"a": png("red"), "b": png("blue")}, licence)
    cover = ProductImage.objects.get(product=product, image__source_url=REF.format("a"))
    media.lock_cover(cover, locked=True, ctx=CTX)
    media.upload_image(
        product,
        file=ContentFile(png("black"), name="hand.png"),
        title="hand",
        licence=licence,
        author="Vendor A",
        source_url="",
        ctx=CTX,
        reuse_library=False,
    )
    run2 = ImportRunFactory.create(source=run.source, kind=ImportRun.Kind.IMAGES, dry_run=False)
    go(run2, product, [], {}, licence, full=True)
    left = {r.image.source_url for r in ProductImage.objects.filter(product=product)}
    assert left == {REF.format("a"), ""}
    assert "retired: 1" in run2.log


def test_a_dry_run_retires_and_stores_nothing() -> None:
    licence, product, run = setup()
    go(run, product, ["a"], {"a": png("red")}, licence)
    run2 = ImportRunFactory.create(source=run.source, kind=ImportRun.Kind.IMAGES, dry_run=True)
    go(run2, product, [], {}, licence, full=True)
    assert ProductImage.objects.filter(product=product).count() == 1
    assert "retired: 1" in run2.log  # reported as what would happen


def test_the_default_fetcher_refuses_until_the_guarded_client_exists() -> None:
    licence, product, run = setup()
    with pytest.raises(PermanentJobError):
        tasks.images.func(run_id=run.pk, batch=batch(product, ["a"]), licence_code=licence.code)
    run.refresh_from_db()
    assert run.status == "failed"


def test_an_undecodable_batch_is_permanent_and_fails_the_run() -> None:
    licence, _product, run = setup()
    with pytest.raises(PermanentJobError):
        tasks.images.func(
            run_id=run.pk,
            batch=[{"nonsense": 1}],
            licence_code=licence.code,
            fetcher=FakeFetcher({}),
        )
    run.refresh_from_db()
    assert run.status == "failed"


def test_a_product_of_another_vendor_is_not_touched() -> None:
    licence, _, run = setup()
    other = ProductFactory.create()
    go(run, other, ["a"], {"a": png("red")}, licence)
    assert run.errors == 1
    assert not ProductImage.objects.filter(product=other).exists()


def test_the_job_retries_by_the_default_policy() -> None:
    from apps.core.tasks import DEFAULT_RETRY, retry_policy

    assert retry_policy(tasks.images) == DEFAULT_RETRY


def test_the_engine_plans_retirement_without_orm() -> None:
    known = [
        ie.KnownImage(1, "r1", "h1", False, False),
        ie.KnownImage(2, "r2", "h2", True, True),
        ie.KnownImage(3, "r3", "h3", False, False),
    ]
    assert ie.plan_retirement(known, {"r3"}) == [1]
