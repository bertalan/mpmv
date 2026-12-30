"""Fitment CSV import: stage, then apply (FIT.4, spec 17 §17.3.3).

`stage_csv` reads a file with `csv_engine`, matches each SKU to one of the vendor's products and
each row's names to nodes, and writes `StagedFitment` rows. Nothing else is written. A SKU or a
name that matches nothing stays staged as `unmatched` with its reason. `apply_staged` writes a
batch through `services.set_product_fitment` with source `csv`, so rows entered by hand are
replaced only by a `replace` load and a feed refresh never touches a `csv` row. A SKU with an
unmatched row is skipped as a whole: a `replace` of a partial list would drop what the file meant.
"""

import uuid
from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext as _

from apps.catalog.engine import sku_match_key
from apps.catalog.models import Product
from apps.core.audit import AuditContext, record
from apps.core.changeset import ChangeSet
from apps.fitment import csv_engine, engine, services
from apps.fitment.csv_export import level_codes
from apps.fitment.models import (
    FitmentNode,
    FitmentNodeAlias,
    NodeStatus,
    ProductFitment,
    StagedFitment,
)
from apps.fitment.services import FitmentError, RowInput, current_scheme, set_product_fitment
from apps.vendors.models import Vendor

CSV_APPLIED = "fitment.csv.applied"
_MODEL = "fitment.stagedfitment"


@dataclass
class StageReport:
    """What a staging run found. `batch` is None when nothing was staged (dry run, bad file)."""

    changes: ChangeSet = field(default_factory=ChangeSet)
    batch: uuid.UUID | None = None
    errors: list[str] = field(default_factory=list)  # rows the file itself refused
    unmatched: list[str] = field(default_factory=list)  # "Line n: reason"
    ready: int = 0


@dataclass
class ApplyReport:
    changes: ChangeSet = field(default_factory=ChangeSet)
    applied: int = 0  # products written
    skipped: list[str] = field(default_factory=list)  # "sku: reason"


def _node_index() -> dict[tuple[str, str], FitmentNode]:
    """Active nodes by (parent path, comparison name); an alias finds its node too."""
    step = FitmentNode.steplen
    index: dict[tuple[str, str], FitmentNode] = {}
    nodes = {n.pk: n for n in FitmentNode.objects.filter(status=NodeStatus.ACTIVE)}
    for node in nodes.values():
        index[(node.path[:-step], node.normalized_name)] = node
    for alias in FitmentNodeAlias.objects.filter(node_id__in=nodes):
        node = nodes[alias.node_id]
        index.setdefault((node.path[:-step], alias.normalized), node)
    return index


def _resolve(
    names: tuple[str, ...], index: dict[tuple[str, str], FitmentNode], codes: list[str]
) -> tuple[FitmentNode | None, str]:
    path = ""
    node: FitmentNode | None = None
    for depth, name in enumerate(names):
        node = index.get((path, engine.normalize_name(name)))
        if node is None:
            return None, _("no active %(level)s named %(name)s here.") % {
                "level": codes[depth],
                "name": repr(name),
            }
        path = node.path
    return node, ""


