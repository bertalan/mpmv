"""ORD.14 slice 1: a `restricted_tax_only` order shows masked personal fields on the vendor's
order page (D-29, D-30), and the raw values reach neither the HTML nor the template context.

The audited in-clear view for the vendor owner, the accounting role and the platform Tax/Audit
permission comes in a later slice: until then every vendor member, the owner included, sees the
masked form.
"""

import datetime as dt
import zoneinfo

import pytest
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
NAME = "Jane Example"
EMAIL = "jane.example@example.com"
VAT = "IT12345678901"
TAX_ID = "EXMJNE80A01Z000X"
ADDRESS = {
    "name": "Jane Example",
    "line1": "42 Sample Road",
    "postcode": "00199",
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
    "00199",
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
    assert_no_raw_value(repr({k: context[k] for k in ("customer_name", "address", "country")}))


def test_an_active_order_is_shown_normally(client: Client, owner: User, sub: VendorOrder) -> None:
    verified_login(client, owner)
    response = client.get(page(sub))
    assert response.status_code == 200
    assert NAME in response.text
    assert "42 Sample Road" in response.text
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
