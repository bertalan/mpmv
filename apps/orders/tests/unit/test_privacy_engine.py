"""ORD.14 slice 1: the pure masking rules for the personal fields of an order (D-29, D-30).

Table-driven: each masker maps a raw value to a fixed masked form, and no masked form ever holds
the raw value.
"""

from dataclasses import replace

import pytest

from apps.orders import privacy_engine as pe

# --- which privacy states mask ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "masked"),
    [
        ("active", False),
        ("restricted_tax_only", True),
        ("anonymized", False),  # already fixed placeholders, nothing personal left to mask
        ("", True),  # unknown or empty: fail closed
        ("something_new", True),
    ],
)
def test_which_states_mask(status: str, masked: bool) -> None:
    assert pe.masks(status) is masked


# --- one field at a time ----------------------------------------------------------------------

NAMES = [
    ("Mario Rossi", "M*** R***"),
    ("  Jane   Example  ", "J*** E***"),
    ("ACME Widgets S.p.A.", "A*** W*** S***"),
    ("Élodie Exemple", "É*** E***"),
    ("Li Wu", "*** ***"),  # a word of one or two letters would show whole
    ("", ""),
    ("   ", ""),
]

EMAILS = [
    ("jane.doe@example.com", "j***@example.com"),
    ("Jane.Doe@Example.COM", "J***@example.com"),
    ("jo@example.com", "***@example.com"),
    ("first+tag@sub.example.org", "f***@sub.example.org"),
    ("not-an-email", "***"),
    ("@example.com", "***"),
    ("jane@", "***"),
    ("", ""),
]

PHONES = [
    ("+39 333 1234567", "***67"),
    ("(555) 010-9999", "***99"),
    ("12345", "***"),  # too short to show any digit
    ("no digits", "***"),
    ("", ""),
]

VAT_NUMBERS = [
    ("IT12345678901", "IT***01"),
    ("it 1234 5678 901", "IT***01"),
    ("DE-123.456.789", "DE***89"),
    ("12345678901", "***01"),
    ("IT1234", "***"),  # too short to show anything
    ("", ""),
]

TAX_IDS = [
    ("RSSMRA80A01H501U", "***1U"),
    ("abc 123 456 7", "***67"),
    ("1234567", "***"),
    ("", ""),
]

TEXTS = [
    ("1 Test Street", "1***"),
    ("Example City", "E***"),
    ("00100", "0***"),
    ("RM", "***"),
    ("", ""),
]


@pytest.mark.parametrize(("raw", "masked"), NAMES)
def test_mask_name(raw: str, masked: str) -> None:
    assert pe.mask_name(raw) == masked


@pytest.mark.parametrize(("raw", "masked"), EMAILS)
def test_mask_email(raw: str, masked: str) -> None:
    assert pe.mask_email(raw) == masked


@pytest.mark.parametrize(("raw", "masked"), PHONES)
def test_mask_phone(raw: str, masked: str) -> None:
    assert pe.mask_phone(raw) == masked


@pytest.mark.parametrize(("raw", "masked"), VAT_NUMBERS)
def test_mask_vat_number(raw: str, masked: str) -> None:
    assert pe.mask_vat_number(raw) == masked


@pytest.mark.parametrize(("raw", "masked"), TAX_IDS)
def test_mask_tax_id(raw: str, masked: str) -> None:
    assert pe.mask_tax_id(raw) == masked


@pytest.mark.parametrize(("raw", "masked"), TEXTS)
def test_mask_text(raw: str, masked: str) -> None:
    assert pe.mask_text(raw) == masked


@pytest.mark.parametrize(
    ("masker", "raw"),
    [(pe.mask_name, raw) for raw, _ in NAMES]
    + [(pe.mask_email, raw) for raw, _ in EMAILS]
    + [(pe.mask_phone, raw) for raw, _ in PHONES]
    + [(pe.mask_vat_number, raw) for raw, _ in VAT_NUMBERS]
    + [(pe.mask_tax_id, raw) for raw, _ in TAX_IDS]
    + [(pe.mask_text, raw) for raw, _ in TEXTS],
)
def test_no_masked_form_holds_the_raw_value(masker: object, raw: str) -> None:
    assert callable(masker)
    out = masker(raw)
    if raw.strip():
        assert raw.strip() not in out
        assert raw.strip().lower() not in out.lower()


# --- addresses --------------------------------------------------------------------------------


def test_mask_address_masks_each_field_by_its_kind_and_keeps_the_country() -> None:
    address = {
        "name": "Jane Example",
        "line1": "1 Test Street",
        "line2": "",
        "postcode": "00100",
        "city": "Example City",
        "country": "IT",
        "phone": "+39 333 1234567",
        "email": "jane@example.com",
    }
    assert pe.mask_address(address) == {
        "name": "J*** E***",
        "line1": "1***",
        "postcode": "0***",
        "city": "E***",
        "country": "IT",  # countries stay, even on anonymisation (D-30)
        "phone": "***67",
        "email": "j***@example.com",
    }


@pytest.mark.parametrize(
    "address",
    [{}, {"anonymised": True}, {"line1": 12, "city": None}, "not a mapping", None],
)
def test_mask_address_drops_what_is_not_text(address: object) -> None:
    assert pe.mask_address(address) == {}


# --- the customer block -----------------------------------------------------------------------

FIELDS = pe.CustomerFields(
    name="Jane Example",
    email="jane.doe@example.com",
    vat_number="IT12345678901",
    tax_id="EXMJNE80A01Z000X",
    billing_address={"line1": "1 Test Street", "city": "Example City", "country": "IT"},
    shipping_address={"line1": "2 Sample Road", "city": "Example Town", "phone": "+39 333 7654321"},
)


def test_mask_customer_masks_every_field() -> None:
    masked = pe.mask_customer(FIELDS)
    assert masked == pe.CustomerFields(
        name="J*** E***",
        email="j***@example.com",
        vat_number="IT***01",
        tax_id="***0X",
        billing_address={"line1": "1***", "city": "E***", "country": "IT"},
        shipping_address={"line1": "2***", "city": "E***", "phone": "***21"},
    )


def test_customer_view_masks_a_restricted_or_unknown_state() -> None:
    assert pe.customer_view(FIELDS, "active") == FIELDS
    assert pe.customer_view(FIELDS, "anonymized") == FIELDS  # placeholders only by then
    assert pe.customer_view(FIELDS, "restricted_tax_only") == pe.mask_customer(FIELDS)
    assert pe.customer_view(FIELDS, "") == pe.mask_customer(FIELDS)


def test_customer_fields_read_from_any_order_like_object() -> None:
    class OrderLike:
        customer_name = "Jane Example"
        email = "jane.doe@example.com"
        customer_vat_number = "IT12345678901"
        customer_tax_id = "EXMJNE80A01Z000X"
        billing_address = {"line1": "1 Test Street", "city": "Example City", "country": "IT"}
        shipping_address = {
            "line1": "2 Sample Road",
            "city": "Example Town",
            "phone": "+39 333 7654321",
        }

    assert pe.CustomerFields.of(OrderLike()) == FIELDS


def test_the_masked_repr_holds_no_raw_value() -> None:
    text = repr(pe.mask_customer(replace(FIELDS)))
    for raw in ("Jane Example", "jane.doe", "12345678901", "EXMJNE80A01Z000X", "Test Street"):
        assert raw not in text
