"""CSV export of a vendor's fitment (FIT.4, spec 17 §17.3.3). Read-only: it writes nothing.

The file is the one `csv_engine.parse_csv` reads, so an export loads back unchanged (the round
trip). An undeclared product has no row. A node's names come from its ancestors, so a row at a
model carries the make and the model.
"""

from collections.abc import Iterable

from apps.fitment import csv_engine
from apps.fitment.engine import SPECIFIC, UNIVERSAL
from apps.fitment.models import (
    FitmentLevel,
    FitmentNode,
    ProductFitment,
    ProductFitmentState,
)
from apps.vendors.models import Vendor


def level_codes() -> list[str]:
    """The scheme's level codes from the top level down: the node columns of the header."""
    return list(FitmentLevel.objects.order_by("position").values_list("code", flat=True))


def _names_by_path(rows: Iterable[ProductFitment]) -> dict[str, tuple[str, ...]]:
    paths = {row.node_path for row in rows}
    step = FitmentNode.steplen
    wanted = {path[:end] for path in paths for end in range(step, len(path) + 1, step)}
    names = dict(FitmentNode.objects.filter(path__in=wanted).values_list("path", "name"))
    return {
        path: tuple(names[path[:end]] for end in range(step, len(path) + 1, step)) for path in paths
    }


def export_rows(vendor: Vendor, skus: Iterable[str] | None = None) -> list[csv_engine.CsvRow]:
    """The file rows of the vendor's products, by SKU, then by node, then by id."""
    states = ProductFitmentState.objects.filter(
        product__vendor=vendor, mode__in=[SPECIFIC, UNIVERSAL]
    ).select_related("product")
    if skus is not None:
        states = states.filter(product__sku__in=list(skus))
    states = states.order_by("product__sku", "product_id")
    declared = list(states)
    fitments = list(
        ProductFitment.objects.filter(product__in=[state.product_id for state in declared])
        .order_by("node_path", "id")
        .select_related("product")
    )
    names = _names_by_path(fitments)
    by_product: dict[int, list[ProductFitment]] = {}
    for fitment in fitments:
        by_product.setdefault(fitment.product_id, []).append(fitment)
    out: list[csv_engine.CsvRow] = []
    for state in declared:
        sku = state.product.sku
        if state.mode == UNIVERSAL:
            out.append(csv_engine.CsvRow(0, sku, UNIVERSAL))
            continue
        out.extend(
            csv_engine.CsvRow(
                0,
                sku,
                SPECIFIC,
                names[fitment.node_path],
                fitment.year_from,
                fitment.year_to,
                fitment.is_exclusion,
            )
            for fitment in by_product.get(state.product_id, [])
        )
    return out


def export_csv(vendor: Vendor, skus: Iterable[str] | None = None) -> str:
    """The vendor's fitment as CSV text (all of it, or only the named SKUs)."""
    return csv_engine.render_csv(export_rows(vendor, skus), level_codes())
