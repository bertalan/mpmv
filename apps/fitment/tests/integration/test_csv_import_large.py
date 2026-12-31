"""FIT.4 4/n: the Done-when size, 100 000 rows loaded by the background job (spec 17 §17.3.3).

The upload stages the file (`stage_csv`), then `tasks.apply_csv_batch` writes it. The bounds
below pin what the code does today: staging is set-based, applying costs a fixed number of
queries per product (not per row) plus one per row that changes in place.
"""

import logging
import time
import tracemalloc
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from django.db import connection

from apps.catalog.engine import sku_match_key
from apps.catalog.models import Product
from apps.catalog.tests.factories import ProductFactory
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.fitment import csv_import, services, tasks
from apps.fitment.models import FitmentLevel, FitmentNode, ProductFitment, StagedFitment
from apps.fitment.tests.factories import (
    FitmentNodeFactory,
    ProductFitmentFactory,
    ProductFitmentStateFactory,
)
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory

# transaction=True: the job commits product by product, as it does in the worker.
pytestmark = [pytest.mark.slow, pytest.mark.django_db(transaction=True)]

ROWS = 100_000
MODELS = 50  # rows per product
PRODUCTS = 1998  # listed with every model; their rows are all ready
MANUAL = 100  # of them, already declare one model by hand: updated, not created
UNKNOWN = 50  # rows of a SKU the shop does not have
MAX_STAGE_QUERIES = 100  # measured: 59, bulk inserts of 2000 rows
QUERIES_PER_PRODUCT = 18  # measured: 16
MAX_STAGE_BYTES = 300 * 1024 * 1024  # measured: 179 MiB
MAX_APPLY_BYTES = 750 * 1024 * 1024  # measured: 564 MiB


class _Meter:
    """Queries, seconds and peak traced memory of a block (the SQL text is not kept)."""

    def __init__(self) -> None:
        self.queries = 0
        self.peak = 0
        self.seconds = 0.0

    def run[R](self, call: Callable[[], R]) -> R:
        def count(execute: Callable[..., Any], *args: Any) -> Any:
            self.queries += 1
            return execute(*args)

        tracemalloc.start()
        started = time.monotonic()
        try:
            with connection.execute_wrapper(count):
                return call()
        finally:
            self.seconds = time.monotonic() - started
            self.peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()


def _write_csv(path: Path, skus: list[str], blocked_sku: str) -> None:
    """Exactly `ROWS` rows, written line by line."""
    with path.open("w", encoding="utf-8") as out:
        out.write("sku;mode;level_1;level_2;year_from;year_to;exclude\n")
        for sku in skus:
            for model in range(MODELS):
                out.write(f"{sku};specific;Make;Model {model};;;0\n")
        for model in range(MODELS - 1):
            out.write(f"{blocked_sku};specific;Make;Model {model};;;0\n")
        out.write(f"{blocked_sku};specific;Make;No Such Model;;;0\n")
        for line in range(UNKNOWN):
            out.write(f"UNKNOWN-{line};specific;Make;Model 0;;;0\n")


def test_a_file_of_100_000_rows_loads_with_a_report(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    make = FitmentNodeFactory.create(name="Make")
    models: list[FitmentNode] = [
        FitmentNodeFactory.create(name=f"Model {n}", parent=make) for n in range(MODELS)
    ]
    for level in FitmentLevel.objects.all():
        level.code = f"level_{level.position}"
        level.save()
    vendor = VendorFactory.create()
    member = VendorMemberFactory.create(vendor=vendor)
    built = ProductFactory.build_batch(PRODUCTS + 1, vendor=vendor)
    for product in built:  # bulk_create skips save(), which sets the match key
        product.sku_key = sku_match_key(product.sku)
    products = Product.objects.bulk_create(built)
    by_hand = [
        ProductFitmentFactory.create(product=product, node=models[0])
        for product in products[:MANUAL]
    ]
    for product in products[:MANUAL]:
        ProductFitmentStateFactory.create(product=product)
    path = tmp_path / "fitment.csv"
    _write_csv(path, [p.sku for p in products[:-1]], products[-1].sku)
    ctx = AuditContext(actor_label=member.user.email, source="vendor", actor_id=member.user.pk)

    staging = _Meter()
    staged = staging.run(
        lambda: csv_import.stage_csv(vendor, path.read_bytes(), "replace", ctx=ctx, dry_run=False)
    )

    assert (staged.ready, len(staged.unmatched), staged.errors) == (ROWS - UNKNOWN - 1, 51, [])
    assert isinstance(staged.batch, uuid.UUID)
    assert not ProductFitment.objects.filter(source=ProductFitment.Source.CSV).exists()
    batch = str(staged.batch)
    del staged

    applying = _Meter()
    with caplog.at_level(logging.INFO, logger=tasks.logger.name):
        applying.run(
            lambda: tasks.apply_csv_batch(
                vendor_public_id=str(vendor.public_id),
                batch=batch,
                actor_id=member.user.pk,
                actor_label=ctx.actor_label,
            )
        )
    print(  # the timings, shown with -s
        f"stage: {staging.seconds:.1f} s, {staging.queries} queries, {staging.peak >> 20} MiB; "
        f"apply: {applying.seconds:.1f} s, {applying.queries} queries, {applying.peak >> 20} MiB"
    )

    # The report: the job's log line, the staged rows and the audit trail.
    assert f"applied {PRODUCTS} product(s), skipped 1" in caplog.text
    summary = csv_import.batch_summary(vendor, uuid.UUID(batch))
    assert summary[StagedFitment.Status.APPLIED] == PRODUCTS * MODELS
    assert summary[StagedFitment.Status.REFUSED] == MODELS - 1
    assert summary[StagedFitment.Status.UNMATCHED] == UNKNOWN + 1
    assert sum(summary.values()) == ROWS
    assert AuditLog.objects.filter(action=services.PRODUCT_FITMENT_SET).count() == PRODUCTS
    assert AuditLog.objects.filter(action=csv_import.CSV_APPLIED).count() == 1

    # The database: created and updated rows; the blocked product has none.
    assert ProductFitment.objects.count() == PRODUCTS * MODELS
    assert not ProductFitment.objects.exclude(source=ProductFitment.Source.CSV).exists()
    updated = ProductFitment.objects.filter(pk__in=[row.pk for row in by_hand]).count()
    assert updated == MANUAL  # changed in place; the other PRODUCTS * MODELS - MANUAL are new
    assert not ProductFitment.objects.filter(product=products[-1]).exists()

    assert staging.queries <= MAX_STAGE_QUERIES
    assert applying.queries <= QUERIES_PER_PRODUCT * PRODUCTS + MANUAL
    assert staging.peak < MAX_STAGE_BYTES
    assert applying.peak < MAX_APPLY_BYTES
