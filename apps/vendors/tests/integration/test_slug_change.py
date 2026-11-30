"""VEN.37 part 1: change a vendor's slug, keep the history, answer 301 from old slugs."""

from typing import Any

import pytest
from django.core.exceptions import ValidationError
from django.test import Client

from apps.core.audit import AuditContext
from apps.core.i18n import primary_language
from apps.core.models import AuditLog, TranslationStatus
from apps.vendors.models import Vendor, VendorSlugHistory
from apps.vendors.services import SLUG_CHANGED, change_vendor_slug, vendor_by_old_slug
from apps.vendors.tests.factories import (
    VendorFactory,
    VendorSlugHistoryFactory,
    VendorTranslationFactory,
)

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_id=1, actor_label="staff:owner", source="admin", ip="127.0.0.1")


def _active(**kwargs: object) -> Vendor:
    vendor: Vendor = VendorFactory.create(status=Vendor.Status.ACTIVE, **kwargs)
    return vendor


def test_the_change_sets_the_slug_keeps_the_old_one_and_audits() -> None:
    vendor = _active(slug="old-shop")
    changes = change_vendor_slug(vendor, "new-shop", ctx=CTX)
    vendor.refresh_from_db()
    assert vendor.slug == "new-shop"
    assert VendorSlugHistory.objects.get(slug="old-shop").vendor == vendor
    entry = AuditLog.objects.get(action=SLUG_CHANGED)
    assert AuditLog.objects.count() == 1  # the history row adds no second audit entry
    assert entry.vendor_key == str(vendor.public_id)
    assert entry.before == {"slug": "old-shop"}
    assert entry.after == {"slug": "new-shop"}
    assert changes.summary()["update"] == 1


def test_dry_run_changes_nothing() -> None:
    vendor = _active(slug="old-shop")
    changes = change_vendor_slug(vendor, "new-shop", ctx=CTX, dry_run=True)
    vendor.refresh_from_db()
    assert vendor.slug == "old-shop"
    assert not VendorSlugHistory.objects.exists()
    assert not AuditLog.objects.filter(action=SLUG_CHANGED).exists()
    assert not changes.is_empty


def test_the_same_slug_is_a_no_op() -> None:
    vendor = _active(slug="old-shop")
    assert change_vendor_slug(vendor, "old-shop", ctx=CTX).is_empty
    assert not VendorSlugHistory.objects.exists()


def test_another_vendor_cannot_take_an_old_slug() -> None:
    first = _active(slug="old-shop")
    change_vendor_slug(first, "new-shop", ctx=CTX)
    second = _active(slug="other-shop")
    for dry_run in (False, True):
        with pytest.raises(ValidationError):
            change_vendor_slug(second, "old-shop", ctx=CTX, dry_run=dry_run)
    second.refresh_from_db()
    assert second.slug == "other-shop"


def test_any_history_row_reserves_its_slug() -> None:
    old = VendorSlugHistoryFactory.create()
    other = _active(slug="other-shop")
    with pytest.raises(ValidationError):
        change_vendor_slug(other, old.slug, ctx=CTX)
    other.refresh_from_db()
    assert other.slug == "other-shop"


def test_a_vendor_may_take_back_its_own_old_slug(client: Client) -> None:
    """Lane-a decision on #1200: undo a typo. The row of the taken-back slug goes, the slug it
    leaves redirects, and another vendor still cannot take either."""
    vendor = _active(slug="x-shop")
    change_vendor_slug(vendor, "y-shop", ctx=CTX)
    change_vendor_slug(vendor, "x-shop", ctx=CTX)
    vendor.refresh_from_db()
    assert vendor.slug == "x-shop"
    assert not VendorSlugHistory.objects.filter(slug="x-shop").exists()
    assert client.get("/shop/x-shop/").status_code == 200
    response = client.get("/shop/y-shop/")
    assert response.status_code == 301
    assert response["Location"] == "/shop/x-shop/"
    assert AuditLog.objects.filter(action=SLUG_CHANGED).count() == 2
    other = _active(slug="other-shop")
    with pytest.raises(ValidationError):
        change_vendor_slug(other, "y-shop", ctx=CTX)


