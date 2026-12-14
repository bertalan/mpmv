"""ING.6 slice 2: the `ingest.images` job, run counters and retirement of dropped photos.

Done when (ING.6): changed photos are detected by hash, a locked cover is never replaced, a bad
file is rejected without stopping the others; also: the counters of a run say what happened, a
photo the source no longer offers is detached on a full import (never a locked cover nor a hand
upload) with an audit row, and a source that cannot be fetched fails the job for good.
"""

import io
from collections.abc import Mapping
from typing import Any
from unittest import mock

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
from apps.ingest import image_job, images, services, tasks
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


def run_task(
    run: ImportRun,
    entries: list[dict[str, Any]],
    licence: ImageLicence,
    files: Mapping[str, bytes | Exception],
) -> None:
    fetcher = FakeFetcher({REF.format(n): files[n] for n in files})
    with mock.patch.object(image_job, "get_fetcher", return_value=fetcher):
        tasks.images.func(run_id=run.pk, batch=entries, licence_code=licence.code)


def go(
    run: ImportRun,
    product: Product,
    names: list[str],
    files: Mapping[str, bytes | Exception],
    licence: ImageLicence,
    full: bool = False,
) -> ImportRun:
    run_task(run, batch(product, names, full), licence, files)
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
    go(run2, product, ["c"], {"c": png("green")}, licence, full=True)
    left = {r.image.source_url for r in ProductImage.objects.filter(product=product)}
    assert left == {REF.format("a"), REF.format("c"), ""}
    assert "retired: 1" in run2.log


def test_a_dry_run_retires_and_stores_nothing() -> None:
    licence, product, run = setup()
    go(run, product, ["a"], {"a": png("red")}, licence)
    run2 = ImportRunFactory.create(source=run.source, kind=ImportRun.Kind.IMAGES, dry_run=True)
    go(run2, product, ["b"], {"b": png("blue")}, licence, full=True)
    assert ProductImage.objects.filter(product=product).count() == 1
    assert "retired: 1" in run2.log  # reported as what would happen


def test_the_default_fetcher_is_the_guarded_one() -> None:
    from apps.ingest.image_fetch import GuardedImageFetcher

    assert isinstance(image_job.get_fetcher(), GuardedImageFetcher)


def test_a_private_address_in_a_batch_counts_as_an_error_and_the_rest_goes_on() -> None:
    licence, product, run = setup()
    ref = "https://127.0.0.1/p/1/a.png"
    entries = [(product.pk, [(ref, "a"), (REF.format("b"), "b")], False)]
    fetcher = FakeFetcher({REF.format("b"): png("blue")})

    class Mixed:
        def fetch(self, r: str) -> bytes:
            from apps.ingest.image_fetch import GuardedImageFetcher

            return GuardedImageFetcher().fetch(r) if r == ref else fetcher.fetch(r)

    totals = image_job.import_batch(run, entries, fetcher=Mixed(), licence=licence, ctx=CTX)
    assert (totals.counters["errors"], totals.counters["created"]) == (1, 1)
    assert "not fetched (BlockedAddress)" in totals.text()


def test_the_batch_returns_the_change_set_of_what_it_did() -> None:
    licence, product, run = setup()
    entries = [(product.pk, [(REF.format("a"), "a")], False)]
    totals = image_job.import_batch(
        run, entries, fetcher=FakeFetcher({REF.format("a"): png("red")}), licence=licence, ctx=CTX
    )
    assert totals.changes.summary()["create"] >= 1
    assert any(c.model == "catalog.productimage" for c in totals.changes.changes)


