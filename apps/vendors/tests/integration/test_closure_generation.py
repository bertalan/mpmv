"""ARC.40: the VEN.20 closure generation is a column on the vendor, bumped in the closure's own
transaction, so every process reads the same number (no per-process cache counter)."""

import datetime as dt
from typing import Any

import pytest
from django.core.cache import cache
from django.db import transaction

from apps.core.audit import AuditContext
from apps.vendors.closure_cache import generation
from apps.vendors.models import Vendor, VendorClosure
from apps.vendors.services import add_closure, delete_closure, save_vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

D = dt.date
TODAY = D(2027, 6, 1)
CTX = AuditContext(actor_id=1, actor_label="vendor:owner", source="vendor_area", ip="127.0.0.1")


def test_a_closure_change_moves_the_generation_without_waiting_for_the_commit() -> None:
    vendor = VendorFactory.create()
    before = generation(vendor.pk)
    add_closure(vendor, D(2027, 8, 1), D(2027, 8, 15), ctx=CTX, today=TODAY)
    assert generation(vendor.pk) == before + 1
    assert Vendor.objects.get(pk=vendor.pk).closure_generation == before + 1


def test_another_process_sees_the_bump(django_capture_on_commit_callbacks: Any) -> None:
    """Another process has its own, empty, local cache: the number must not live there."""
    vendor = VendorFactory.create()
    before = generation(vendor.pk)
    with django_capture_on_commit_callbacks(execute=True):
        add_closure(vendor, D(2027, 8, 1), D(2027, 8, 15), ctx=CTX, today=TODAY)
    bumped = generation(vendor.pk)
    assert bumped == before + 1
    cache.clear()
    assert generation(vendor.pk) == bumped


def test_a_rolled_back_closure_change_leaves_the_generation_alone() -> None:
    vendor = VendorFactory.create()
    add_closure(vendor, D(2027, 8, 1), D(2027, 8, 15), ctx=CTX, today=TODAY)
    closure = VendorClosure.objects.get(vendor=vendor)
    before = generation(vendor.pk)

    def change_that_fails() -> None:
        with transaction.atomic():
            delete_closure(closure, ctx=CTX, today=TODAY)
            raise RuntimeError("the surrounding change fails")

    with pytest.raises(RuntimeError):
        change_that_fails()
    assert generation(vendor.pk) == before


def test_an_unknown_vendor_has_generation_zero() -> None:
    assert generation(10**9) == 0


def test_a_save_of_a_stale_vendor_keeps_the_bump() -> None:
    """A vendor loaded before a closure change and saved after it never writes the old number
    back (lane-b review of #1250): neither through the service nor through a plain save."""
    vendor = VendorFactory.create()
    stale = Vendor.objects.get(pk=vendor.pk)
    other_stale = Vendor.objects.get(pk=vendor.pk)
    add_closure(vendor, D(2027, 8, 1), D(2027, 8, 15), ctx=CTX, today=TODAY)
    bumped = generation(vendor.pk)
    stale.display_name = "Renamed shop"
    save_vendor(stale, ctx=CTX)
    assert generation(vendor.pk) == bumped
    assert Vendor.objects.get(pk=vendor.pk).display_name == "Renamed shop"
    other_stale.save()
    assert generation(vendor.pk) == bumped


def test_a_full_save_still_writes_every_other_field_and_a_new_vendor_inserts() -> None:
    vendor = VendorFactory.build()
    vendor.save()
    assert Vendor.objects.filter(pk=vendor.pk).exists()
    vendor.display_name = "Another name"
    vendor.save()
    assert Vendor.objects.get(pk=vendor.pk).display_name == "Another name"