def test_taking_back_an_old_slug_keeps_the_other_old_slugs_redirecting() -> None:
    vendor = _active(slug="a-shop")
    change_vendor_slug(vendor, "b-shop", ctx=CTX)
    change_vendor_slug(vendor, "c-shop", ctx=CTX)
    change_vendor_slug(vendor, "a-shop", ctx=CTX)
    assert vendor_by_old_slug("b-shop") == vendor
    assert vendor_by_old_slug("c-shop") == vendor
    assert vendor_by_old_slug("a-shop") is None


def test_a_current_slug_of_another_vendor_is_refused() -> None:
    _active(slug="taken-shop")
    vendor = _active(slug="mine")
    with pytest.raises(ValidationError):
        change_vendor_slug(vendor, "taken-shop", ctx=CTX)


@pytest.mark.parametrize("slug", ["admin", "Not A Slug", ""])
def test_reserved_and_malformed_slugs_are_refused(slug: str) -> None:
    vendor = _active(slug="mine")
    with pytest.raises(ValidationError):
        change_vendor_slug(vendor, slug, ctx=CTX)


def test_a_new_vendor_never_gets_an_old_slug_from_its_name() -> None:
    vendor = _active(display_name="Rossi", slug="rossi")
    change_vendor_slug(vendor, "rossi-ceramics", ctx=CTX)
    newcomer = VendorFactory.create(display_name="Rossi", slug="")
    assert newcomer.slug == "rossi-2"


def test_deleting_the_vendor_keeps_its_slug_history_and_the_slug_reserved() -> None:
    vendor = _active(slug="old-shop")
    change_vendor_slug(vendor, "new-shop", ctx=CTX)
    vendor.delete()
    row = VendorSlugHistory.objects.get(slug="old-shop")
    assert row.vendor is None
    assert vendor_by_old_slug("old-shop") is None
    other = _active(slug="other-shop")
    with pytest.raises(ValidationError):
        change_vendor_slug(other, "old-shop", ctx=CTX)


def test_the_old_slug_resolves_to_the_current_vendor() -> None:
    vendor = _active(slug="old-shop")
    change_vendor_slug(vendor, "mid-shop", ctx=CTX)
    change_vendor_slug(vendor, "new-shop", ctx=CTX)
    assert vendor_by_old_slug("old-shop") == vendor
    assert vendor_by_old_slug("mid-shop") == vendor
    assert vendor_by_old_slug("new-shop") is None


def test_the_old_shop_url_answers_301_with_its_query_kept(client: Client) -> None:
    vendor = _active(slug="old-shop")
    change_vendor_slug(vendor, "new-shop", ctx=CTX)
    response = client.get("/shop/old-shop/?page=2")
    assert response.status_code == 301
    assert response["Location"] == "/shop/new-shop/?page=2"
    assert client.get("/shop/new-shop/").status_code == 200


def test_the_old_url_keeps_the_language_prefix(client: Client) -> None:
    vendor = _active(slug="old-shop")
    change_vendor_slug(vendor, "new-shop", ctx=CTX)
    response = client.get("/it/shop/old-shop/")
    assert response.status_code == 301
    assert response["Location"] == "/it/shop/new-shop/"


def test_the_canonical_of_the_shop_uses_the_new_slug(client: Client) -> None:
    from django.apps import apps
    from wagtail.models import Site

    apps.get_model("seo", "SeoSettings").objects.create(
        site=Site.objects.get(is_default_site=True), allow_indexing=True
    )
    vendor = _active(slug="old-shop")
    VendorTranslationFactory.create(
        vendor=vendor, language=primary_language(), status=TranslationStatus.PUBLISHED
    )
    change_vendor_slug(vendor, "new-shop", ctx=CTX)
    html = client.get("/shop/new-shop/").content.decode()
    assert 'rel="canonical" href="http://localhost/shop/new-shop/"' in html
    assert "old-shop" not in html


