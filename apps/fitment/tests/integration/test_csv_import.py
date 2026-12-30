"""FIT.4 2/n: staging and applying a fitment CSV (spec 17 §17.3.3)."""

import uuid

import pytest
from django.core.exceptions import PermissionDenied

from apps.catalog.tests.factories import ProductFactory
from apps.core.audit import AuditContext, user_context
from apps.core.models import AuditLog
from apps.fitment import csv_import, services
from apps.fitment.models import (
    FitmentNode,
    ProductFitment,
    ProductFitmentState,
    StagedFitment,
)
from apps.fitment.services import FitmentError, RowInput
from apps.fitment.tests.factories import (
    FitmentNodeAliasFactory,
    FitmentNodeFactory,
    StagedFitmentFactory,
)
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("english_interface")]

CTX = AuditContext(actor_label="system:test", source="task")
HEADER = "sku;mode;level_1;level_2;level_3;year_from;year_to;exclude\n"


@pytest.fixture
def tree() -> dict[str, FitmentNode]:
    make = FitmentNodeFactory.create(name="Make One")
    a = FitmentNodeFactory.create(name="Model A", parent=make)
    b = FitmentNodeFactory.create(name="Model B", parent=make)
    FitmentNodeFactory.create(name="Variant 2", parent=a)  # makes the third level exist
    return {"make": make, "a": a, "b": b}


@pytest.fixture(autouse=True)
def codes(tree: dict[str, FitmentNode]) -> None:
    from apps.fitment.models import FitmentLevel

    for level in FitmentLevel.objects.all():
        level.code = f"level_{level.position}"
        level.save()


@pytest.fixture
def vendor() -> Vendor:
    return VendorFactory.create()


def stage(
    vendor: Vendor, text: str, mode: str = "replace", *, dry_run: bool = False
) -> csv_import.StageReport:
    return csv_import.stage_csv(vendor, HEADER + text, mode, ctx=CTX, dry_run=dry_run)


def test_dry_run_stages_nothing(vendor: Vendor) -> None:
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    report = stage(vendor, f"{product.sku};specific;Make One;Model A;;;;0\n", dry_run=True)
    assert report.ready == 1
    assert report.batch is None
    assert len(report.changes.changes) == 1
    assert not StagedFitment.objects.exists()


def test_default_is_a_dry_run(vendor: Vendor) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    csv_import.stage_csv(vendor, HEADER + "P-1;specific;Make One;;;;;0\n", "replace", ctx=CTX)
    assert not StagedFitment.objects.exists()


def test_apply_writes_rows_with_csv_source_and_audit(vendor: Vendor) -> None:
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    other = ProductFactory.create(vendor=vendor, sku="P-2")
    report = stage(
        vendor,
        "p-1 ;specific;make one;MODEL A;;;;0\n"
        "P-1;specific;Make One;Model B;;;;1\n"
        "P-2;universal;;;;;;0\n",
    )
    assert report.batch is not None
    dry = csv_import.apply_staged(vendor, report.batch, ctx=CTX)
    assert dry.applied == 2
    assert not ProductFitment.objects.exists()
    result = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert result.applied == 2
    rows = ProductFitment.objects.filter(product=product)
    assert rows.count() == 2
    assert {r.source for r in rows} == {"csv"}
    assert ProductFitmentState.objects.get(product=other).mode == "universal"
    assert AuditLog.objects.filter(action=csv_import.CSV_APPLIED).count() == 1
    assert AuditLog.objects.filter(action=services.PRODUCT_FITMENT_SET).count() == 2
    assert not StagedFitment.objects.exclude(status="applied").exists()


def test_replace_swaps_rows_and_add_keeps_them(
    vendor: Vendor, tree: dict[str, FitmentNode]
) -> None:
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    services.set_product_fitment(product, "specific", [RowInput(tree["a"])], "manual", ctx=CTX)
    added = stage(vendor, "P-1;specific;Make One;Model B;;;;0\n", "add")
    assert added.batch is not None
    csv_import.apply_staged(vendor, added.batch, ctx=CTX, dry_run=False)
    assert set(
        ProductFitment.objects.filter(product=product).values_list("node__name", flat=True)
    ) == {
        "Model A",
        "Model B",
    }
    replaced = stage(vendor, "P-1;specific;Make One;;;;;0\n", "replace")
    assert replaced.batch is not None
    csv_import.apply_staged(vendor, replaced.batch, ctx=CTX, dry_run=False)
    assert list(
        ProductFitment.objects.filter(product=product).values_list("node__name", flat=True)
    ) == ["Make One"]


def test_add_to_a_universal_product_is_skipped(vendor: Vendor) -> None:
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    services.set_product_fitment(product, "universal", [], "manual", ctx=CTX)
    report = stage(vendor, "P-1;specific;Make One;;;;;0\n", "add")
    assert report.batch is not None
    result = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert result.applied == 0
    assert "fits everything" in result.skipped[0]


