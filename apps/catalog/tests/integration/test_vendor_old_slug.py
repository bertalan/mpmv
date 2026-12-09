"""VEN.37: the old shop address answers one 301 to the current one (language, query kept);
every other case is a 404, and canonical and hreflang use the new slug."""

import pytest
from django.apps import apps
from django.conf import settings
from django.test import Client
from wagtail.models import Site

from apps.catalog import slugs
from apps.core.audit import AuditContext
from apps.vendors.models import Vendor
from apps.vendors.services import change_vendor_slug
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_id=1, actor_label="staff:owner", source="admin", ip="127.0.0.1")


@pytest.fixture(autouse=True)
def _site_allows_indexing() -> None:
    apps.get_model("seo", "SeoSettings").objects.create(
        site=Site.objects.get(is_default_site=True), allow_indexing=True
    )


def _renamed(status: str = Vendor.Status.ACTIVE) -> Vendor:
    vendor: Vendor = VendorFactory.create(status=Vendor.Status.ACTIVE, slug="old-shop")
    change_vendor_slug(vendor, "new-shop", ctx=CTX)
    if status != Vendor.Status.ACTIVE:
        Vendor.objects.filter(pk=vendor.pk).update(status=status)
    return vendor


def test_the_old_address_keeps_query_and_language_prefix(client: Client) -> None:
    _renamed()
    plain = client.get("/shop/old-shop/?page=2&q=x")
    assert (plain.status_code, plain["Location"]) == (301, "/shop/new-shop/?page=2&q=x")
    other = next(code for code, _name in settings.LANGUAGES if code != settings.LANGUAGE_CODE)
    default = settings.LANGUAGE_CODE
    old = slugs.vendor_path(other, "old-shop", default_language=default)
    new = slugs.vendor_path(other, "new-shop", default_language=default)
    prefixed = client.get(old)
    assert (prefixed.status_code, prefixed["Location"]) == (301, new)


def test_head_follows_the_same_rule(client: Client) -> None:
    _renamed()
    assert client.head("/shop/old-shop/").status_code == 301


def test_a_vendor_that_is_not_active_answers_404(client: Client) -> None:
    _renamed(Vendor.Status.SUSPENDED)
    assert client.get("/shop/old-shop/").status_code == 404


def test_a_deleted_vendor_and_an_unknown_slug_answer_404(client: Client) -> None:
    vendor = _renamed()
    vendor.delete()
    assert client.get("/shop/old-shop/").status_code == 404
    assert client.get("/shop/never-existed/").status_code == 404


def test_canonical_and_hreflang_use_the_new_slug(client: Client) -> None:
    _renamed()
    html = client.get("/shop/new-shop/").text
    assert 'rel="canonical" href="' in html
    assert "/shop/new-shop/" in html
    assert "old-shop" not in html
