"""VEN.37 2/2: the slug is read-only on an existing vendor in the Django admin, so a direct
edit cannot bypass the history (the Manager page and `change_vendor_slug` are the way)."""

import pytest
from django.contrib.admin.sites import site
from django.test import RequestFactory

from apps.vendors.admin import VendorAdmin
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db


def test_the_slug_is_read_only_on_an_existing_vendor() -> None:
    admin = VendorAdmin(Vendor, site)
    request = RequestFactory().get("/")
    assert "slug" in admin.get_readonly_fields(request, VendorFactory.create())


def test_the_slug_stays_editable_when_adding_a_vendor() -> None:
    admin = VendorAdmin(Vendor, site)
    request = RequestFactory().get("/")
    assert "slug" not in admin.get_readonly_fields(request, None)
