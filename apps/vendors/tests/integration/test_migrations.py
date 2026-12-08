"""I18N.2: moving VendorTranslation onto TranslationModel keeps every existing row and text.

Rows written before the translation workflow existed were live, so they become `published`;
their `source_hash` is filled so that none of them starts out stale.
"""

from typing import Any

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.core.translations import PUBLISHED, source_hash
from apps.vendors.models import Vendor, VendorTranslation

# The migration treats `en` as the source language, whatever languages are configured now.
SOURCE = "en"
SECOND = "it"

BEFORE = [("vendors", "0002_vendormember")]

TEXTS = ("tagline", "description", "shipping_policy", "refund_policy", "cancellation_policy")


@pytest.mark.django_db(transaction=True)
def test_existing_translations_are_kept_published_and_not_stale(settings: Any) -> None:
    # 0003 treats `en` as the source and 0026 reads the configured source language: pin both.
    settings.LANGUAGE_CODE = SOURCE
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE)
    old_apps = executor.loader.project_state(BEFORE).apps
    OldVendor = old_apps.get_model("vendors", "Vendor")
    OldTranslation = old_apps.get_model("vendors", "VendorTranslation")

    vendor_a = OldVendor.objects.create(
        legal_name="Vendor A S.r.l.",
        display_name="Vendor A",
        slug="vendor-a",
        country="IT",
        contact_email="vendor-a@example.com",
    )
    vendor_b = OldVendor.objects.create(
        legal_name="Vendor B S.r.l.",
        display_name="Vendor B",
        slug="vendor-b",
        country="IT",
        contact_email="vendor-b@example.com",
    )
    en_texts = {
        "tagline": "Outdoor gear",
        "description": "Family business.",
        "shipping_policy": "Ships in 2 days.",
        "refund_policy": "Refunds within 14 days.",
        "cancellation_policy": "Cancel before shipping.",
    }
    OldTranslation.objects.create(vendor=vendor_a, language=SOURCE, **en_texts)
    OldTranslation.objects.create(vendor=vendor_a, language=SECOND, tagline="Attrezzatura")
    OldTranslation.objects.create(vendor=vendor_b, language="de", tagline="Ausrüstung")

    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())

    rows = {
        (row.vendor.slug, row.language): row
        for row in VendorTranslation.objects.select_related("vendor")
    }
    assert set(rows) == {
        ("vendor-a", SOURCE),
        ("vendor-a", SECOND),
        ("vendor-b", "de"),
    }
    en = rows["vendor-a", SOURCE]
    # The storefront texts became rich text later (0025): plain text is now paragraphs.
    expected = {
        name: value if name == "tagline" else f"<p>{value}</p>" for name, value in en_texts.items()
    }
    assert {name: getattr(en, name) for name in TEXTS} == expected
    assert rows["vendor-a", SECOND].tagline == "Attrezzatura"
    assert rows["vendor-b", "de"].tagline == "Ausrüstung"

    assert {row.status for row in rows.values()} == {PUBLISHED}
    assert en.source_hash == source_hash(expected)
    assert rows["vendor-a", SECOND].source_hash == en.source_hash
    assert rows["vendor-b", "de"].source_hash == ""  # no EN source to compare with
    assert not any(row.is_stale for row in rows.values())


# --- VEN.12: the JSON registered address becomes structured fields, keeping every value

BEFORE_LEGAL = [("vendors", "0003_translation_workflow")]
LEGAL = [("vendors", "0004_legal_identity")]


