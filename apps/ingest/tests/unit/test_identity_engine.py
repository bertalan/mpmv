"""ING.17: identity heuristics that open an `identity_change` review item."""

from apps.ingest import identity_engine as ide
from apps.ingest.engine import is_blocking

LINES = ("classic", "sport", "touring")


def test_line_words_are_found_whole_word_and_case_insensitive() -> None:
    assert ide.line_words("Rider Jacket SPORT, black", LINES) == frozenset({"sport"})
    assert ide.line_words("Sportsman jacket", LINES) == frozenset()
    assert ide.line_words("", LINES) == frozenset()


def test_product_line_word_change_is_flagged() -> None:
    finding = ide.product_line_change(7, "Rider Jacket Classic", "Rider Jacket Sport", LINES)
    assert finding is not None
    assert finding.reason == "product_line"
    assert finding.kind == "identity_change"
    assert finding.ref == 7
    assert finding.payload["old_lines"] == ["classic"]
    assert finding.payload["new_lines"] == ["sport"]


def test_line_word_added_or_dropped_is_flagged() -> None:
    assert ide.product_line_change(1, "Rider Jacket", "Rider Jacket Touring", LINES) is not None
    assert ide.product_line_change(1, "Rider Jacket Touring", "Rider Jacket", LINES) is not None


def test_same_line_or_no_line_is_not_flagged() -> None:
    assert ide.product_line_change(1, "Rider Jacket Sport", "Jacket Rider sport", LINES) is None
    assert ide.product_line_change(1, "Rider Jacket", "Rider Jacket Pro", LINES) is None
    assert ide.product_line_change(1, "", "Rider Jacket Sport", LINES) is None


def test_shared_supplier_page_is_flagged_for_every_product() -> None:
    pages = [
        ide.PageRef(ref=1, product_id=10, url="https://v.example/p/a/"),
        ide.PageRef(ref=2, product_id=11, url="https://v.example/p/a"),
        ide.PageRef(ref=3, product_id=12, url="https://v.example/p/b/"),
    ]
    findings = ide.shared_pages(pages)
    assert [f.ref for f in findings] == [1, 2]
    assert all(f.reason == "shared_page" and f.kind == "identity_change" for f in findings)
    assert findings[0].payload["product_ids"] == [10, 11]


def test_same_product_twice_or_unlinked_items_are_not_a_shared_page() -> None:
    pages = [
        ide.PageRef(ref=1, product_id=10, url="https://v.example/p/a/"),
        ide.PageRef(ref=2, product_id=10, url="https://v.example/p/a/"),
        ide.PageRef(ref=3, product_id=None, url="https://v.example/p/c/"),
        ide.PageRef(ref=4, product_id=None, url="https://v.example/p/c/"),
    ]
    assert ide.shared_pages(pages) == []


def test_query_fragment_and_host_case_do_not_hide_a_shared_page() -> None:
    pages = [
        ide.PageRef(ref=1, product_id=10, url="https://V.example/p/a/?x=1"),
        ide.PageRef(ref=2, product_id=11, url="https://v.example/p/a/#top"),
    ]
    assert len(ide.shared_pages(pages)) == 2


def test_identity_findings_block_the_run() -> None:
    assert is_blocking(ide.KIND)
