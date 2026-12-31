"""FIT.4 3/n: the shop's CSV upload page: report first, apply second, tenant isolation."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django.utils import translation

from apps.accounts.models import User
from apps.accounts.tests.mfa import verified_login
from apps.catalog.tests.factories import ProductFactory
from apps.fitment import csv_engine, tasks
from apps.fitment.models import (
    FitmentImport,
    FitmentLevel,
    FitmentNode,
    ProductFitment,
    StagedFitment,
)
from apps.fitment.tests.factories import (
    FitmentImportFactory,
    FitmentNodeFactory,
    StagedFitmentFactory,
)
from apps.manager import fitment_shop_views
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("english_interface")]

URL = "manager:shop:fitment_import"


@pytest.fixture
def vendor(db: None) -> Vendor:
    return VendorFactory.create(display_name="Shop One", status=Vendor.Status.ACTIVE)


@pytest.fixture
def owner(vendor: Vendor) -> User:
    return VendorMemberFactory.create(vendor=vendor, role="owner").user


@pytest.fixture
def signed_in(client: Client, owner: User) -> Client:
    verified_login(client, owner)
    return client


@pytest.fixture
def make() -> FitmentNode:
    node = FitmentNodeFactory.create(name="Make One")
    for level in FitmentLevel.objects.all():
        level.code = f"level_{level.position}"
        level.save()
    return node


def _csv(body: str) -> SimpleUploadedFile:
    header = "sku;mode;level_1;year_from;year_to;exclude\n"
    return SimpleUploadedFile("fit.csv", (header + body).encode(), content_type="text/csv")


@pytest.fixture(autouse=True)
def queued(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The jobs the page queues; nothing runs until a test runs them."""
    jobs: list[dict[str, Any]] = []
    monkeypatch.setattr(
        fitment_shop_views, "enqueue", lambda job, **kwargs: jobs.append({"job": job, **kwargs})
    )
    return jobs


def _post(client: Client, body: str, mode: str = "replace") -> Any:
    return client.post(reverse(URL), {"file": _csv(body), "load_mode": mode})


def _run(job: dict[str, Any]) -> None:
    kwargs = {k: v for k, v in job.items() if k not in ("job", "queueing_lock")}
    job["job"](**kwargs)


@pytest.fixture
def upload(queued: list[dict[str, Any]]) -> Callable[..., Any]:
    """Upload, run the queued check as the worker would, and read the batch's report page."""

    def run(client: Client, body: str, mode: str = "replace") -> Any:
        response = _post(client, body, mode)
        assert response.status_code == 302
        with translation.override("en"):  # a worker has no request language
            _run(queued.pop())
        return client.get(response["Location"])

    return run


def test_the_page_opens(signed_in: Client, make: FitmentNode) -> None:
    assert signed_in.get(reverse(URL)).status_code == 200


def test_an_upload_shows_the_report_and_writes_no_fitment(
    signed_in: Client, vendor: Vendor, make: FitmentNode, upload: Callable[..., Any]
) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    response = upload(signed_in, "P-1;specific;Make One;;;0\nNOPE;specific;Make One;;;0\n")
    assert response.status_code == 200  # type: ignore[attr-defined]
    assert response.context["report"]["ready"] == 1
    assert len(response.context["unmatched"]) == 1
    assert StagedFitment.objects.filter(vendor=vendor).count() == 2
    assert not ProductFitment.objects.exists()


def test_applying_writes_the_rows_once(
    signed_in: Client, vendor: Vendor, make: FitmentNode, upload: Callable[..., Any]
) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    response = upload(signed_in, "P-1;specific;Make One;;;0\n")
    batch = response.context["batch"]
    for _ in range(2):
        signed_in.post(reverse(URL), {"action": "apply", "batch": str(batch)})
    assert ProductFitment.objects.filter(product__sku="P-1", source="csv").count() == 1


def test_another_shops_batch_is_not_found(
    signed_in: Client, vendor: Vendor, make: FitmentNode
) -> None:
    theirs = StagedFitmentFactory.create(vendor=VendorFactory.create())
    response = signed_in.post(reverse(URL), {"action": "apply", "batch": str(theirs.batch)})
    assert response.status_code == 404
    assert signed_in.post(reverse(URL), {"action": "apply", "batch": "x"}).status_code == 404
    assert (
        signed_in.post(reverse(URL), {"action": "apply", "batch": str(uuid.uuid4())}).status_code
        == 404
    )


