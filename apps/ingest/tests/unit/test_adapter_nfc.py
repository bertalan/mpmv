"""I18N.10: every file adapter stores supplier text in NFC (one boundary, `base.build_row`)."""

import json
import unicodedata

from apps.ingest.adapters import base
from apps.ingest.adapters.csv_generic import CsvAdapter
from apps.ingest.adapters.publisher_feed import FeedAdapter
from apps.ingest.adapters.yaml_light import YamlAdapter
from apps.ingest.engine import MappingEntry

DECOMPOSED = "Caffé è Amélie"  # e + combining acute: not NFC
COMPOSED = unicodedata.normalize("NFC", DECOMPOSED)

COLUMNS = [
    MappingEntry(1, "other", "code", (), "", None, "sku"),
    MappingEntry(1, "other", "name", (), "", None, "title"),
    MappingEntry(1, "other", "text", (), "", None, "description"),
]


def _check(res: base.AdapterResult) -> None:
    assert not res.errors
    product = res.rows[0].product
    assert DECOMPOSED != COMPOSED
    assert product.title == COMPOSED
    assert product.description == COMPOSED
    assert res.rows[0].observation.payload["title"] == COMPOSED


def test_build_row_stores_nfc() -> None:
    row = base.build_row(1, {"sku": "A-1", "title": DECOMPOSED, "description": DECOMPOSED})
    assert isinstance(row, base.ParsedRow)
    assert row.product.title == COMPOSED
    assert row.observation.payload["description"] == COMPOSED


def test_csv_adapter_stores_nfc() -> None:
    data = f"code,name,text\nA-1,{DECOMPOSED},{DECOMPOSED}\n".encode()
    _check(CsvAdapter(COLUMNS, vendor_id=1).parse(data))


def test_feed_adapter_stores_nfc() -> None:
    feed = {"items": [{"code": "A-1", "name": DECOMPOSED, "text": DECOMPOSED}]}
    data = json.dumps(feed, ensure_ascii=False).encode()
    _check(FeedAdapter(COLUMNS, vendor_id=1).parse(data))


def test_yaml_adapter_stores_nfc() -> None:
    data = f"code: A-1\nname: {DECOMPOSED}\ntext: {DECOMPOSED}\n".encode()
    _check(YamlAdapter(COLUMNS, vendor_id=1).parse(data))
