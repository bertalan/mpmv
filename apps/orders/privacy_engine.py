"""Order privacy masking (ORD.14, owner decisions D-29 and D-30). Pure functions, no ORM.

In `restricted_tax_only` the personal fields of an order (name, addresses, e-mail, phone, VAT
number and tax id) are shown masked in every ordinary UI, in the API and in exports. The rules
keep just enough to tell two orders apart and never the whole value:

- a name keeps the first letter of each word of three letters or more (`M*** R***`);
- an e-mail keeps the first letter of the local part and the domain (`j***@example.com`, the
  example of spec 07);
- a phone keeps its last two digits when it has seven or more (`***67`);
- a VAT number keeps its two-letter country prefix and its last two characters when it has eight
  characters or more (`IT***01`); a tax id keeps only its last two (`***1U`);
- any other address field keeps its first character (`1***`), and the country stays in clear
  (countries are kept even on anonymisation, D-30).

Too short a value masks to `***` alone. Fail closed: a privacy state this module does not know
masks. `anonymized` orders already hold fixed placeholders, so there is nothing left to mask.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

MASK = "***"
ACTIVE = "active"
ANONYMIZED = "anonymized"

_MIN_TEXT = 3  # shorter words and values would show whole behind one letter
_MIN_PHONE_DIGITS = 7
_MIN_ID = 8
_SHOWN_TAIL = 2
_SEPARATORS = re.compile(r"[\s.\-/]")

# Address keys that hold a person or a contact rather than a place.
_NAME_KEYS = frozenset({"name", "company", "first_name", "last_name", "recipient"})
_EMAIL_KEYS = frozenset({"email"})
_PHONE_KEYS = frozenset({"phone", "mobile"})
_VAT_KEYS = frozenset({"vat_number"})
_TAX_ID_KEYS = frozenset({"tax_id", "fiscal_code"})
_CLEAR_KEYS = frozenset({"country"})


def masks(privacy_status: str) -> bool:
    """True when the personal fields of an order in this state are shown masked."""
    return privacy_status not in (ACTIVE, ANONYMIZED)


def mask_text(value: str) -> str:
    """`1 Test Street` -> `1***`: the first character, or `***` for a short value."""
    value = value.strip()
    if not value:
        return ""
    return value[0] + MASK if len(value) >= _MIN_TEXT else MASK


def mask_name(value: str) -> str:
    """`Mario Rossi` -> `M*** R***`: each word masked on its own."""
    return " ".join(mask_text(word) for word in value.split())


def mask_email(value: str) -> str:
    """`jane.doe@example.com` -> `j***@example.com`; anything not shaped like an e-mail -> `***`."""
    value = value.strip()
    if not value:
        return ""
    local, at, domain = value.rpartition("@")
    if not (at and local and domain):
        return MASK
    return f"{mask_text(local)}@{domain.lower()}"


def mask_phone(value: str) -> str:
    """`+39 333 1234567` -> `***67`."""
    if not value.strip():
        return ""
    digits = re.sub(r"\D", "", value)
    return MASK + digits[-_SHOWN_TAIL:] if len(digits) >= _MIN_PHONE_DIGITS else MASK


def _compact(value: str) -> str:
    return _SEPARATORS.sub("", value).upper()


def mask_vat_number(value: str) -> str:
    """`IT12345678901` -> `IT***01`: the country prefix, if any, and the last two characters."""
    compact = _compact(value)
    if not compact:
        return ""
    if len(compact) < _MIN_ID:
        return MASK
    prefix = compact[:2] if compact[:2].isalpha() else ""
    return prefix + MASK + compact[-_SHOWN_TAIL:]


def mask_tax_id(value: str) -> str:
    """`RSSMRA80A01H501U` -> `***1U`: a personal tax id often opens with the person's initials."""
    compact = _compact(value)
    if not compact:
        return ""
    return MASK + compact[-_SHOWN_TAIL:] if len(compact) >= _MIN_ID else MASK


def _mask_address_field(key: str, value: str) -> str:
    if key in _CLEAR_KEYS:
        return value.strip()
    if key in _NAME_KEYS:
        return mask_name(value)
    if key in _EMAIL_KEYS:
        return mask_email(value)
    if key in _PHONE_KEYS:
        return mask_phone(value)
    if key in _VAT_KEYS:
        return mask_vat_number(value)
    if key in _TAX_ID_KEYS:
        return mask_tax_id(value)
    return mask_text(value)


def mask_address(address: object) -> dict[str, str]:
    """Each text field of a stored address masked by its kind, in stored order. Empty and
    non-text values (an anonymised address holds none) are dropped."""
    if not isinstance(address, Mapping):
        return {}
    masked: dict[str, str] = {}
    for key, value in address.items():
        if isinstance(value, str) and value.strip():
            masked[str(key)] = _mask_address_field(str(key), value)
    return masked


class _OrderLike(Protocol):
    customer_name: str
    email: str
    customer_vat_number: str
    customer_tax_id: str
    billing_address: Any
    shipping_address: Any


@dataclass(frozen=True)
class CustomerFields:
    """The personal fields of one order's snapshot, in clear or masked."""

    name: str = ""
    email: str = ""
    vat_number: str = ""
    tax_id: str = ""
    billing_address: Mapping[str, str] = field(default_factory=dict)
    shipping_address: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def of(cls, order: _OrderLike) -> "CustomerFields":
        """The fields of an order (or anything with the same attributes), addresses as text."""
        return cls(
            name=order.customer_name,
            email=order.email,
            vat_number=order.customer_vat_number,
            tax_id=order.customer_tax_id,
            billing_address=_text_fields(order.billing_address),
            shipping_address=_text_fields(order.shipping_address),
        )


def _text_fields(address: object) -> dict[str, str]:
    if not isinstance(address, Mapping):
        return {}
    return {str(k): v for k, v in address.items() if isinstance(v, str) and v.strip()}


def mask_customer(fields: CustomerFields) -> CustomerFields:
    """Every personal field masked by its rule."""
    return CustomerFields(
        name=mask_name(fields.name),
        email=mask_email(fields.email),
        vat_number=mask_vat_number(fields.vat_number),
        tax_id=mask_tax_id(fields.tax_id),
        billing_address=mask_address(fields.billing_address),
        shipping_address=mask_address(fields.shipping_address),
    )


def customer_view(fields: CustomerFields, privacy_status: str) -> CustomerFields:
    """What an ordinary viewer may see of an order in `privacy_status` (no reveal: ORD.14 later
    slices add the audited in-clear view for the vendor owner, accounting and Tax/Audit)."""
    return mask_customer(fields) if masks(privacy_status) else fields
