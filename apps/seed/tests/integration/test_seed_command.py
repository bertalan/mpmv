"""ARC.10: the seed command, its reset and its refusals, each test building its own seed.

The tests that work on the seed shared per module are in `test_seed.py`.
"""

import io
from decimal import Decimal

import pytest
from django.core.management import CommandError, call_command
from django.test import Client, override_settings
from wagtail.models import Locale

from apps.accounts.models import User
from apps.catalog.models import Product, ProductTranslation, Variant
from apps.catalog.taxonomy import Category
from apps.catalog.tests.factories import (
    CategoryFactory,
    CategoryTranslationFactory,
    ProductFactory,
)
from apps.cms.models import HomePage, LegalPage, StandardPage
from apps.cms.tests.factories import StandardPageFactory
from apps.core.i18n import configured_languages, primary_language
from apps.core.models import AuditLog
from apps.core.tests.factories import utc
from apps.events.models import EventPage
from apps.payments.models import ConnectedAccount
from apps.seed import data
from apps.seed.apps import check_not_allowed_on_live
from apps.seed.services import (
    TEST_CONTEXT,
    SeedConflict,
    SeedNotAllowed,
    reset,
    seed,
    seed_allowed,
    seed_vendors,
)
from apps.seed.tests.counts import counts
from apps.shipping.models import ShippingMethod, ShippingZone, SpecialAreaTreatment
from apps.tax.models import TaxRate
from apps.vendors.models import CommissionRule, Vendor
from apps.vendors.tests.factories import CommissionRuleFactory, VendorFactory

pytestmark = pytest.mark.django_db

if len(configured_languages()) < 3:  # I18N.15 part 3: these cases name three languages
    pytest.skip("needs three configured languages", allow_module_level=True)

SEEDED_MODELS = (
    Vendor,
    Product,
    ProductTranslation,
    Variant,
    Category,
    ShippingZone,
    ShippingMethod,
    SpecialAreaTreatment,
    TaxRate,
    CommissionRule,
    StandardPage,
    LegalPage,
    EventPage,
    ConnectedAccount,
    User,
    AuditLog,
)


def test_a_dry_run_writes_nothing() -> None:
    before = counts()

    changes = seed(ctx=TEST_CONTEXT, dry_run=True)

    assert not changes.is_empty
    assert counts() == before
    assert not Vendor.objects.filter(slug=data.VENDORS[0].slug).exists()


def test_reset_removes_only_the_seed_and_a_new_seed_restores_it() -> None:
    other_vendor = VendorFactory.create(status=Vendor.Status.ACTIVE)
    other_product = ProductFactory.create(vendor=other_vendor, languages=[primary_language()])
    other_category = CategoryFactory.create()
    CategoryTranslationFactory.create(category=other_category, slug="other-things")
    seed(ctx=TEST_CONTEXT)
    seeded = seed_vendors()
    audit_entries = AuditLog.objects.count()

    reset(ctx=TEST_CONTEXT)

    assert not Product.objects.filter(vendor__in=seeded).exists()
    assert not ShippingZone.objects.filter(vendor__in=seeded).exists()
    assert not StandardPage.objects.filter(slug=data.HOW_IT_WORKS.slug[primary_language()]).exists()
    assert not EventPage.objects.filter(slug__startswith="demo-").exists()
    assert not LegalPage.objects.filter(live=True, slug__startswith="demo-").exists()
    # Contract acceptances are append-only legal evidence (VEN.5): the vendors are closed.
    assert {v.status for v in seed_vendors()} == {Vendor.Status.CLOSED}
    assert AuditLog.objects.count() > audit_entries  # the reset is audited, nothing erased
    other_vendor.refresh_from_db()
    assert other_vendor.status == Vendor.Status.ACTIVE
    assert Product.objects.filter(pk=other_product.pk).exists()
    assert Category.objects.filter(pk=other_category.pk).exists()

    seed(ctx=TEST_CONTEXT)

    assert {v.status for v in seed_vendors()} == {Vendor.Status.ACTIVE}
    assert Product.objects.filter(vendor__in=seeded).count() == 50
    assert LegalPage.objects.filter(live=True, slug__startswith="demo-").count() == 10


