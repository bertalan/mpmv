"""CMS.19: the demo home is a vendor-recruitment landing with English example content, and the
home of every other language is an untranslated alias that shows it without `hreflang`.

Languages come from `configured_languages()`: the module also runs with `MPMV_LANGUAGES=it,de`,
where the English text is the primary home's placeholder copy (ARC.38).
"""

import datetime as dt
import re
from decimal import Decimal

import pytest
from django.apps import apps
from django.core.cache import cache
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import number_format
from wagtail.models import Locale, Site

from apps.cms.models import HomePage, StandardPage
from apps.core.changeset import ChangeSet
from apps.core.i18n import primary_language
from apps.seed import data
from apps.seed.services import TEST_CONTEXT, seed
from apps.vendors.models import CommissionRule
from tests.i18n import language_prefix, other_language

pytestmark = pytest.mark.django_db

FEES_BLOCK = re.compile(r'<div class="block block-commission-terms">.*?</div>', re.DOTALL)


def fees_block(client: Client) -> str:
    """The rendered `commission_terms` block of the home, found by its CSS class (any language)."""
    match = FEES_BLOCK.search(client.get("/").content.decode())
    assert match, "no commission_terms block on the home"
    return match.group(0)


HREFLANG = re.compile(r'hreflang="([^"]+)"')
SECTIONS = (
    data.LANDING_HERO[0],
    "Why sell here",
    "How it works",
    "Fees",
    data.LANDING_QUOTES_HEADING,
    "Vendor A",
    data.LANDING_FAQ_HEADING,
    data.LANDING_CTA[0],
)


@pytest.fixture
def indexed(demo_seed: ChangeSet) -> None:
    """The site allows indexing: only then does a page print `hreflang` at all."""
    SeoSettings = apps.get_model("seo", "SeoSettings")
    SeoSettings.objects.update_or_create(
        site=Site.objects.get(is_default_site=True), defaults={"allow_indexing": True}
    )
    cache.clear()


def source_home() -> HomePage:
    home: HomePage = HomePage.objects.get(locale=Locale.get_default(), depth=2)
    return home


def test_another_language_shows_the_english_landing_without_its_hreflang(
    indexed: None, client: Client
) -> None:
    other = other_language()
    copy = HomePage.objects.get(locale__language_code=other, depth=2)
    assert copy.alias_of_id == source_home().pk

    html = client.get(f"{language_prefix(other)}/").content.decode()
    assert data.LANDING_HERO[0] in html
    assert other not in HREFLANG.findall(html)
    assert other not in HREFLANG.findall(client.get("/").content.decode())
    assert primary_language() in HREFLANG.findall(html)


def test_the_seed_builds_the_landing_from_existing_blocks(demo_seed: ChangeSet) -> None:
    kinds = [block.block_type for block in source_home().body]
    assert kinds == ["hero", *["paragraph"] * 3, "commission_terms", "strip", "faq", "cta", "cta"]


def test_the_home_shows_every_section_and_links_to_apply_and_the_shop(
    demo_seed: ChangeSet, client: Client
) -> None:
    html = client.get("/").content.decode()
    for text in SECTIONS:
        assert text in html, text
    assert f'{reverse("vendors:apply")}"' in html
    shop = StandardPage.objects.get(
        locale=Locale.get_default(),
        slug=data.SHOP.slug.get(primary_language()) or data.SHOP.slug["en"],
    )
    assert f'href="{shop.url}"' in html
    assert client.get(shop.url).status_code == 200


def test_the_home_prints_every_faq_question_every_testimonial_and_three_steps(
    demo_seed: ChangeSet, client: Client
) -> None:
    html = client.get("/").content.decode()
    for question, _answer in data.LANDING_FAQ:
        assert question in html, question
    for _quote, author, role in data.LANDING_QUOTES:
        for text in (author, role):
            assert text in html, text
    assert len(data.LANDING_QUOTES) == 3
    assert data.LANDING_STEPS.count("<li>") == 3
    steps = html.split("<h2>How it works</h2>", 1)[1].split("</ol>", 1)[0]
    assert steps.count("<li>") == 3


def test_the_fees_section_shows_the_seeded_default_rule_not_the_placeholder(
    demo_seed: ChangeSet, client: Client
) -> None:
    """The seed home uses the live `commission_terms` block (CMS.19): the demo default rule's
    figures come from the rule, none from the seed copy."""
    fees = fees_block(client)
    assert "block-commission-terms" in fees
    assert "Example fee, set by the operator" not in fees
    assert not re.search(r"\d", data.LANDING_FEES_HEADING)
    assert "<h2>" in fees, "the heading sits inside the same block as the terms"


