"""I18N.15: the `english_interface` fixture pins English as the primary language under any job.

The test database is migrated under the job's `MPMV_LANGUAGES` (the nightly job runs `it,de`), so
it holds the Wagtail locale of that primary language only. The header menu resolves
`Locale.get_active()`, which falls back to the locale of `LANGUAGE_CODE` and fails when it is
missing: every full page then answered 500 under `it,de` (/cart/, /checkout/review/). The
fixture adds the locale of the language it pins, as the first migration does for the primary one,
and drops the URL reverse tables built under the job's primary language.
"""

from typing import Any

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import translation
from wagtail.models import Locale


@pytest.mark.django_db
@pytest.mark.usefixtures("english_interface")
def test_the_pinned_primary_language_has_its_wagtail_locale(settings: Any) -> None:
    assert settings.LANGUAGE_CODE == "en"
    assert Locale.get_default().language_code == "en"
    assert Locale.get_active().language_code == "en"


@pytest.mark.django_db
@pytest.mark.usefixtures("english_interface")
def test_a_page_with_the_header_menu_renders_in_english(client: Client) -> None:
    response = client.get(reverse("orders:cart"))

    assert response.status_code == 200
    assert '<html lang="en"' in response.content.decode()


@pytest.mark.usefixtures("english_interface")
def test_a_test_with_the_db_fixture_and_no_marker_gets_the_locale_too(db: None) -> None:
    assert Locale.get_active().language_code == "en"


@pytest.mark.django_db
def test_a_url_reversed_before_the_pin_keeps_its_language_prefix_after_it(
    request: pytest.FixtureRequest,
) -> None:
    with translation.override("it"):
        reverse("orders:cart")  # builds the `it` table under the job's primary language

    request.getfixturevalue("english_interface")

    with translation.override("it"):
        assert reverse("orders:cart") == "/it/cart/"