def test_a_large_batch_goes_to_the_background(
    signed_in: Client,
    vendor: Vendor,
    make: FitmentNode,
    monkeypatch: pytest.MonkeyPatch,
    upload: Callable[..., Any],
    queued: list[dict[str, Any]],
) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    response = upload(signed_in, "P-1;specific;Make One;;;0\n")
    batch = response.context["batch"]
    monkeypatch.setattr(fitment_shop_views, "BACKGROUND_ROWS", 0)
    signed_in.post(reverse(URL), {"action": "apply", "batch": str(batch)})
    assert len(queued) == 1
    assert queued[0]["job"] is tasks.apply_csv_batch
    assert not ProductFitment.objects.exists()


def test_the_task_applies_the_batch_for_its_actor(
    vendor: Vendor, owner: User, make: FitmentNode
) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    staged = StagedFitmentFactory.create(
        vendor=vendor,
        product=ProductFactory.create(vendor=vendor),
        node=make,
        declared_mode="specific",
        load_mode="replace",
    )
    tasks.apply_csv_batch(str(vendor.public_id), str(staged.batch), owner.pk, f"user:{owner.pk}")
    staged.refresh_from_db()
    assert staged.status == "applied"
    assert ProductFitment.objects.filter(product=staged.product, source="csv").exists()


def test_an_upload_without_the_verified_session_stages_nothing(
    client: Client, owner: User, make: FitmentNode
) -> None:
    client.force_login(owner)  # signed in, no second factor
    assert _post(client, "P-1;specific;Make One;;;0\n").status_code in (302, 403, 404)
    assert not FitmentImport.objects.exists()


def test_the_task_refuses_a_member_removed_in_the_meantime(
    vendor: Vendor, owner: User, make: FitmentNode
) -> None:
    from apps.vendors.models import VendorMember

    staged = StagedFitmentFactory.create(
        vendor=vendor,
        product=ProductFactory.create(vendor=vendor),
        node=make,
        declared_mode="specific",
        load_mode="replace",
    )
    VendorMember.objects.filter(vendor=vendor, user=owner).delete()
    with pytest.raises(PermissionDenied):
        tasks.apply_csv_batch(
            str(vendor.public_id), str(staged.batch), owner.pk, f"user:{owner.pk}"
        )
    staged.refresh_from_db()
    assert staged.status == "ready"
    assert not ProductFitment.objects.exists()


def test_a_successful_apply_redirects(
    signed_in: Client, vendor: Vendor, make: FitmentNode, upload: Callable[..., Any]
) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    batch = upload(signed_in, "P-1;specific;Make One;;;0\n").context["batch"]
    response = signed_in.post(reverse(URL), {"action": "apply", "batch": str(batch)})
    assert response.status_code == 302
    result = signed_in.get(response["Location"])
    assert result.status_code == 200
    assert result.context["result"]["applied"] == 1


def test_a_claimed_batch_is_not_queued_again(
    signed_in: Client,
    vendor: Vendor,
    make: FitmentNode,
    monkeypatch: pytest.MonkeyPatch,
    upload: Callable[..., Any],
    queued: list[dict[str, Any]],
) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    batch = upload(signed_in, "P-1;specific;Make One;;;0\n").context["batch"]
    StagedFitment.objects.filter(batch=batch).update(status=StagedFitment.Status.APPLYING)
    monkeypatch.setattr(fitment_shop_views, "BACKGROUND_ROWS", 0)
    response = signed_in.post(reverse(URL), {"action": "apply", "batch": str(batch)})
    assert response.status_code == 302
    assert queued == []


def test_an_oversized_file_is_refused_before_it_is_read(
    signed_in: Client, vendor: Vendor, make: FitmentNode, monkeypatch: pytest.MonkeyPatch
) -> None:
    from apps.fitment import csv_engine

    monkeypatch.setattr(csv_engine, "MAX_BYTES", 10)
    ProductFactory.create(vendor=vendor, sku="P-1")
    response = _post(signed_in, "P-1;specific;Make One;;;0\n")
    assert response.status_code == 200
    assert response.context["form"].errors
    assert not FitmentImport.objects.exists()


def test_the_upload_cap_fits_under_the_proxy_body_limit() -> None:
    from apps.fitment import csv_engine

    assert csv_engine.MAX_BYTES < 26 * 1024 * 1024  # Caddy request_body max_size (SEC.2)


def test_long_report_lists_are_capped(
    signed_in: Client,
    vendor: Vendor,
    make: FitmentNode,
    monkeypatch: pytest.MonkeyPatch,
    upload: Callable[..., Any],
) -> None:
    monkeypatch.setattr(fitment_shop_views, "REPORT_LIMIT", 2)
    body = "".join(f"NOPE-{n};specific;Make One;;;0\n" for n in range(5))
    response = upload(signed_in, body)
    assert response.status_code == 200  # type: ignore[attr-defined]
    assert len(response.context["unmatched"]) == 2
    assert response.context["unmatched_more"] == 3


