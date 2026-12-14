"""ARC.38: a configured language with no demo text is a marked placeholder copy.

The demo texts exist in English and Italian (a few fields in more languages). When the primary
language has none (`MPMV_LANGUAGES=de,it`, run by hand), the seed stores the English text with a
visible `[DE] ` marker, never an unmarked copy that could pass for a translation. Slugs are keys
and stay unmarked. A primary language that has demo text is not marked. The module checks
whichever case the configured languages give, so it runs under any `MPMV_LANGUAGES`.
"""

import pytest
from django.apps import apps
from wagtail.models import Locale

from apps.cms.models import StandardPage
from apps.core.changeset import ChangeSet
from apps.core.i18n import primary_language
from apps.seed import data
from apps.seed.services import _text, placeholder_marker

pytestmark = pytest.mark.django_db

PRODUCT_TRANSLATION = "catalog.ProductTranslation"


def test_the_marker_names_the_language() -> None:
    assert placeholder_marker("de") == "[DE] "
    assert _text({"en": "Shop"}, "de") == "[DE] Shop"
    assert _text({"en": "Shop", "de": "Laden"}, "de") == "Laden"


def test_a_language_without_demo_text_is_marked_and_one_with_text_is_not(
    demo_seed: ChangeSet,
) -> None:
    primary = primary_language()
    item = next(item for items in data.PRODUCTS.values() for item in items)
    has_text = primary in item.title
    expected = item.title[primary] if has_text else placeholder_marker(primary) + item.title["en"]
    titles = apps.get_model(PRODUCT_TRANSLATION).objects.filter(language=primary)
    assert titles.filter(title=expected).exists()
    marked = titles.filter(title__startswith=placeholder_marker(primary)).exists()
    assert marked is not has_text
    pages = StandardPage.objects.filter(locale=Locale.get_default())
    assert pages.filter(title__startswith=placeholder_marker(primary)).exists() is not (
        primary in data.SHOP.title
    )


def test_a_slug_never_carries_the_marker(demo_seed: ChangeSet) -> None:
    assert not apps.get_model(PRODUCT_TRANSLATION).objects.filter(slug__contains="[").exists()
    assert not StandardPage.objects.filter(slug__contains="[").exists()