def test_an_old_slug_of_an_inactive_vendor_is_a_404(client: Client) -> None:
    vendor = VendorFactory.create(slug="old-shop")
    change_vendor_slug(vendor, "new-shop", ctx=CTX)
    assert client.get("/shop/old-shop/").status_code == 404


def test_an_unknown_slug_is_a_404(client: Client) -> None:
    assert client.get("/shop/never-existed/").status_code == 404


def _top_level_words() -> set[str]:
    """First literal path segment of every route, with and without the language prefix."""
    import re

    from django.urls import URLResolver, get_resolver
    from django.urls.resolvers import LocalePrefixPattern

    words: set[str] = set()

    def walk(patterns: list[Any]) -> None:
        for entry in patterns:
            text = str(entry.pattern)
            transparent = isinstance(entry.pattern, LocalePrefixPattern) or text == ""
            if isinstance(entry, URLResolver) and transparent:
                walk(entry.url_patterns)  # the language prefix or an unprefixed include
                continue
            match = re.match(r"\^?([a-z0-9][a-z0-9-]*)(?:/|\$|$)", text)
            if match:
                words.add(match.group(1))

    walk(list(get_resolver().url_patterns))
    return words


def test_every_top_level_route_word_is_reserved() -> None:
    """Derived from the URL conf, not a hand list: a new route cannot be taken as a slug."""
    from apps.vendors.models import reserved_slugs

    words = _top_level_words()
    assert {"admin", "vendor"} <= words  # the walk finds the real routes
    assert words - reserved_slugs() == set()


@pytest.mark.parametrize("word", ["claim", "terms", "apply", "feed", "events", "sitemap", "it"])
def test_route_words_and_language_codes_are_reserved(word: str) -> None:
    vendor = _active(slug="mine")
    with pytest.raises(ValidationError):
        change_vendor_slug(vendor, word, ctx=CTX)


def test_a_derived_slug_never_is_a_reserved_word() -> None:
    assert VendorFactory.create(display_name="Admin", slug="").slug == "admin-2"


def test_a_direct_save_cannot_take_an_old_slug_or_a_reserved_word() -> None:
    """Admin, import and claim write `Vendor.slug` without the service."""
    old = VendorSlugHistoryFactory.create(slug="old-shop")
    other = _active(slug="other-shop")
    other.slug = old.slug
    with pytest.raises(ValidationError):
        other.save()
    other.slug = "admin"
    with pytest.raises(ValidationError):
        other.save()
    with pytest.raises(ValidationError):
        VendorFactory.create(slug="old-shop")


def test_a_direct_slug_change_keeps_the_old_slug_in_the_history() -> None:
    vendor = _active(slug="old-shop")
    vendor.slug = "new-shop"
    vendor.save()
    assert vendor_by_old_slug("old-shop") == vendor


def test_a_lost_race_for_the_same_free_slug_is_a_validation_error_and_the_database_is_usable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real unique violation: the rival's row appears after the check, before the save."""
    from apps.vendors import engine

    vendor = _active(slug="mine")
    real_check = engine.slug_error

    def check_then_lose_the_race(slug: str, taken: object, reserved: object) -> str | None:
        error = real_check(slug, taken, reserved)  # type: ignore[arg-type]
        _active(slug=slug)  # the rival commits first
        return error

    monkeypatch.setattr(engine, "slug_error", check_then_lose_the_race)
    with pytest.raises(ValidationError):
        change_vendor_slug(vendor, "free-slug", ctx=CTX)
    monkeypatch.undo()
    vendor.refresh_from_db()  # the connection is still usable after the violation
    assert vendor.slug == "mine"
    assert not AuditLog.objects.filter(action=SLUG_CHANGED).exists()
    assert not VendorSlugHistory.objects.exists()
    change_vendor_slug(vendor, "other-free-slug", ctx=CTX)
