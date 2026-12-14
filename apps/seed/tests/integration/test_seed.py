"""ARC.10: `manage.py seed` builds the demo data set through the services, is idempotent and
reproducible, and `--reset` takes out the seed's data and nothing else.

Done when: reproducible `make seed`, used by the tests (the `demo_seed` fixture).
"""

from decimal import Decimal

import pytest
from django.test import Client
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Product, Variant
from apps.cms.models import StandardPage
from apps.core.changeset import ChangeSet
from apps.core.i18n import configured_languages, primary_language
from apps.core.models import AuditLog
from apps.payments.models import ConnectedAccount
from apps.seed import data, demo_home
from apps.seed.services import (
    TEST_CONTEXT,
    reset,
    seed,
    seed_vendors,
)
from apps.seed.tests.counts import counts
from apps.shipping.models import ShippingMethod, ShippingZone, SpecialAreaTreatment
from apps.tax.services import current_tax_profile
from apps.vendors import engine as vendors_engine
from apps.vendors import services as vendors_services
from apps.vendors.models import CommissionRule, ContractAcceptance, Vendor
from tests.i18n import language_prefix, localized, other_language, third_language

pytestmark = pytest.mark.django_db

if len(configured_languages()) < 3:  # I18N.15 part 3: these cases name three languages
    pytest.skip("needs three configured languages", allow_module_level=True)


def test_the_seed_builds_active_vendors_with_every_regime(demo_seed: ChangeSet) -> None:
    vendors = seed_vendors()
    assert [v.display_name for v in vendors] == [s.display_name for s in data.VENDORS]
    for vendor, spec in zip(vendors, data.VENDORS, strict=True):
        assert vendor.status == Vendor.Status.ACTIVE
        assert vendor.fiscal_regime == spec.fiscal_regime
        profile = current_tax_profile(vendor)
        assert (profile.regime, profile.exempt_reason) == (spec.vat_regime, spec.exempt_reason)
        assert profile.exempt_country == spec.exempt_country  # TAX.13
        profile.full_clean()
        assert ContractAcceptance.objects.filter(vendor=vendor).count() == 1
        assert {t.language for t in vendor.translations.all()} == {
            primary_language(),
            other_language(),
        }
        assert (
            vendors_engine.dac7_missing(
                vendor.legal_identity(), vendors_engine.SEEDED_NO_TIN_COUNTRIES
            )
            == ()
        )  # VEN.23
    rf20 = vendors[-1]
    assert rf20.fiscal_regime == "RF20"
    assert rf20.cross_border_franchise_number.endswith("EX")


def test_seed_accounts_cannot_log_in(demo_seed: ChangeSet) -> None:
    users = User.objects.filter(email__endswith="@example.org")
    assert users.count() == len(data.VENDORS) + 1  # the owners and the seed operator
    for user in users:
        assert not user.has_usable_password()
    operator = User.objects.get(email=data.OPERATOR_EMAIL)
    assert not operator.is_active


def test_the_seed_operator_holds_the_platform_staff_permission(demo_seed: ChangeSet) -> None:
    """CORE.8: platform staff is a permission; `is_staff` alone sees no vendor's data."""
    operator = User.objects.get(email=data.OPERATOR_EMAIL)
    assert operator.user_permissions.filter(codename="view_all_vendors").exists()


def test_the_seed_builds_a_published_bilingual_catalog(demo_seed: ChangeSet) -> None:
    products = Product.objects.filter(vendor__in=seed_vendors())
    assert products.count() == sum(len(items) for items in data.PRODUCTS.values())
    assert set(products.values_list("status", flat=True)) == {Product.Status.PUBLISHED}
    for product in products.prefetch_related("translations"):
        assert product.category is not None
        assert product.terms.exists()
        assert product.price_net is not None
        assert isinstance(product.price_net, Decimal)
        assert product.price_net > 0
        texts = {t.language: t for t in product.translations.all()}
        assert set(texts) == {primary_language(), other_language()}
        assert {t.status for t in texts.values()} == {"published"}
        assert all(t.slug for t in texts.values())
    assert Variant.objects.filter(product__in=products).count() > 20