def test_a_rule_change_between_two_requests_shows_on_the_seeded_home(
    demo_seed: ChangeSet, client: Client
) -> None:
    """No memo leaks across requests: the second visit shows the rule that replaced the first."""

    def fees() -> str:
        return fees_block(client)

    old = CommissionRule.objects.get(vendor__isnull=True, plan__isnull=True, valid_to__isnull=True)
    before = fees()
    now = timezone.now()
    CommissionRule.objects.filter(pk=old.pk).update(valid_to=now)
    CommissionRule.objects.create(
        percent=Decimal("17.00"),
        base=old.base,
        fee_percent=old.fee_percent,
        fee_fixed=old.fee_fixed,
        fee_base=old.fee_base,
        version=old.version + 1,
        valid_from=now,
        valid_to=None,
    )
    after = fees()
    assert after != before
    assert f">{number_format(Decimal('17'), decimal_pos=0, use_l10n=True)}% " in after


def test_the_fees_section_is_the_placeholder_once_no_default_rule_is_in_force(
    demo_seed: ChangeSet, client: Client
) -> None:
    """A rule is never deleted, only closed: closing it leaves no invented figure."""
    CommissionRule.objects.filter(vendor__isnull=True, plan__isnull=True).update(
        valid_to=timezone.now() - dt.timedelta(seconds=1)
    )
    fees = fees_block(client)
    assert "block-commission-terms" in fees
    assert not re.search(r"\d", re.sub(r"<[^>]*>", "", fees))


def test_the_seeded_home_is_canonical_to_itself(indexed: None, client: Client) -> None:
    html = client.get("/").content.decode()
    canonical = re.findall(r'<link rel="canonical" href="([^"]+)"', html)
    assert len(canonical) == 1
    assert canonical[0].endswith(source_home().url)


def test_a_second_run_changes_nothing(demo_seed: ChangeSet) -> None:
    before = [
        (page.pk, page.alias_of_id, page.body.get_prep_value())
        for page in HomePage.objects.order_by("pk")
    ]
    assert seed(ctx=TEST_CONTEXT).is_empty
    after = [
        (page.pk, page.alias_of_id, page.body.get_prep_value())
        for page in HomePage.objects.order_by("pk")
    ]
    assert after == before


def _no_ids(page: HomePage) -> list[dict[str, object]]:
    return [{k: v for k, v in b.items() if k != "id"} for b in page.body.get_prep_value()]


def _make_translated_home(demo_seed: ChangeSet) -> HomePage:
    """A home an editor translated: a real copy of the source, no longer an alias."""
    copy: HomePage = HomePage.objects.get(locale__language_code=other_language(), depth=2)
    copy.alias_of = None
    copy.save(update_fields=["alias_of"])
    return copy


def test_a_translated_home_with_an_edited_body_is_not_aliased_again(demo_seed: ChangeSet) -> None:
    copy = _make_translated_home(demo_seed)
    # Same hero and picture as the seed's, but the editor's own text after it.
    body = copy.body.get_prep_value()
    body[1] = {"type": "paragraph", "value": "Translated by the editor"}
    copy.body = body
    copy.save_revision().publish()
    edited = _no_ids(HomePage.objects.get(pk=copy.pk))

    seed(ctx=TEST_CONTEXT)

    again = HomePage.objects.get(pk=copy.pk)
    assert again.alias_of_id is None
    assert _no_ids(again) == edited


def test_a_translated_home_still_holding_the_seed_body_is_aliased(demo_seed: ChangeSet) -> None:
    copy = _make_translated_home(demo_seed)
    assert HomePage.objects.get(pk=copy.pk).alias_of_id is None

    seed(ctx=TEST_CONTEXT)

    assert HomePage.objects.get(pk=copy.pk).alias_of_id == source_home().pk
    assert seed(ctx=TEST_CONTEXT).is_empty


def test_a_pre_cms19_home_holding_the_shop_body_gets_the_landing(demo_seed: ChangeSet) -> None:
    """Before CMS.19 the home showed the shop content: an untouched one is replaced."""
    home = source_home()
    landing = [block.block_type for block in home.body]
    shop = StandardPage.objects.child_of(home).get(slug=data.SHOP.slug[primary_language()])
    home.body = shop.body.get_prep_value()
    home.save_revision().publish()
    assert [b.block_type for b in HomePage.objects.get(pk=home.pk).body] != landing

    seed(ctx=TEST_CONTEXT)

    assert [b.block_type for b in HomePage.objects.get(pk=home.pk).body] == landing