def test_an_undecodable_batch_is_permanent_and_fails_the_run() -> None:
    licence, _product, run = setup()
    with pytest.raises(PermanentJobError):
        tasks.images.func(
            run_id=run.pk,
            batch=[{"nonsense": 1}],
            licence_code=licence.code,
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


def other_run(run: ImportRun, dry_run: bool = False) -> ImportRun:
    return ImportRunFactory.create(source=run.source, kind=ImportRun.Kind.IMAGES, dry_run=dry_run)


def test_a_job_argument_cannot_select_the_fetcher() -> None:
    import inspect

    assert "fetcher" not in inspect.signature(tasks.images.func).parameters
    licence, product, run = setup()
    with pytest.raises(TypeError):
        tasks.images.func(  # type: ignore[call-arg]
            run_id=run.pk,
            batch=batch(product, ["a"]),
            licence_code=licence.code,
            fetcher=FakeFetcher({REF.format("a"): png("red")}),
        )
    assert not ProductImage.objects.filter(product=product).exists()


def test_the_job_modules_import_no_http_client() -> None:
    import pathlib
    import re

    for name in ("image_job.py", "images.py", "image_engine.py"):
        text = (pathlib.Path(image_job.__file__).parent / name).read_text()
        assert not re.search(
            r"^\s*(import|from)\s+(urllib|requests|httpx|http\.client)", text, re.M
        )


def test_a_value_error_inside_the_import_is_retried_not_permanent() -> None:
    licence, product, run = setup()
    with (
        mock.patch.object(image_job, "import_batch", side_effect=ValueError("pillow")),
        pytest.raises(ValueError, match="pillow"),
    ):
        tasks.images.func(run_id=run.pk, batch=batch(product, ["a"]), licence_code=licence.code)
    run.refresh_from_db()
    assert run.status == "running"


def test_a_redelivered_job_does_not_replay_a_finished_run() -> None:
    licence, product, run = setup()
    go(run, product, ["a"], {"a": png("red")}, licence)
    before = (run.status, run.created, run.log, run.finished_at)
    audits = AuditLog.objects.count()
    go(run, product, ["a"], {"a": png("red")}, licence)
    assert (run.status, run.created, run.log, run.finished_at) == before
    assert AuditLog.objects.count() == audits
    failed = other_run(run)
    with pytest.raises(PermanentJobError):
        tasks.images.func(run_id=failed.pk, batch=[{"x": 1}], licence_code=licence.code)
    tasks.images.func(run_id=failed.pk, batch=batch(product, ["a"]), licence_code=licence.code)
    failed.refresh_from_db()
    assert failed.status == "failed"


def test_counters_survive_a_retry_after_a_partial_attempt() -> None:
    licence, product, run = setup()
    second = ProductFactory.create(vendor=run.source.vendor)
    entries = [
        *batch(product, ["a", "b"]),
        {
            "product_id": second.pk,
            "images": [{"ref": REF.format("c"), "title": "c"}],
            "full": False,
        },
    ]
    files = {"a": png("red"), "b": png("blue"), "c": png("green")}
    real = images.import_product_images
    calls = {"n": 0}

    def flaky(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("database went away")
        return real(*args, **kwargs)

    with (
        mock.patch.object(images, "import_product_images", side_effect=flaky),
        pytest.raises(RuntimeError),
    ):
        run_task(run, entries, licence, files)
    run.refresh_from_db()
    assert run.status == "running"
    assert (run.seen, run.created) == (2, 2)
    run_task(run, entries, licence, files)
    run.refresh_from_db()
    assert run.status == "succeeded"
    assert (run.seen, run.created, run.unchanged) == (3, 3, 0)
    assert ProductImage.objects.filter(product__vendor=run.source.vendor).count() == 3


def test_an_empty_or_failed_full_offer_retires_nothing() -> None:
    licence, product, run = setup()
    go(run, product, ["a", "b"], {"a": png("red"), "b": png("blue")}, licence)
    empty = other_run(run)
    go(empty, product, [], {}, licence, full=True)
    assert ProductImage.objects.filter(product=product).count() == 2
    assert "retired: 0" in empty.log
    assert "no photos offered" in empty.log
    failing = other_run(run)
    go(
        failing,
        product,
        ["a", "b"],
        {n: image_job.FetchError("down") for n in "ab"},
        licence,
        full=True,
    )
    assert failing.errors == 2
    assert ProductImage.objects.filter(product=product).count() == 2


def test_same_bytes_under_a_new_reference_keep_the_only_picture() -> None:
    licence, product, run = setup()
    go(run, product, ["a"], {"a": png("red")}, licence)
    run2 = other_run(run)
    go(run2, product, ["b"], {"b": png("red")}, licence, full=True)
    assert run2.skipped == 1
    assert ProductImage.objects.filter(product=product).count() == 1
    assert "retired: 0" in run2.log


def test_a_cover_and_its_heir_retired_together_leave_the_kept_image_as_cover() -> None:
    licence, product, run = setup()
    go(
        run,
        product,
        ["a", "b", "c"],
        {"a": png("red"), "b": png("blue"), "c": png("green")},
        licence,
    )
    assert ProductImage.objects.get(product=product, image__source_url=REF.format("a")).is_cover
    run2 = other_run(run)
    go(run2, product, ["c"], {"c": png("green")}, licence, full=True)
    rows = list(ProductImage.objects.filter(product=product))
    assert [r.image.source_url for r in rows] == [REF.format("c")]
    assert rows[0].is_cover
    assert "retired: 2" in run2.log


def test_retirement_leaves_shared_library_entries_and_variant_or_language_rows() -> None:
    from apps.catalog.tests.factories import ProductImageFactory

    licence, product, run = setup()
    go(run, product, ["a", "b"], {"a": png("red"), "b": png("blue")}, licence)
    gone = ProductImage.objects.get(product=product, image__source_url=REF.format("a"))
    sibling = ProductFactory.create(vendor=run.source.vendor)
    shared = ProductImageFactory.create(product=sibling, image=gone.image)
    lang = ProductImageFactory.create(product=product, image=gone.image, language="it")
    run2 = other_run(run)
    go(run2, product, ["b"], {"b": png("blue")}, licence, full=True)
    assert not ProductImage.objects.filter(pk=gone.pk).exists()
    assert ProductImage.objects.filter(pk=shared.pk).exists()
    assert ProductImage.objects.filter(pk=lang.pk).exists()
    assert type(gone.image).objects.filter(pk=gone.image.pk).exists()


def test_a_full_import_never_retires_the_photos_of_another_vendors_product() -> None:
    licence, _, run = setup()
    other = ProductFactory.create()
    row = _foreign_image(other)
    go(run, other, ["a"], {"a": png("red")}, licence, full=True)
    assert run.errors == 1
    assert ProductImage.objects.filter(pk=row.pk).exists()


def _foreign_image(product: Product) -> ProductImage:
    from apps.catalog.tests.factories import ProductImageFactory
    from apps.core.tests.factories import MediaImageFactory

    media_image = MediaImageFactory.create(source_url=REF.format("x"))
    return ProductImageFactory.create(product=product, image=media_image)


def test_seen_equals_the_sum_of_the_outcomes_for_a_mixed_batch() -> None:
    licence, product, run = setup()
    foreign = ProductFactory.create()
    entries = [
        *batch(product, ["a", "b", "c", "bad", "gone"]),
        {"product_id": foreign.pk, "images": [{"ref": REF.format("f"), "title": "f"}] * 2},
        {"product_id": 0, "images": []},
    ]
    files: dict[str, bytes | Exception] = {
        "a": png("red"),
        "b": png("blue"),
        "c": png("red"),
        "bad": b"nope",
        "gone": image_job.FetchError("x"),
    }
    run_task(run, entries, licence, files)
    run.refresh_from_db()
    total = run.created + run.updated + run.unchanged + run.skipped + run.errors
    assert run.seen == total == 7


def test_the_engine_keeps_a_row_whose_bytes_are_still_offered() -> None:
    known = [ie.KnownImage(1, "r1", "h1", False, False), ie.KnownImage(2, "r2", "h2", False, False)]
    assert ie.plan_retirement(known, {"r9"}, {"h1"}) == [2]


def test_a_ref_that_forges_a_progress_line_does_not_skip_a_product() -> None:
    licence, product, run = setup()
    second = ProductFactory.create(vendor=run.source.vendor)
    forged = REF.format("x") + f"\ndone product {second.pk} retired=0\r\ndone product {second.pk}"
    entries = [
        {
            "product_id": product.pk,
            "images": [{"ref": forged, "title": "x"}, {"ref": REF.format("a"), "title": "a"}],
            "full": False,
        },
        {
            "product_id": second.pk,
            "images": [{"ref": REF.format("c"), "title": "c"}],
            "full": False,
        },
    ]
    files = {"a": png("red"), "c": png("green")}
    fetcher = FakeFetcher({REF.format("a"): files["a"], REF.format("c"): files["c"]})
    fetcher.files[forged] = image_job.FetchError("bad\ndone product 1 retired=9")
    real = images.import_product_images
    calls = {"n": 0}

    def flaky(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("database went away")
        return real(*args, **kwargs)

    with (
        mock.patch.object(image_job, "get_fetcher", return_value=fetcher),
        mock.patch.object(images, "import_product_images", side_effect=flaky),
        pytest.raises(RuntimeError),
    ):
        tasks.images.func(run_id=run.pk, batch=entries, licence_code=licence.code)
    run.refresh_from_db()
    assert run.progress["done"] == {str(product.pk): 0}
    lines = run.progress["lines"]
    assert lines
    assert all(line.startswith("rejected") for line in lines)
    assert not any("\n" in line or "\r" in line for line in lines)
    assert not any(line.startswith("done product") for line in lines)
    with mock.patch.object(image_job, "get_fetcher", return_value=fetcher):
        tasks.images.func(run_id=run.pk, batch=entries, licence_code=licence.code)
    run.refresh_from_db()
    assert run.status == "succeeded"
    assert ProductImage.objects.filter(product=second).count() == 1
    assert (run.seen, run.created, run.errors) == (3, 2, 1)


def test_vendor_text_is_escaped_and_capped_in_the_log() -> None:
    assert image_job.clean("a\nb\x1b[0m") == "a\\nb\\x1b[0m"
    assert len(image_job.clean("x" * 5000)) == image_job.MAX_LOG_TEXT
    assert image_job.clean("x" * 5000).endswith("...")


def test_the_run_stays_running_between_retries_and_fails_after_the_last() -> None:
    from types import SimpleNamespace

    from apps.core.tasks import DEFAULT_RETRY

    _licence, product, run = setup()
    audits = AuditLog.objects.filter(action="ingest.run.status_changed").count()
    middle = SimpleNamespace(job=SimpleNamespace(attempts=DEFAULT_RETRY.max_attempts - 1))
    last = SimpleNamespace(job=SimpleNamespace(attempts=DEFAULT_RETRY.max_attempts))
    with (
        mock.patch.object(image_job, "import_batch", side_effect=RuntimeError("db down")),
        mock.patch("apps.ingest.tasks.raise_alert") as alert,
    ):
        with pytest.raises(RuntimeError):
            tasks.images.func(middle, run_id=run.pk, batch=batch(product, ["a"]))
        run.refresh_from_db()
        assert run.status == "running"
        alert.assert_not_called()
        with pytest.raises(RuntimeError):
            tasks.images.func(last, run_id=run.pk, batch=batch(product, ["a"]))
    run.refresh_from_db()
    assert run.status == "failed"
    assert run.finished_at is not None
    assert run.errors == 1
    alert.assert_called_once()
    assert alert.call_args.args[0].key == "ingest.images.failed"
    assert AuditLog.objects.filter(action="ingest.run.status_changed").count() > audits


def last_attempt_context() -> Any:
    return mock.Mock(job=mock.Mock(attempts=99))


def test_a_failing_start_transition_on_the_last_attempt_closes_the_run_and_alerts() -> None:
    licence, product, run = setup()
    run.source.write_enabled = False
    run.source.save()
    with (
        mock.patch.object(tasks, "raise_alert") as alert,
        pytest.raises(Exception, match="no longer enabled"),
    ):
        tasks.images.func(
            last_attempt_context(),
            run_id=run.pk,
            batch=batch(product, ["a"]),
            licence_code=licence.code,
        )
    run.refresh_from_db()
    assert run.status in {"failed", "cancelled"}
    assert run.finished_at is not None
    assert alert.call_count == 1


def test_a_failing_final_transition_on_the_last_attempt_fails_the_run_and_alerts() -> None:
    licence, product, run = setup()
    real = services.transition_run

    def boom(run_: ImportRun, target: str, **kwargs: Any) -> Any:
        if target == "succeeded":
            raise RuntimeError("database went away")
        return real(run_, target, **kwargs)

    with (
        mock.patch.object(tasks, "raise_alert") as alert,
        mock.patch.object(services, "transition_run", side_effect=boom),
        mock.patch.object(
            image_job, "get_fetcher", return_value=FakeFetcher({REF.format("a"): png("red")})
        ),
        pytest.raises(RuntimeError),
    ):
        tasks.images.func(
            last_attempt_context(),
            run_id=run.pk,
            batch=batch(product, ["a"]),
            licence_code=licence.code,
        )
    run.refresh_from_db()
    assert run.status == "failed"
    assert alert.call_count == 1


def test_a_failing_start_transition_before_the_last_attempt_is_only_retried() -> None:
    licence, product, run = setup()
    run.source.write_enabled = False
    run.source.save()
    with (
        mock.patch.object(tasks, "raise_alert") as alert,
        pytest.raises(Exception, match="no longer enabled"),
    ):
        tasks.images.func(
            mock.Mock(job=mock.Mock(attempts=1)),
            run_id=run.pk,
            batch=batch(product, ["a"]),
            licence_code=licence.code,
        )
    run.refresh_from_db()
    assert run.status == "queued"
    assert alert.call_count == 0


def test_many_rejected_photos_keep_a_capped_log_written_once() -> None:
    licence, product, run = setup()
    total = image_job.MAX_LOG_LINES + 30
    names = [f"bad{i}" for i in range(total)]
    files = {n: f"not an image {n}".encode() for n in names}
    saves: list[int] = []
    real = image_job._save_progress

    def counting(run_: ImportRun, totals: Any) -> None:
        saves.append(len(totals.lines))
        real(run_, totals)

    many = [
        {"product_id": product.pk, "images": [{"ref": REF.format(n), "title": n} for n in names]},
        *[
            {"product_id": ProductFactory.create(vendor=run.source.vendor).pk, "images": []}
            for _ in range(3)
        ],
    ]
    with mock.patch.object(image_job, "_save_progress", side_effect=counting):
        run_task(run, many, licence, files)
    run.refresh_from_db()
    assert run.status == "succeeded"
    assert run.errors == total
    assert len(run.progress["lines"]) == image_job.MAX_LOG_LINES
    assert run.progress["more"] == 30
    assert "... 30 more" in run.log
    assert len(run.log.splitlines()) <= image_job.MAX_LOG_LINES + 3
    assert len(saves) == 4


def test_a_fetcher_failure_on_a_retry_appends_to_what_was_logged() -> None:
    licence, product, run = setup()
    second = ProductFactory.create(vendor=run.source.vendor)
    entries = [
        *batch(product, ["bad"]),
        {"product_id": second.pk, "images": [{"ref": REF.format("c"), "title": "c"}]},
    ]
    real = images.import_product_images
    calls = {"n": 0}

    def flaky(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("database went away")
        return real(*args, **kwargs)

    with (
        mock.patch.object(images, "import_product_images", side_effect=flaky),
        pytest.raises(RuntimeError),
    ):
        run_task(run, entries, licence, {"bad": b"not an image", "c": png("red")})
    with pytest.raises(PermanentJobError):
        run_task(run, entries, licence, {"bad": b"x", "c": image_job.FetcherUnavailable("down")})
    run.refresh_from_db()
    assert run.status == "failed"
    assert f"rejected {REF.format('bad')}" in run.log
    assert "down" in run.log


def test_a_stale_duplicate_delivery_does_not_double_count_a_finished_product() -> None:
    licence, product, run = setup()
    stale = ImportRun.objects.select_related("source__vendor").get(pk=run.pk)
    fetcher = FakeFetcher({REF.format("a"): png("red")})
    entries = image_job.decode_batch(batch(product, ["a"]))
    kwargs: dict[str, Any] = {"fetcher": fetcher, "licence": licence, "ctx": CTX}
    image_job.import_batch(run, entries, **kwargs)
    totals = image_job.import_batch(stale, entries, **kwargs)  # sees the row lock's fresh state
    run.refresh_from_db()
    assert (run.seen, run.created) == (1, 1)
    assert totals.counters["created"] == 1
    assert ProductImage.objects.filter(product=product).count() == 1