def test_the_page_shows_the_file_errors_in_the_staff_language(
    signed_in: Client, vendor: Vendor, owner: User, make: FitmentNode, upload: Callable[..., Any]
) -> None:
    owner.preferred_language = "it"
    owner.save()
    response = upload(signed_in, "P-1;fits;Make One;;;0\n")
    too_big = signed_in.post(
        reverse(URL),
        {
            "file": SimpleUploadedFile("fit.csv", b"x" * (csv_engine.MAX_BYTES + 1)),
            "load_mode": "replace",
        },
    )
    html = response.content.decode()
    assert "Riga 2: la modalità &#x27;fits&#x27; deve essere specific o universal." in html
    assert "%(" not in html
    big = too_big.content.decode()
    assert f"Il file supera {csv_engine.MAX_BYTES // (1024 * 1024)} MiB." in big


def test_an_upload_only_stores_the_file_and_queues_the_check(
    signed_in: Client, vendor: Vendor, make: FitmentNode, queued: list[dict[str, Any]]
) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    response = _post(signed_in, "P-1;specific;Make One;;;0\n")
    record = FitmentImport.objects.get(vendor=vendor)
    assert response.status_code == 302
    assert str(record.batch) in response["Location"]
    assert record.status == "queued"
    assert record.content
    assert not StagedFitment.objects.exists()
    assert [job["job"] for job in queued] == [tasks.check_csv_import]
    page = signed_in.get(response["Location"])
    assert page.context["checking"] is True
    assert page.context["report"] is None


def test_an_upload_with_a_wrong_header_is_refused_at_once(
    signed_in: Client, make: FitmentNode, queued: list[dict[str, Any]]
) -> None:
    file = SimpleUploadedFile("fit.csv", b"sku;nope\nP-1;x\n")
    response = signed_in.post(reverse(URL), {"file": file, "load_mode": "replace"})
    assert response.status_code == 200
    assert response.context["form"].errors
    assert not FitmentImport.objects.exists()
    assert not queued


def test_the_check_reports_created_updated_and_removed_and_runs_once(
    signed_in: Client,
    vendor: Vendor,
    make: FitmentNode,
    queued: list[dict[str, Any]],
    upload: Callable[..., Any],
) -> None:
    other = FitmentNodeFactory.create(name="Make Two")
    ProductFactory.create(vendor=vendor, sku="P-1")
    ProductFactory.create(vendor=vendor, sku="P-2")
    batch = upload(signed_in, "P-1;specific;Make One;;;0\n").context["batch"]
    signed_in.post(reverse(URL), {"action": "apply", "batch": str(batch)})
    _post(signed_in, f"P-1;specific;{other.name};;;0\nP-2;universal;;;;0\n")
    job = queued.pop()
    _run(job)
    _run(job)  # a second run of the same job writes nothing more
    record = FitmentImport.objects.get(batch=job["batch"])
    report = record.report
    assert (report["created"], report["updated"], report["removed"]) == (1, 1, 1)
    assert record.status == "checked"
    assert not record.content
    assert StagedFitment.objects.filter(batch=record.batch).count() == 2
    assert ProductFitment.objects.filter(node=make).count() == 1  # nothing applied


def test_a_batch_cannot_be_applied_before_its_report(
    signed_in: Client, vendor: Vendor, make: FitmentNode, queued: list[dict[str, Any]]
) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    _post(signed_in, "P-1;specific;Make One;;;0\n")
    batch = queued[0]["batch"]
    response = signed_in.post(reverse(URL), {"action": "apply", "batch": batch})
    assert response.status_code == 302
    assert not ProductFitment.objects.exists()
    assert len(queued) == 1


def test_another_shops_import_is_neither_shown_nor_applied(
    signed_in: Client, vendor: Vendor, make: FitmentNode
) -> None:
    theirs = FitmentImportFactory.create(status="checked", report={"ready": 1})
    page = signed_in.get(reverse(URL), {"batch": str(theirs.batch)})
    assert page.context["report"] is None
    assert page.context["result"] is None
    response = signed_in.post(reverse(URL), {"action": "apply", "batch": str(theirs.batch)})
    assert response.status_code == 404


def test_a_failed_check_is_shown_and_keeps_nothing(
    signed_in: Client,
    vendor: Vendor,
    owner: User,
    make: FitmentNode,
    queued: list[dict[str, Any]],
) -> None:
    response = _post(signed_in, "P-1;specific;Make One;;;0\n")
    job = queued.pop()
    job["actor_id"] = VendorMemberFactory.create().user.pk  # not a member of this shop
    with pytest.raises(PermissionDenied):
        _run(job)
    record = FitmentImport.objects.get(vendor=vendor)
    assert record.status == "failed"
    assert not record.content
    assert not StagedFitment.objects.exists()
    assert signed_in.get(response["Location"]).context["failed"] is True