def stage_csv(
    vendor: Vendor,
    file: str | bytes,
    load_mode: str,
    *,
    ctx: AuditContext,
    dry_run: bool = True,
) -> StageReport:
    """Stage a file for `vendor`; with `dry_run` the report lists what would be staged.

    The actor is checked first, so a stranger cannot even probe which SKUs a shop has.
    """
    services.check_vendor_actor(vendor, ctx)
    if error := csv_engine.load_mode_error(load_mode):
        raise FitmentError(error)
    report = StageReport()
    size = len(file.encode() if isinstance(file, str) else file)
    if error := csv_engine.file_size_error(size):
        report.errors.append(error)
        return report
    text = file if isinstance(file, str) else file.decode("utf-8-sig", errors="replace")
    codes = level_codes()
    parsed = csv_engine.parse_csv(text, codes, years_enabled=current_scheme().year_enabled)
    report.errors = parsed.errors
    products = {
        key: pk
        for key, pk in Product.objects.filter(vendor=vendor)
        .filter(sku_key__in={sku_match_key(r.sku) for r in parsed.rows})
        .values_list("sku_key", "pk")
    }
    index = _node_index()
    batch = uuid.uuid4()
    rows: list[StagedFitment] = []
    for row in parsed.rows:
        product_id = products.get(sku_match_key(row.sku))
        node, reason = (None, "")
        if product_id is None:
            reason = _("the SKU matches no product of this shop.")
        elif row.mode == engine.SPECIFIC:
            node, reason = _resolve(row.names, index, codes)
        if reason:
            report.unmatched.append(
                _("Line %(line)s: %(reason)s") % {"line": row.line, "reason": reason}
            )
        else:
            report.ready += 1
        rows.append(
            StagedFitment(
                vendor=vendor,
                batch=batch,
                line=row.line,
                sku=row.sku,
                product_id=product_id,
                load_mode=load_mode,
                declared_mode=row.mode,
                names=list(row.names),
                node=node,
                year_from=row.year_from,
                year_to=row.year_to,
                is_exclusion=row.is_exclusion,
                status=StagedFitment.Status.UNMATCHED if reason else StagedFitment.Status.READY,
                reason=reason[:255],
            )
        )
    for staged in rows:
        report.changes.create(
            _MODEL,
            f"{batch}:{staged.line}",
            {"sku": staged.sku, "status": staged.status, "names": staged.names},
        )
    if dry_run or not rows:
        return report
    StagedFitment.objects.bulk_create(rows, batch_size=2000)
    report.batch = batch
    return report


def batch_summary(vendor: Vendor, batch: uuid.UUID) -> dict[str, int]:
    """How many rows of the batch are in each status (read only)."""
    counts = dict.fromkeys(StagedFitment.Status.values, 0)
    for row in StagedFitment.objects.filter(vendor=vendor, batch=batch).values_list(
        "status", flat=True
    ):
        counts[row] += 1
    return counts


def batch_problems(vendor: Vendor, batch: uuid.UUID, *, limit: int) -> list[str]:
    """The first `limit` rows of the batch that were not applied, with their reason (read only)."""
    rows = (
        StagedFitment.objects.filter(vendor=vendor, batch=batch)
        .filter(status__in=[StagedFitment.Status.REFUSED, StagedFitment.Status.UNMATCHED])
        .order_by("line")
        .values_list("line", "sku", "reason")[:limit]
    )
    return [
        _("Line %(line)s (%(sku)s): %(reason)s") % {"line": line, "sku": sku, "reason": reason}
        for line, sku, reason in rows
    ]


def _inputs(rows: list[StagedFitment]) -> list[RowInput]:
    seen: dict[tuple[int, int | None, int | None, bool], RowInput] = {}
    for staged in rows:
        if staged.node is not None:
            key = (staged.node.pk, staged.year_from, staged.year_to, staged.is_exclusion)
            seen.setdefault(key, RowInput(staged.node, *key[1:]))
    return list(seen.values())


def _plan(product: Product, rows: list[StagedFitment]) -> tuple[str, list[RowInput]] | str:
    """The declaration to write for one product, or the reason it is skipped."""
    declared = {r.declared_mode for r in rows}
    if len(declared) > 1:
        return _("the file mixes universal and specific rows for it.")
    is_replace = rows[0].load_mode == csv_engine.REPLACE
    if declared == {engine.UNIVERSAL}:
        if is_replace:
            return engine.UNIVERSAL, []
        mode, current = services.existing_inputs(product)
        if mode == engine.UNIVERSAL:
            return _("it already fits everything.")
        if current:
            return _("it already lists models: use replace.")
        return engine.UNIVERSAL, []
    if any(r.node is None for r in rows):
        return _("a node of the file no longer exists.")
    wanted = _inputs(rows)
    if is_replace:
        return engine.SPECIFIC, wanted
    mode, current = services.existing_inputs(product, keep_source=True)
    if mode == engine.UNIVERSAL:
        return _("it fits everything: it takes no extra rows.")
    have = {services.row_key(r) for r in current}
    return engine.SPECIFIC, current + [r for r in wanted if services.row_key(r) not in have]


