"""CORE.31 (D-44): regression pins for the keys of inactive vendors on the real catalog API.

CORE.14 built the policy and `test_vendor_key_policy.py` pins it on the test API. This file pins
the same three cases on the production endpoints a vendor key really uses, with no change of
behaviour:

- A suspended vendor's key reads (200).
- The same key on the write scope answers 403, dry-run included, and nothing is created.
- A closed vendor's key answers 401 on reads and on writes (dry-run included).
"""

from typing import Any

import pytest
from django.test import Client

from apps.api.engine import Reason
from apps.api.tests.factories import ApiClientFactory
from apps.catalog.models import Product
from apps.core.i18n import primary_language
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

READ_URL = "/api/v1/catalog/attributes"
WRITE_URL = "/api/v1/catalog/products"
SCOPES = ["catalog:read", "catalog:write"]


def _key_of(status: str) -> str:
    vendor = VendorFactory.create(status=status)
    _, key = ApiClientFactory.create_with_key(vendor=vendor, scopes=SCOPES)
    return key


def _read(client: Client, key: str) -> Any:
    return client.get(READ_URL, headers={"Authorization": f"Bearer {key}"})


def _write(client: Client, key: str, *, dry_run: bool) -> Any:
    payload = {
        "sku": "PIN-1",
        "kind": "simple",
        "price_net": "10.00",
        "weight_kg": "0.100",
        "translations": [{"language": primary_language(), "title": "Pinned"}],
    }
    return client.post(
        WRITE_URL + ("?dry_run=true" if dry_run else ""),
        payload,
        content_type="application/json",
        headers={"Authorization": f"Bearer {key}"},
    )


def test_a_suspended_vendors_key_reads(client: Client) -> None:
    assert _read(client, _key_of(Vendor.Status.SUSPENDED)).status_code == 200


@pytest.mark.parametrize("dry_run", [False, True])
def test_a_suspended_vendors_key_gets_403_on_the_write_scope(client: Client, dry_run: bool) -> None:
    response = _write(client, _key_of(Vendor.Status.SUSPENDED), dry_run=dry_run)

    assert response.status_code == 403
    assert response.json()["code"] == Reason.VENDOR_SUSPENDED
    assert not Product.objects.exists()


def test_a_closed_vendors_key_gets_401_on_reads(client: Client) -> None:
    response = _read(client, _key_of(Vendor.Status.CLOSED))

    assert response.status_code == 401
    assert response.json()["code"] == Reason.VENDOR_CLOSED


@pytest.mark.parametrize("dry_run", [False, True])
def test_a_closed_vendors_key_gets_401_on_writes(client: Client, dry_run: bool) -> None:
    response = _write(client, _key_of(Vendor.Status.CLOSED), dry_run=dry_run)

    assert response.status_code == 401
    assert response.json()["code"] == Reason.VENDOR_CLOSED
    assert not Product.objects.exists()