def test_unmatched_names_are_kept_with_a_reason_and_block_their_sku(vendor: Vendor) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    ProductFactory.create(vendor=vendor, sku="P-2")
    report = stage(
        vendor,
        "P-1;specific;Make One;Model A;;;;0\n"
        "P-1;specific;Make One;Nope;;;;0\n"
        "P-2;specific;Make One;;;;;0\n",
    )
    assert report.ready == 2
    assert report.unmatched == ["Line 3: no active level_2 named 'Nope' here."]
    assert StagedFitment.objects.filter(status="unmatched").count() == 1
    assert report.batch is not None
    result = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert result.applied == 1
    assert "needs review" in result.skipped[0]
    assert ProductFitment.objects.count() == 1


def test_an_alias_matches_and_a_proposed_node_does_not(
    vendor: Vendor, tree: dict[str, FitmentNode]
) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    FitmentNodeAliasFactory.create(node=tree["a"], alias="Old A")
    FitmentNodeFactory.create(name="Draft", parent=tree["make"], status="proposed")
    report = stage(vendor, "P-1;specific;Make One;Old A;;;;0\nP-1;specific;Make One;Draft;;;;0\n")
    assert report.ready == 1
    assert len(report.unmatched) == 1


def test_another_vendors_sku_is_refused(vendor: Vendor) -> None:
    ProductFactory.create(vendor=VendorFactory.create(), sku="THEIRS")
    report = stage(vendor, "THEIRS;specific;Make One;;;;;0\n")
    assert report.ready == 0
    assert "matches no product of this shop" in report.unmatched[0]
    assert report.batch is not None
    result = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert result.applied == 0
    assert not ProductFitment.objects.exists()


def test_a_bad_header_stages_nothing_and_a_bad_mode_raises(vendor: Vendor) -> None:
    report = csv_import.stage_csv(vendor, "sku;nope\nx;y\n", "replace", ctx=CTX, dry_run=False)
    assert report.errors
    assert report.batch is None
    with pytest.raises(FitmentError):
        csv_import.stage_csv(vendor, HEADER, "merge", ctx=CTX)


def test_a_feed_refresh_leaves_csv_rows_alone(vendor: Vendor, tree: dict[str, FitmentNode]) -> None:
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    report = stage(vendor, "P-1;specific;Make One;Model A;;;;0\n")
    assert report.batch is not None
    csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    services.set_product_fitment(product, "specific", [RowInput(tree["b"])], "feed", ctx=CTX)
    sources = dict(
        ProductFitment.objects.filter(product=product).values_list("node__name", "source")
    )
    assert sources == {"Model A": "csv", "Model B": "feed"}


def test_a_rule_break_skips_that_product_only(vendor: Vendor) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    ProductFactory.create(vendor=vendor, sku="P-2")
    report = stage(
        vendor,
        "P-1;specific;Make One;Model A;;;;1\nP-2;specific;Make One;;;;;0\n",
    )
    assert report.batch is not None
    result = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert result.applied == 1
    assert "P-1" in result.skipped[0]
    assert StagedFitment.objects.get(sku="P-1").status == "refused"
    assert ProductFitment.objects.filter(product__sku="P-2").exists()


def test_an_applied_row_is_not_applied_twice(vendor: Vendor, tree: dict[str, FitmentNode]) -> None:
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    done = StagedFitmentFactory.create(
        vendor=vendor, product=product, node=tree["a"], status=StagedFitment.Status.APPLIED
    )
    result = csv_import.apply_staged(vendor, done.batch, ctx=CTX, dry_run=False)
    assert result.applied == 0
    assert not ProductFitment.objects.exists()


def test_add_with_a_universal_row_never_removes_rows(
    vendor: Vendor, tree: dict[str, FitmentNode]
) -> None:
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    services.set_product_fitment(product, "specific", [RowInput(tree["a"])], "manual", ctx=CTX)
    report = stage(vendor, "P-1;universal;;;;;;0\n", "add")
    assert report.batch is not None
    result = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert result.applied == 0
    assert result.skipped == ["P-1: it already lists models: use replace."]
    assert ProductFitment.objects.filter(product=product).count() == 1
    assert ProductFitmentState.objects.get(product=product).mode == "specific"


def test_add_universal_on_an_undeclared_or_universal_product(vendor: Vendor) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    done = ProductFactory.create(vendor=vendor, sku="P-2")
    services.set_product_fitment(done, "universal", [], "manual", ctx=CTX)
    report = stage(vendor, "P-1;universal;;;;;;0\nP-2;universal;;;;;;0\n", "add")
    assert report.batch is not None
    result = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert result.applied == 1
    assert result.skipped == ["P-2: it already fits everything."]


