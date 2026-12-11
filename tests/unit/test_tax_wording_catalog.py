"""I18N.5 slice 3: the tax wording a customer or vendor reads is a catalog key in every language.

Covers the price notes (TAX.12) and the field help of the tax records (vendor VAT regime,
exemption reasons, regime notes). No tax logic is touched: the test only reads the catalogs.
"""

import ast
from pathlib import Path

import polib
import pytest

from tests.unit.test_language_catalogs import INFORMAL, ROOT, catalog

TAX_APP = ROOT / "apps" / "tax"
# The wording a customer sees under every consumer price (owner wording 2026-11-16).
CUSTOMER_KEYS = ("Indicative price. Final amount at checkout.", "excl. VAT")
# Field help of the records the vendor and staff edit; formal register (Sie/vous/usted/Lei).
VENDOR_KEYS = (
    "The vendor this VAT regime belongs to.",
    "The VAT regime this note belongs to.",
    "The legal note printed on order documents for this regime, in this language. "
    "Ask your accountant for the exact wording.",
)


def _po(lang: str) -> dict[tuple[str, str | None], polib.POEntry]:
    path = ROOT / "locale" / lang / "LC_MESSAGES" / "django.po"
    return {(e.msgid, e.msgctxt): e for e in polib.pofile(str(path))}


def _tax_keys() -> dict[tuple[str, str | None], list[str]]:
    return {
        key: places
        for key, (_plural, places) in catalog.collect().items()
        if any(p.startswith("apps/tax/") for p in places)
    }


def _calls_gettext(path: Path) -> bool:
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom) and node.module == "django.utils.translation":
            return True
    return False


def test_every_tax_module_with_gettext_is_in_the_catalog_scope() -> None:
    scanned = {p.split(":")[0] for places in _tax_keys().values() for p in places}
    for path in sorted(TAX_APP.glob("*.py")):
        rel = str(path.relative_to(ROOT))
        if _calls_gettext(path) and rel not in {"apps/tax/engine.py"}:
            assert rel in scanned, f"{rel} has gettext calls but no key in the catalog"


def test_the_tax_wording_keys_are_extracted() -> None:
    keys = _tax_keys()
    for msgid in (*CUSTOMER_KEYS, *VENDOR_KEYS):
        assert (msgid, None) in keys, msgid
    assert len(keys) >= 20


@pytest.mark.parametrize("lang", catalog.LANGUAGES)
def test_every_tax_wording_key_has_a_translation(lang: str) -> None:
    po = _po(lang)
    for key in _tax_keys():
        entry = po[key]
        assert entry.msgstr.strip() or all(entry.msgstr_plural.values()), key[0]


@pytest.mark.parametrize("lang", catalog.LANGUAGES)
def test_the_price_notes_are_translated_not_copied(lang: str) -> None:
    po = _po(lang)
    for msgid in CUSTOMER_KEYS:
        assert po[(msgid, None)].msgstr != msgid, msgid


@pytest.mark.parametrize("lang", catalog.LANGUAGES)
def test_the_vendor_tax_help_is_translated_not_copied(lang: str) -> None:
    po = _po(lang)
    for msgid in VENDOR_KEYS:
        assert po[(msgid, None)].msgstr != msgid, msgid


@pytest.mark.parametrize("lang", catalog.LANGUAGES)
def test_the_tax_help_vendors_and_staff_read_is_formal(lang: str) -> None:
    po = _po(lang)
    for key, places in _tax_keys().items():
        if all(p.startswith("apps/tax/models.py") for p in places):
            assert not INFORMAL[lang].search(po[key].msgstr), key[0]