@pytest.mark.django_db(transaction=True)
def test_json_addresses_move_to_structured_fields_and_back() -> None:
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE_LEGAL)
    old_apps = executor.loader.project_state(BEFORE_LEGAL).apps
    OldVendor = old_apps.get_model("vendors", "Vendor")
    common = {"country": "IT", "legal_name": "Vendor S.r.l."}
    OldVendor.objects.create(
        display_name="Vendor A",
        slug="vendor-a",
        contact_email="vendor-a@example.com",
        registered_address={
            "line1": "Via Example 1",
            "line2": "Building B",
            "postal_code": "00100",
            "city": "Rome",
            "region": "RM",
            "country": "IT",  # an address country, never a language code
        },
        **common,
    )
    OldVendor.objects.create(
        display_name="Vendor B",
        slug="vendor-b",
        contact_email="vendor-b@example.com",
        registered_address={"city": "Athens", "country": "EL", "region": "Attica"},
        **common,
    )
    OldVendor.objects.create(
        display_name="Vendor C",
        slug="vendor-c",
        contact_email="vendor-c@example.com",
        registered_address={},
        **common,
    )

    executor.loader.build_graph()
    executor.migrate(LEGAL)
    new_apps = executor.loader.project_state(LEGAL).apps
    rows = {v.slug: v for v in new_apps.get_model("vendors", "Vendor").objects.all()}
    a = rows["vendor-a"]
    assert (a.registered_street, a.registered_postal_code, a.registered_city) == (
        "Via Example 1, Building B",
        "00100",
        "Rome",
    )
    assert (a.registered_province, a.registered_country) == ("RM", "IT")
    b = rows["vendor-b"]
    assert (b.registered_city, b.registered_province, b.registered_country) == (
        "Athens",
        "Attica",
        "GR",
    )
    assert rows["vendor-c"].registered_street == ""

    executor.loader.build_graph()
    executor.migrate(BEFORE_LEGAL)  # reversible
    reverted = {
        v.slug: v.registered_address
        for v in executor.loader.project_state(BEFORE_LEGAL)
        .apps.get_model("vendors", "Vendor")
        .objects.all()
    }
    assert reverted["vendor-a"] == {
        "line1": "Via Example 1, Building B",
        "postal_code": "00100",
        "city": "Rome",
        "region": "RM",
        "country": "IT",
    }
    assert reverted["vendor-c"] == {}

    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())


# --- SEC.3: existing IBANs and tax codes are encrypted in place, and decrypted on the way back

BEFORE_ENCRYPTION = [("vendors", "0007_seed_dac7_requirements")]
ENCRYPTED = [("vendors", "0008_encrypt_iban_and_tax_code")]
CLEAR_IBAN = "IT60X0542811101000000123456"
CLEAR_TAX_CODE = "RSSMRA85T10A562S"


def raw_secrets() -> dict[str, tuple[str, str]]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT slug, iban, tax_code FROM vendors_vendor")
        return {slug: (iban, tax_code) for slug, iban, tax_code in cursor.fetchall()}


@pytest.mark.django_db(transaction=True)
def test_existing_ibans_and_tax_codes_are_encrypted_and_back() -> None:
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE_ENCRYPTION)
    old_apps = executor.loader.project_state(BEFORE_ENCRYPTION).apps
    OldVendor = old_apps.get_model("vendors", "Vendor")
    common = {"country": "IT", "legal_name": "Vendor S.r.l."}
    OldVendor.objects.create(
        display_name="Vendor A",
        slug="vendor-a",
        contact_email="vendor-a@example.com",
        iban=CLEAR_IBAN,
        tax_code=CLEAR_TAX_CODE,
        **common,
    )
    OldVendor.objects.create(
        display_name="Vendor B", slug="vendor-b", contact_email="vendor-b@example.com", **common
    )

    executor.loader.build_graph()
    executor.migrate(ENCRYPTED)
    encrypted = raw_secrets()
    assert all(value.startswith("enc1:test:") for value in encrypted["vendor-a"])
    assert encrypted["vendor-b"] == ("", "")
    # Only the columns of 0008: the current model has fields added by later migrations.
    vendor_a = Vendor.objects.only("iban", "tax_code").get(slug="vendor-a")
    assert (vendor_a.iban, vendor_a.tax_code) == (CLEAR_IBAN, CLEAR_TAX_CODE)

    executor.loader.build_graph()
    executor.migrate(BEFORE_ENCRYPTION)  # reversible
    assert raw_secrets() == {"vendor-a": (CLEAR_IBAN, CLEAR_TAX_CODE), "vendor-b": ("", "")}

    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())