def test_add_keeps_the_source_of_existing_rows(
    vendor: Vendor, tree: dict[str, FitmentNode]
) -> None:
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    services.set_product_fitment(product, "specific", [RowInput(tree["a"])], "feed", ctx=CTX)
    services.set_product_fitment(product, "specific", [RowInput(tree["a"])], "manual", ctx=CTX)
    services.set_product_fitment(
        product,
        "specific",
        [RowInput(tree["a"], source="feed"), RowInput(tree["make"], source="manual")],
        "manual",
        ctx=CTX,
    )
    report = stage(vendor, "P-1;specific;Make One;Model B;;;;0\n", "add")
    assert report.batch is not None
    csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    sources = dict(
        ProductFitment.objects.filter(product=product).values_list("node__name", "source")
    )
    assert sources == {"Model A": "feed", "Make One": "manual", "Model B": "csv"}


def test_another_vendors_actor_is_refused_before_any_write(
    vendor: Vendor,
) -> None:
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    report = stage(vendor, "P-1;specific;Make One;Model A;;;;0\n")
    assert report.batch is not None
    outsider = VendorMemberFactory.create()
    base = user_context(outsider.user, "127.0.0.1")
    ctx = AuditContext(actor_id=base.actor_id, actor_label=base.actor_label, source="vendor")
    with pytest.raises(PermissionDenied):
        csv_import.apply_staged(vendor, report.batch, ctx=ctx, dry_run=False)
    assert not ProductFitment.objects.filter(product=product).exists()
    assert StagedFitment.objects.filter(batch=report.batch, status="ready").count() == 1
    assert not AuditLog.objects.filter(action=csv_import.CSV_APPLIED).exists()


def test_a_sku_mixing_universal_and_specific_is_refused_at_staging(vendor: Vendor) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    report = stage(vendor, "P-1;specific;Make One;Model A;;;;0\nP-1;universal;;;;;;0\n")
    assert report.errors
    assert report.ready == 1


def _outsider_ctx() -> AuditContext:
    base = user_context(VendorMemberFactory.create().user, "127.0.0.1")
    return AuditContext(actor_id=base.actor_id, actor_label=base.actor_label, source="vendor")


def test_another_vendors_actor_is_refused_before_staging(vendor: Vendor) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    with pytest.raises(PermissionDenied):
        csv_import.stage_csv(
            vendor,
            HEADER + "P-1;specific;Make One;;;;;0\n",
            "replace",
            ctx=_outsider_ctx(),
            dry_run=False,
        )
    assert not StagedFitment.objects.exists()


def test_apply_dry_run_writes_nothing(vendor: Vendor) -> None:
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    report = stage(vendor, "P-1;specific;Make One;Model A;;;;0\n")
    assert report.batch is not None
    before = AuditLog.objects.count()
    result = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=True)
    assert result.applied == 1
    assert not result.changes.is_empty
    assert not ProductFitment.objects.filter(product=product).exists()
    assert not ProductFitmentState.objects.filter(product=product).exists()
    assert StagedFitment.objects.filter(batch=report.batch, status="ready").count() == 1
    assert AuditLog.objects.count() == before


def test_a_batch_of_another_vendor_is_not_applied(vendor: Vendor) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    report = stage(vendor, "P-1;specific;Make One;Model A;;;;0\n")
    assert report.batch is not None
    stranger = VendorFactory.create()
    result = csv_import.apply_staged(stranger, report.batch, ctx=CTX, dry_run=False)
    assert result.applied == 0
    assert not ProductFitment.objects.exists()
    assert StagedFitment.objects.get(batch=report.batch).status == "ready"


def test_apply_locks_the_staged_rows(vendor: Vendor) -> None:
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    ProductFactory.create(vendor=vendor, sku="P-1")
    report = stage(vendor, "P-1;specific;Make One;Model A;;;;0\n")
    assert report.batch is not None
    with CaptureQueriesContext(connection) as queries:
        csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert any("FOR UPDATE" in q["sql"] and "fitment_stagedfitment" in q["sql"] for q in queries)


def test_header_level_codes_are_casefolded(vendor: Vendor) -> None:
    from apps.fitment.models import FitmentLevel

    first = FitmentLevel.objects.order_by("position").first()
    assert first is not None
    first.code = "Level_1"
    first.save()
    ProductFactory.create(vendor=vendor, sku="P-1")
    report = stage(vendor, "P-1;specific;Make One;;;;;0\n")
    assert report.errors == []
    assert report.ready == 1


def _applied_audits() -> int:
    return AuditLog.objects.filter(action=csv_import.CSV_APPLIED).count()