def test_the_command_reports_the_changes_and_the_time() -> None:
    out = io.StringIO()

    call_command("seed", stdout=out)
    call_command("seed", stdout=out)

    lines = out.getvalue().splitlines()
    assert any("vendors.vendor" in line for line in lines)
    assert lines[-1].startswith("0 changes changed in ")


def test_real_rows_with_generic_keys_survive_a_seed_and_a_reset() -> None:
    """M2: the seed never adopts, and its reset never deletes, a row it did not create."""
    garden = CategoryFactory.create()
    CategoryTranslationFactory.create(category=garden, slug="garden")
    home = HomePage.objects.get(locale=Locale.get_default(), depth=2)
    how = StandardPageFactory.create(parent=home, title="How it works", slug="how-it-works")

    seed(ctx=TEST_CONTEXT)
    reset(ctx=TEST_CONTEXT)

    assert Category.objects.filter(pk=garden.pk).exists()
    assert StandardPage.objects.filter(pk=how.pk).exists()


def test_the_seed_never_adopts_a_real_vendor_with_its_slug() -> None:
    real = VendorFactory.create(display_name=data.VENDORS[0].display_name)
    assert real.slug == data.VENDORS[0].slug

    with pytest.raises(SeedConflict):
        seed(ctx=TEST_CONTEXT)

    assert seed_vendors() == []
    reset(ctx=TEST_CONTEXT)
    assert Vendor.objects.filter(pk=real.pk).exists()


@pytest.mark.parametrize(
    ("allow", "live_data", "allowed"),
    [(True, False, True), (False, False, False), (True, True, False), (False, True, False)],
)
def test_the_seed_runs_only_where_allowed_and_never_on_live_data(
    allow: bool, live_data: bool, allowed: bool
) -> None:
    with override_settings(ALLOW_SEED=allow, LIVE_DATA=live_data):
        assert seed_allowed() is allowed
        errors = [m.id for m in check_not_allowed_on_live()]
    assert errors == (["seed.E001"] if allow and live_data else [])


@pytest.mark.parametrize(("allow", "live_data"), [(False, False), (True, True)])
def test_seed_and_reset_refuse_to_run_where_not_allowed(allow: bool, live_data: bool) -> None:
    with override_settings(ALLOW_SEED=allow, LIVE_DATA=live_data):
        with pytest.raises(SeedNotAllowed):
            seed(ctx=TEST_CONTEXT)
        with pytest.raises(SeedNotAllowed):
            reset(ctx=TEST_CONTEXT)
        with pytest.raises(CommandError, match="never runs on LIVE"):
            call_command("seed")
        with pytest.raises(CommandError, match="never runs on LIVE"):
            call_command("seed", "--reset")
    assert not Vendor.objects.exists()


def test_the_seed_keeps_an_open_default_rule_staff_configured() -> None:
    own = CommissionRuleFactory.create(
        percent=Decimal("15.00"), valid_from=utc(2026, 1, 1), valid_to=None
    )
    seed(ctx=TEST_CONTEXT)
    assert list(CommissionRule.objects.all()) == [own]


def test_a_standard_page_can_ask_search_engines_to_skip_it(client: Client) -> None:
    from wagtail.models import Site

    from apps.cms.services import seed_site
    from apps.cms.tests.factories import StandardPageFactory
    from apps.seo.models import SeoSettings

    seed_site()
    StandardPageFactory.create(title="Hidden demo", slug="hidden-demo", noindex=True)
    StandardPageFactory.create(title="Shown page", slug="shown-page")
    SeoSettings.objects.create(site=Site.objects.get(is_default_site=True), allow_indexing=True)
    with override_settings(FORCE_NOINDEX=False, DEMO_MODE=False):
        assert 'name="robots" content="noindex"' in client.get("/hidden-demo/").content.decode()
        assert 'name="robots"' not in client.get("/shown-page/").content.decode()
