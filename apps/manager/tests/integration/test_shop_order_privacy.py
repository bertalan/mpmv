"""ORD.14 slice 1: a `restricted_tax_only` order shows masked personal fields on the vendor's
order page (D-29, D-30), and the raw values reach neither the HTML nor the template context.

The audited in-clear view for the vendor owner, the accounting role and the platform Tax/Audit
permission comes in a later slice: until then every vendor member, the owner included, sees the
masked form.
"""

import datetime as dt
import types
import zoneinfo
from collections.abc import Iterator
from typing import Any

import pytest
from django.db.models import Model
from django.test import Client

from apps.accounts.models import User
from apps.accounts.tests.mfa import verified_login
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.orders import services
from apps.orders.engine import tax_retention_until
from apps.orders.models import Order, VendorOrder
from apps.orders.tests.factories import paid_vendor_order, unchecked
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorMemberFactory

from .conftest import SHOP

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM)

# Obviously fake personal data; every value is long enough for a masked form to differ.
# The postcode mixes letters and a space on purpose: a digits-only one (for example 00199) is a
# substring of order numbers such as 2999-000199 and made the page assertions flaky.
NAME = "Jane Example"
EMAIL = "jane.example@example.com"
VAT = "IT12345678901"
TAX_ID = "EXMJNE80A01Z000X"
ADDRESS = {
    "name": "Jane Example",
    "line1": "42 Sample Road",
    "postcode": "ZX9 4QF",
    "city": "Fakeville",
    "country": "IT",
    "phone": "+39 333 0001122",
}
RAW = [
    NAME,
    "Jane",
    "Example",
    EMAIL,
    "jane.example",
    VAT,
    "12345678901",
    TAX_ID,
    "42 Sample Road",
    "Sample Road",
    "ZX9 4QF",
    "Fakeville",
    "+39 333 0001122",
    "0001122",
]


@pytest.fixture
def sub(vendor: Vendor) -> VendorOrder:
    return paid_vendor_order(
        vendor,
        order__customer_name=NAME,
        order__email=EMAIL,
        order__customer_vat_number=VAT,
        order__customer_tax_id=TAX_ID,
        order__billing_address=dict(ADDRESS),
        order__shipping_address=dict(ADDRESS),
    )


def restrict(sub: VendorOrder) -> None:
    """Age the order past the active phase and move it to `restricted_tax_only` (ORD.2 scrub)."""
    created = dt.datetime.now(dt.UTC) - dt.timedelta(days=366 * 3)
    until = tax_retention_until(created, zoneinfo.ZoneInfo("Europe/Rome"))
    with unchecked():
        Order.objects.filter(pk=sub.order_id).update(created_at=created, tax_retention_until=until)
    services.restrict_order(Order.objects.get(pk=sub.order_id), ctx=CTX)
    assert Order.objects.get(pk=sub.order_id).privacy_status == "restricted_tax_only"


def page(sub: VendorOrder) -> str:
    return f"{SHOP}orders/{sub.public_id}/"


def assert_no_raw_value(text: str) -> None:
    for raw in RAW:
        assert raw not in text, raw


# The values long and specific enough that no unrelated string (a token, a factory name) holds them.
DISTINCT_RAW = [NAME, EMAIL, VAT, TAX_ID, "42 Sample Road", "Fakeville", "+39 333 0001122"]
_OPAQUE = (type, types.ModuleType, types.FunctionType, types.MethodType, types.BuiltinFunctionType)


def walk(value: Any, seen: set[int], depth: int = 0) -> Iterator[Any]:
    """Every value reachable from `value`: containers, and the attributes of any object."""
    if depth > 6 or id(value) in seen or isinstance(value, _OPAQUE):
        return
    seen.add(id(value))
    yield value
    if isinstance(value, str | bytes | int | float | bool | dt.date | dt.datetime | type(None)):
        return
    if isinstance(value, dict):
        children: list[Any] = [*value.keys(), *value.values()]
    elif isinstance(value, list | tuple | set | frozenset):
        children = list(value)
    else:
        try:
            children = [v for k, v in vars(value).items() if not k.startswith("__")]
        except TypeError:  # no instance dict (slots, C types)
            return
    for child in children:
        yield from walk(child, seen, depth + 1)


def context_values(response: Any) -> list[Any]:
    """Every value the rendered templates could reach, from each template's flattened context."""
    contexts = response.context
    assert contexts is not None
    seen: set[int] = set()
    found: list[Any] = []
    for context in contexts if isinstance(contexts, list) else [contexts]:
        found.extend(walk(context.flatten(), seen))
    return found


@pytest.mark.parametrize("role", ["owner", "staff"])
def test_a_restricted_order_shows_the_masked_name_and_no_raw_personal_field(
    client: Client, vendor: Vendor, owner: User, sub: VendorOrder, role: str
) -> None:
    restrict(sub)
    user = owner if role == "owner" else VendorMemberFactory.create(vendor=vendor, role=role).user
    verified_login(client, user)
    response = client.get(page(sub))
    assert response.status_code == 200
    assert "J*** E***" in response.text
    assert "data-privacy-masked" in response.text
    assert sub.order.number in response.text  # the order itself stays readable
    assert_no_raw_value(response.text)


def test_the_template_context_holds_no_raw_personal_field(
    client: Client, owner: User, sub: VendorOrder
) -> None:
    """A debug or error page renders the context: nothing raw may be in it."""
    restrict(sub)
    verified_login(client, owner)
    response = client.get(page(sub))
    context = response.context
    assert context is not None
    assert context["customer_name"] == "J*** E***"
    assert context["address"] == []
    values = context_values(response)
    # No order model at all: a VendorOrder would carry its Order, and the Order every raw field.
    leaked = [v for v in values if isinstance(v, Model) and v._meta.app_label == "orders"]
    assert leaked == []
    for value in values:
        if isinstance(value, str):
            for raw in DISTINCT_RAW:
                assert raw not in value, (raw, value)
    assert_no_raw_value(response.text)


def test_an_active_order_is_shown_normally(client: Client, owner: User, sub: VendorOrder) -> None:
    verified_login(client, owner)
    response = client.get(page(sub))
    assert response.status_code == 200
    assert NAME in response.text
    assert "42 Sample Road" in response.text
    # Positive control: the values the masked tests assert absent really render here, verbatim.
    for shown in ("Fakeville", "ZX9 4QF", "+39 333 0001122"):
        assert shown in response.text, shown
    assert "data-privacy-masked" not in response.text
    assert EMAIL not in response.text  # the vendor page never showed the e-mail (ORD.6)


def test_an_anonymised_order_shows_its_placeholder_unmasked(
    client: Client, owner: User, sub: VendorOrder
) -> None:
    restrict(sub)
    with unchecked():
        Order.objects.filter(pk=sub.order_id).update(
            tax_retention_until=dt.date.today() - dt.timedelta(days=1)
        )
    services.anonymise_order(Order.objects.get(pk=sub.order_id), ctx=CTX)
    verified_login(client, owner)
    response = client.get(page(sub))
    assert response.status_code == 200
    assert "data-privacy-masked" not in response.text
    assert_no_raw_value(response.text)