def test_a_batch_claimed_by_another_apply_writes_nothing(vendor: Vendor) -> None:
    """A second apply running at the same time finds the rows claimed and writes nothing."""
    product = ProductFactory.create(vendor=vendor, sku="P-1")
    report = stage(vendor, "P-1;specific;Make One;Model A;;;;0\n")
    assert report.batch is not None
    StagedFitment.objects.filter(batch=report.batch).update(status=StagedFitment.Status.APPLYING)
    result = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert result.applied == 0
    assert result.changes.is_empty
    assert not ProductFitment.objects.filter(product=product).exists()
    assert _applied_audits() == 0
    assert StagedFitment.objects.get(batch=report.batch).status == "applying"


def test_a_second_apply_of_the_same_batch_writes_nothing(vendor: Vendor) -> None:
    ProductFactory.create(vendor=vendor, sku="P-1")
    report = stage(vendor, "P-1;specific;Make One;Model A;;;;0\n")
    assert report.batch is not None
    csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    rows, audits = ProductFitment.objects.count(), AuditLog.objects.count()
    result = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert result.applied == 0
    assert ProductFitment.objects.count() == rows
    assert AuditLog.objects.count() == audits


def test_apply_leaves_no_row_claimed(vendor: Vendor) -> None:
    """Every claimed row ends applied or refused with its reason, a skipped product included."""
    ProductFactory.create(vendor=vendor, sku="P-1")
    ProductFactory.create(vendor=vendor, sku="P-2")
    report = stage(
        vendor,
        "P-1;specific;Make One;Model A;;;;0\nP-2;specific;Make One;Model A;;;;0\n"
        "P-2;specific;Make One;Nope;;;;0\n",
    )
    assert report.batch is not None
    csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    statuses = dict(StagedFitment.objects.filter(batch=report.batch).values_list("line", "status"))
    assert statuses == {2: "applied", 3: "refused", 4: "unmatched"}
    assert StagedFitment.objects.get(batch=report.batch, line=3).reason


def test_set_product_fitment_locks_nodes_in_a_fixed_order(
    vendor: Vendor, tree: dict[str, FitmentNode]
) -> None:
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    product = ProductFactory.create(vendor=vendor)
    with CaptureQueriesContext(connection) as queries:
        services.set_product_fitment(
            product,
            "specific",
            [RowInput(tree["b"]), RowInput(tree["a"])],
            "csv",
            ctx=CTX,
            dry_run=False,
        )
    node_locks = [
        q["sql"]
        for q in queries
        if "FOR UPDATE" in q["sql"] and 'FROM "fitment_fitmentnode"' in q["sql"]
    ]
    assert node_locks
    assert all("ORDER BY" in sql for sql in node_locks)


def test_an_exception_releases_the_unapplied_claimed_rows(
    vendor: Vendor, monkeypatch: pytest.MonkeyPatch
) -> None:
    for sku in ("P-1", "P-2", "P-3"):
        ProductFactory.create(vendor=vendor, sku=sku)
    report = stage(
        vendor,
        "P-1;specific;Make One;;;;;0\nP-2;specific;Make One;;;;;0\nP-3;specific;Make One;;;;;0\n",
    )
    assert report.batch is not None
    real = services.set_product_fitment
    calls: list[str] = []

    def flaky(product, *args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(product.sku)
        if len(calls) == 2:
            raise RuntimeError("boom")
        return real(product, *args, **kwargs)

    monkeypatch.setattr(csv_import, "set_product_fitment", flaky)
    with pytest.raises(RuntimeError):
        csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    statuses = dict(StagedFitment.objects.values_list("sku", "status"))
    assert statuses == {"P-1": "applied", "P-2": "ready", "P-3": "ready"}
    monkeypatch.setattr(csv_import, "set_product_fitment", real)
    again = csv_import.apply_staged(vendor, report.batch, ctx=CTX, dry_run=False)
    assert again.applied == 2


def test_the_report_and_the_stored_reasons_are_in_the_active_language(vendor: Vendor) -> None:
    from django.utils import translation

    text = "NOPE;specific;Make One;;;;;0\nA;fits;Make One;;;;;0\n"
    with translation.override("it"):
        report = stage(vendor, text)
    assert report.errors == ["Riga 3: la modalità 'fits' deve essere specific o universal."]
    assert report.unmatched == [
        "Riga 2: il SKU non corrisponde a nessun prodotto di questo negozio."
    ]
    staged = StagedFitment.objects.get(vendor=vendor, line=2)
    assert staged.reason == "il SKU non corrisponde a nessun prodotto di questo negozio."
    assert "%(" not in report.unmatched[0]
    with translation.override("it"):
        assert csv_import.batch_problems(vendor, report.batch or uuid.uuid4(), limit=5)[
            0
        ].startswith("Riga 2 (NOPE): ")
