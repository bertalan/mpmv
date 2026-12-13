"""FIT.4: the CSV export of a vendor's fitment reads back unchanged (round trip)."""

import pytest

from apps.catalog.tests.factories import ProductFactory
from apps.core.audit import AuditContext
from apps.fitment import csv_engine, csv_export, services
from apps.fitment.models import FitmentNode
from apps.fitment.services import RowInput
from apps.fitment.tests.factories import FitmentNodeFactory
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="system:test", source="system")


@pytest.fixture
def tree() -> dict[str, FitmentNode]:
    make = FitmentNodeFactory.create(name="Make One")
    model_a = FitmentNodeFactory.create(name="Model A", parent=make)
    variant_2 = FitmentNodeFactory.create(name="Variant 2", parent=model_a)
    return {"make": make, "a": model_a, "v2": variant_2}


def test_the_export_has_the_level_codes_and_reads_back_unchanged(
    tree: dict[str, FitmentNode],
) -> None:
    services.save_scheme({"year_enabled": True}, ctx=CTX)
    vendor = VendorFactory.create()
    specific = ProductFactory.create(vendor=vendor, sku="A-100")
    universal = ProductFactory.create(vendor=vendor, sku="A-200")
    ProductFactory.create(vendor=vendor, sku="A-300")  # undeclared: no row
    other = ProductFactory.create(sku="Z-1")  # another vendor's product
    rows = [
        RowInput(tree["a"], 2016, 2021),
        RowInput(tree["v2"], is_exclusion=True),
        RowInput(tree["make"], 2019, 2020),
    ]
    services.set_product_fitment(specific, "specific", rows, "manual", ctx=CTX)
    services.set_product_fitment(universal, "universal", [], "csv", ctx=CTX)
    services.set_product_fitment(other, "universal", [], "manual", ctx=CTX)

    codes = csv_export.level_codes()
    text = csv_export.export_csv(vendor)
    assert text.splitlines()[0] == ";".join(csv_engine.header_for(codes))
    parsed = csv_engine.parse_csv(text, codes)
    assert parsed.errors == []
    assert [row.content() for row in parsed.rows] == [
        ("A-100", "specific", ("Make One",), 2019, 2020, False),
        ("A-100", "specific", ("Make One", "Model A"), 2016, 2021, False),
        ("A-100", "specific", ("Make One", "Model A", "Variant 2"), None, None, True),
        ("A-200", "universal", (), None, None, False),
    ]
    assert csv_engine.render_csv(parsed.rows, codes) == text


def test_the_export_can_be_limited_to_some_skus(tree: dict[str, FitmentNode]) -> None:
    vendor = VendorFactory.create()
    for sku in ("A-1", "A-2"):
        product = ProductFactory.create(vendor=vendor, sku=sku)
        services.set_product_fitment(product, "universal", [], "manual", ctx=CTX)
    rows = csv_export.export_rows(vendor, ["A-2"])
    assert [row.sku for row in rows] == ["A-2"]
    assert csv_export.export_rows(VendorFactory.create()) == []