def apply_staged(
    vendor: Vendor,
    batch: uuid.UUID,
    *,
    ctx: AuditContext,
    dry_run: bool = True,
) -> ApplyReport:
    """Write the ready rows of `batch`, one product at a time, source `csv`.

    A real apply first claims the ready rows in a short transaction (status `applying`), so a
    second apply of the batch, at the same time or later, finds nothing to claim and returns an
    empty report without writing anything (no fitment, no audit entry). Then each product is
    written and committed on its own:
    `set_product_fitment` holds its node and product locks for one product, never for the batch,
    so two shops' batches over the same nodes cannot deadlock. A product the actor may not
    change, or whose declaration breaks a rule, is skipped: its rows end `refused` with the
    reason and the rest go on. One `AuditLog` entry records the batch; each product also has the
    entry `set_product_fitment` writes.

    If anything raises partway (a permission error, a deadlock abort, any other exception), the
    claimed rows not yet applied or refused go back to `ready` in a short transaction and the
    exception is re-raised; the products already written stay `applied`. A crash of the whole
    process cannot run that release and leaves the rows in `applying`: reclaiming such stale
    rows is a documented follow-up.
    """
    services.check_vendor_actor(vendor, ctx)  # before any write: no partial apply
    rows = StagedFitment.objects.filter(vendor=vendor, batch=batch)
    if dry_run:
        staged = list(
            rows.filter(status__in=[StagedFitment.Status.READY, StagedFitment.Status.UNMATCHED])
            .select_related("product", "node")
            .order_by("line")
        )
        return _apply_rows(vendor, staged, ctx=ctx, dry_run=True)
    with transaction.atomic():
        claimed = list(
            rows.select_for_update(of=("self",))
            .filter(status=StagedFitment.Status.READY)
            .order_by("line")
            .values_list("pk", flat=True)
        )
        if not claimed and rows.exclude(status=StagedFitment.Status.UNMATCHED).exists():
            return ApplyReport()  # applied, or claimed by another apply: nothing to write
        rows.filter(pk__in=claimed).update(status=StagedFitment.Status.APPLYING)
    staged = list(
        rows.filter(
            Q(pk__in=claimed) | Q(status=StagedFitment.Status.UNMATCHED),
        )
        .select_related("product", "node")
        .order_by("line")
    )
    done = False
    try:
        report = _apply_rows(vendor, staged, ctx=ctx, dry_run=False)
        done = True
    finally:
        if not done:  # any exception: give the unapplied claimed rows back so a retry can run
            with transaction.atomic():
                rows.filter(pk__in=claimed, status=StagedFitment.Status.APPLYING).update(
                    status=StagedFitment.Status.READY
                )
    after = {
        "vendor": str(vendor.public_id),
        "products": report.applied,
        "skipped": len(report.skipped),
    }
    record(ctx, CSV_APPLIED, _MODEL, str(batch), None, after)
    return report


def _apply_rows(
    vendor: Vendor, staged: list[StagedFitment], *, ctx: AuditContext, dry_run: bool
) -> ApplyReport:
    """Apply the rows product by product; with `dry_run` nothing is written."""
    report = ApplyReport()
    by_product: dict[int, list[StagedFitment]] = {}
    blocked: set[int] = set()
    for row in staged:
        if row.product_id is None:
            continue
        by_product.setdefault(row.product_id, []).append(row)
        if row.status == StagedFitment.Status.UNMATCHED:
            blocked.add(row.product_id)

    def refuse(rows: list[StagedFitment], reason: str) -> None:
        product = rows[0].product
        report.skipped.append(
            _("%(sku)s: %(reason)s")
            % {"sku": product.sku if product else rows[0].sku, "reason": reason}
        )
        if not dry_run:
            StagedFitment.objects.filter(
                pk__in=[r.pk for r in rows if r.status != StagedFitment.Status.UNMATCHED]
            ).update(status=StagedFitment.Status.REFUSED, reason=reason[:255])

    for product_id, rows in by_product.items():
        product = rows[0].product
        if product is None:
            continue
        if product_id in blocked:
            refuse(rows, _("a row of the file needs review."))
            continue
        plan = _plan(product, rows)
        if isinstance(plan, str):
            refuse(rows, plan)
            continue
        try:
            with transaction.atomic():  # one product per transaction: its locks end here
                changes = set_product_fitment(
                    product, plan[0], plan[1], ProductFitment.Source.CSV, ctx=ctx, dry_run=dry_run
                )
                if not dry_run:
                    StagedFitment.objects.filter(pk__in=[r.pk for r in rows]).update(
                        status=StagedFitment.Status.APPLIED
                    )
        except FitmentError as exc:
            refuse(rows, str(exc))
            continue
        report.changes.changes.extend(changes.changes)
        report.applied += 1
    return report
