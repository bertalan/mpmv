"""SEO.27: the staff settings that keep products out of the Google feed."""

import datetime as dt

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.tests.factories import UserFactory
from apps.catalog.tests.factories import CategoryFactory, ProductFactory, ProductImageFactory
from apps.core.models import AuditLog
from apps.core.tests.factories import MediaImageFactory
from apps.seo import feed_exclusion_engine as engine
from apps.seo import feed_exclusions as services
from apps.seo.models import FeedExclusion
from apps.seo.tests.factories import FeedExclusionFactory

pytestmark = pytest.mark.django_db

BEFORE = dt.date(2027, 1, 30)
FROM = dt.date(2027, 1, 31)


def staff() -> object:
    return UserFactory.create(superuser=True)


def reason(product: object, country: str, today: dt.date = BEFORE) -> str | None:
    return engine.feed_exclusion(services.feed_facts(product), country, today)  # type: ignore[arg-type]


def test_a_product_under_a_banned_category_is_out_in_every_country_and_descendants_inherit() -> (
    None
):
    parent = CategoryFactory.create()
    child = CategoryFactory.create(parent=parent)
    product = ProductFactory.create(category=child)
    services.set_feed_exclusion(staff(), mode=engine.NEVER, category=parent)
    assert reason(product, "IT") == engine.REASON_NEVER
    assert reason(product, "DE") == engine.REASON_NEVER


def test_a_factory_rule_keeps_its_product_out_in_every_country() -> None:
    rule = FeedExclusionFactory.create()
    assert reason(rule.product, "IT") == engine.REASON_NEVER  # type: ignore[arg-type]
    assert reason(rule.product, "DE") == engine.REASON_NEVER  # type: ignore[arg-type]


def test_restricted_in_de_is_in_for_it_and_out_for_de() -> None:
    product = ProductFactory.create()
    services.set_feed_exclusion(staff(), mode=engine.COUNTRIES, countries=["de"], product=product)
    assert reason(product, "IT") is None
    assert reason(product, "DE") == engine.REASON_RESTRICTED


def test_a_product_setting_overrides_its_category() -> None:
    category = CategoryFactory.create()
    product = ProductFactory.create(category=category)
    user = staff()
    services.set_feed_exclusion(user, mode=engine.NEVER, category=category)
    services.set_feed_exclusion(user, mode=engine.ALLOW, product=product)
    assert reason(product, "IT") is None


def test_a_480_by_640_cover_is_reported_then_left_out() -> None:
    product = ProductFactory.create()
    image = MediaImageFactory.create(file__width=480, file__height=640)
    ProductImageFactory.create(product=product, image=image, is_cover=True)
    facts = services.feed_facts(product)
    assert facts.cover_size == (480, 640)
    assert reason(product, "IT", BEFORE) is None
    assert engine.image_floor_notice(facts, BEFORE) is not None
    assert reason(product, "IT", FROM) == engine.REASON_IMAGE_FLOOR


def test_dry_run_counts_the_products_and_writes_nothing() -> None:
    parent = CategoryFactory.create()
    child = CategoryFactory.create(parent=parent)
    ProductFactory.create(category=parent)
    ProductFactory.create(category=child)
    ProductFactory.create(category=CategoryFactory.create())
    changes = services.set_feed_exclusion(staff(), mode=engine.NEVER, category=parent, dry_run=True)
    assert changes.changes[0].after["affected_products"] == 2  # type: ignore[index]
    assert not FeedExclusion.objects.exists()
    assert not AuditLog.objects.filter(target_model="seo.feedexclusion").exists()


def test_one_audit_entry_per_change_and_none_for_a_repeat() -> None:
    product = ProductFactory.create()
    user = staff()
    services.set_feed_exclusion(user, mode=engine.NEVER, product=product)
    services.set_feed_exclusion(user, mode=engine.NEVER, product=product)
    services.set_feed_exclusion(
        user, mode=engine.COUNTRIES, countries=["DE", "FR"], product=product
    )
    services.clear_feed_exclusion(user, product=product)
    entries = AuditLog.objects.filter(target_model="seo.feedexclusion")
    assert entries.count() == 3
    assert not FeedExclusion.objects.exists()


def test_only_staff_and_valid_input() -> None:
    product = ProductFactory.create()
    with pytest.raises(PermissionDenied):
        services.set_feed_exclusion(UserFactory.create(), mode=engine.NEVER, product=product)
    user = staff()
    for kwargs, code in (
        ({"mode": engine.COUNTRIES, "countries": [], "product": product}, "countries_required"),
        ({"mode": engine.COUNTRIES, "countries": ["XX"], "product": product}, "invalid_country"),
        ({"mode": engine.ALLOW, "category": CategoryFactory.create()}, "category_allow"),
        ({"mode": "bogus", "product": product}, "unknown_mode"),
    ):
        with pytest.raises(ValidationError) as caught:
            services.set_feed_exclusion(user, **kwargs)
        assert caught.value.code == code