def test_the_seed_configures_shipping_with_island_surcharges(demo_seed: ChangeSet) -> None:
    for vendor in seed_vendors():
        assert ShippingZone.objects.filter(vendor=vendor).count() == 2
        assert ShippingMethod.objects.filter(vendor=vendor).count() == 3
    sicily = SpecialAreaTreatment.objects.filter(
        area__code="it-sicily", method__vendor__slug=data.VENDORS[0].slug
    )
    assert sicily.exists()
    assert {t.mode for t in sicily} == {"surcharge"}


def test_most_demo_vendors_sell_online_and_one_stays_on_request(demo_seed: ChangeSet) -> None:
    """Owner decision 2026-11-13: demo vendors get test payout accounts (`acct_demo_<n>`, never
    sent to the provider), except one, so STAGE shows both the cart and the on-request case."""
    modes = {v.slug: vendors_services.vendor_sales_mode(v) for v in seed_vendors()}
    selling = [slug for slug, mode in modes.items() if mode == vendors_engine.BUY]
    on_request = [slug for slug, mode in modes.items() if mode == vendors_engine.ON_REQUEST]
    assert len(selling) > len(modes) // 2
    assert on_request == [spec.slug for spec in data.VENDORS if not spec.payout_account]
    assert len(on_request) >= 1
    refs = list(ConnectedAccount.objects.values_list("account_ref", flat=True))
    assert len(refs) == len(selling)
    assert all(ref.startswith("acct_demo_") for ref in refs)
    assert set(ConnectedAccount.objects.values_list("status", flat=True)) == {"active"}


def test_a_second_run_changes_nothing(demo_seed: ChangeSet) -> None:
    assert not demo_seed.is_empty
    before = counts()

    again = seed(ctx=TEST_CONTEXT)

    assert again.is_empty
    assert counts() == before


def _shop_slug(language: str) -> str:
    return data.SHOP.slug.get(language) or data.SHOP.slug["en"]


def _shop_heading(language: str) -> str:
    """The demo shop page's hero heading, as the seed writes it (THM.23)."""
    return demo_home.pick(demo_home.HERO["heading"], language)


STOREFRONT = (
    ("/", data.LANDING_HERO[0]),  # CMS.19: English example content in every language
    (f"{language_prefix(other_language())}/", data.LANDING_HERO[0]),
    (f"{language_prefix(third_language())}/", data.LANDING_HERO[0]),
    (f"/{_shop_slug(primary_language())}/", _shop_heading(primary_language())),
    (
        f"{language_prefix(other_language())}/{_shop_slug(other_language())}/",
        _shop_heading(other_language()),
    ),
    (localized("/product-category/demo-home-kitchen/"), "Stoneware dinner plate"),
    (
        localized("/product-category/demo-casa-e-cucina/", other_language()),
        "Piatto piano in gres",
    ),
    ("/material/wool/", "Merino crew-neck jumper"),
    (f"{language_prefix(other_language())}/materiale/lana/", "Maglione girocollo in merino"),
    (localized("/brand/demo-brand-gamma/"), "Essays on slow making"),
    (localized("/shop/vendor-d-outdoor/"), "Steel camp lantern"),
    (
        localized("/shop/vendor-e-studio/", other_language()),
        "Lampada da tavolo in ceramica",
    ),
    ("/demo-how-it-works/", "How it works (demo)"),
    (f"{language_prefix(other_language())}/demo-come-funziona/", "Come funziona (demo)"),
    ("/demo-showcase/", "Showcase (demo)"),
    (f"{language_prefix(other_language())}/demo-vetrina/", "Vetrina (demo)"),
    ("/demo-terms-of-sale/", "DEMO PLACEHOLDER"),
    (f"{language_prefix(other_language())}/demo-condizioni-di-vendita/", "SEGNAPOSTO"),
    ("/events/", "Makers fair (demo)"),
    (
        f"{language_prefix(other_language())}/events/demo-fiera-artigiani/",
        "Fiera degli artigiani (demo)",
    ),
)


def test_the_storefront_pages_show_the_seed(demo_seed: ChangeSet, client: Client) -> None:
    for path, text in STOREFRONT:
        response = client.get(path)
        assert response.status_code == 200, path
        assert text in response.content.decode(), path


def test_the_showcase_page_places_every_motion_block(demo_seed: ChangeSet, client: Client) -> None:
    """THM.14: STAGE shows one of each block an editor can place."""
    from django.test.utils import override_settings

    with override_settings(MPMV_THEME_DEFAULT="ride"):
        html = client.get("/demo-showcase/").content.decode()
    assert html.count('aria-roledescription="carousel"') == 3  # hero slider, strip, gallery
    for marker in (
        "ride-section-title",
        "data-counter=",
        "<progress",
        'data-consent="marketing"',
        "ride-gallery__thumbs",
    ):
        assert marker in html, marker
    assert html.count("<h1") == 1


def test_the_seed_opens_ordering_with_the_spec_default_commission_rule(
    demo_seed: ChangeSet,
) -> None:
    """VEN.2 / ORD.5: a demo checkout can place orders, at spec 04's example rule."""
    rule = CommissionRule.objects.get(vendor__isnull=True, plan__isnull=True)
    assert (rule.percent, rule.base) == (Decimal("20.00"), vendors_engine.NET_GOODS)
    assert (rule.fee_percent, rule.fee_fixed) == (Decimal("4.00"), Decimal("2.00"))
    assert rule.fee_base == vendors_engine.GROSS_PAID
    assert rule.valid_to is None
    assert AuditLog.objects.filter(action=vendors_services.COMMISSION_RULE_ADDED).count() == 1
    for vendor in seed_vendors():
        assert vendors_services.commission_rule_for(vendor, at=timezone.now()) == rule

    seed(ctx=TEST_CONTEXT)
    reset(ctx=TEST_CONTEXT)
    seed(ctx=TEST_CONTEXT)

    assert CommissionRule.objects.count() == 1  # idempotent, and a reset keeps it


def test_the_showcase_page_is_noindex_by_itself_and_frames_only_the_video_origins(
    demo_seed: ChangeSet, client: Client
) -> None:
    """THM.14: the demo page asks search engines to skip it whatever the environment floor says
    (the sitemaps and llms.txt skip a page with its own noindex), and its response allows the two
    no-tracking video origins in `frame-src`, which no other page does."""
    from django.test.utils import override_settings
    from wagtail.models import Site

    from apps.seo.models import SeoSettings

    pages = StandardPage.objects.filter(slug__in=["demo-showcase", "demo-vetrina"])
    assert pages.count() == 2
    assert all(page.noindex for page in pages)
    assert not StandardPage.objects.filter(noindex=True).exclude(pk__in=pages).exists()
    SeoSettings.objects.create(site=Site.objects.get(is_default_site=True), allow_indexing=True)
    with override_settings(FORCE_NOINDEX=False, DEMO_MODE=False):
        for path in ("/demo-showcase/", f"{language_prefix(other_language())}/demo-vetrina/"):
            response = client.get(path)
            assert 'name="robots" content="noindex"' in response.content.decode(), path
            assert "https://www.youtube-nocookie.com" in response["Content-Security-Policy"]
        other = client.get("/demo-how-it-works/")
        assert 'name="robots"' not in other.content.decode()
        assert "youtube-nocookie" not in other["Content-Security-Policy"]


def test_the_seeded_vendor_texts_are_audited(demo_seed: ChangeSet) -> None:
    """VEN.39: every seeded vendor text row has its `vendor.profile_changed` entry."""
    from apps.core.models import AuditLog
    from apps.vendors.models import VendorTranslation

    keys = {f"{row.vendor.public_id}/{row.language}" for row in VendorTranslation.objects.all()}
    found = AuditLog.objects.filter(action="vendor.profile_changed")
    audited = set(found.values_list("target_key", flat=True))
    assert keys
    assert keys == audited
