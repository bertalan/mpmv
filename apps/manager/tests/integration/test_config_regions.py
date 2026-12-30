"""ARC.24 part 4: the "Countries and languages" page of Configuration and tax, read only.

Languages come from the server environment (`MPMV_LANGUAGES`) and are changed by the
`change_languages` command; there is no selling-country model. So the page shows what is in
force and writes nothing: the configuration role and the platform owner read it, every other
role gets 404 and a POST is refused.
"""

import datetime as dt
from typing import Any

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.core.models import AuditLog, PlatformOperator, SiteLanguages
from apps.core.tests.factories import PlatformOperatorFactory
from apps.seo.models import FeedPair
from apps.seo.tests.factories import FeedPairFactory
from apps.vendors.tests.factories import VendorMemberFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("english_interface")]

REGIONS = "manager:platform:config_regions"
OVERVIEW = "manager:platform:config"


def login(role: str) -> Client:
    client = Client()
    verified_login(client, UserFactory.create(platform_role=role))
    return client


@pytest.fixture
def operator() -> PlatformOperator:
    return PlatformOperatorFactory.create(open_ended=True)


@pytest.mark.parametrize("role", ["config", "owner"])
def test_the_page_lists_the_configured_languages_with_the_primary_first(
    role: str, operator: PlatformOperator
) -> None:
    body = login(role).get(reverse(REGIONS)).text
    codes = [str(code) for code, _name in settings.LANGUAGES]
    for code in codes:
        assert f'data-language="{code}"' in body
    assert body.index(f'data-language="{codes[0]}"') == body.index('data-language="')  # first row
    assert f'data-language="{codes[0]}" data-primary' in body
    assert body.count("data-primary") == 1


def test_a_listed_language_without_the_review_mark_is_shown_as_gated(
    operator: PlatformOperator, monkeypatch: pytest.MonkeyPatch
) -> None:
    from apps.core import language_checks

    monkeypatch.setattr(language_checks, "_is_reviewed", lambda code: False)
    body = login("config").get(reverse(REGIONS)).text
    gated = [c for c, _n in settings.LANGUAGES if c not in language_checks.UNGATED_LANGUAGES]
    assert body.count("data-language-gated") == len(gated)


def test_a_language_missing_from_the_settings_is_shown_without_naming_a_direction(
    operator: PlatformOperator,
) -> None:
    SiteLanguages.objects.all().delete()
    SiteLanguages.objects.create(codes=["zz"])
    body = login("config").get(reverse(REGIONS)).text
    assert 'data-drift="other"' in body
    assert "If the language change command was run" in body


def test_languages_only_added_in_the_settings_need_no_command(operator: PlatformOperator) -> None:
    codes = [str(c) for c, _n in settings.LANGUAGES]
    SiteLanguages.objects.all().delete()
    SiteLanguages.objects.create(codes=codes[:1])
    body = login("config").get(reverse(REGIONS)).text
    if len(codes) > 1:
        assert 'data-drift="added"' in body
        assert "nothing to run" in body


def test_a_language_the_command_removed_is_never_called_a_pending_addition(
    operator: PlatformOperator,
) -> None:
    """After `change_languages --apply` removed a secondary language and before the setting
    follows, the settings are a superset with the same primary, but settings_conflict refuses
    the removed language: it is not applied at the next migration."""
    codes = [str(c) for c, _n in settings.LANGUAGES]
    SiteLanguages.objects.all().delete()
    SiteLanguages.objects.create(codes=codes[:-1], removed=[codes[-1]])
    body = login("config").get(reverse(REGIONS)).text
    assert 'data-drift="other"' in body
    assert "nothing to run" not in body


def test_the_order_of_the_secondary_languages_is_not_a_difference(
    operator: PlatformOperator,
) -> None:
    codes = [str(c) for c, _n in settings.LANGUAGES]
    SiteLanguages.objects.all().delete()
    SiteLanguages.objects.create(codes=[codes[0], *reversed(codes[1:])])
    assert "data-languages-differ" not in login("config").get(reverse(REGIONS)).text


def test_a_different_primary_language_is_a_difference(operator: PlatformOperator) -> None:
    codes = [str(c) for c, _n in settings.LANGUAGES]
    SiteLanguages.objects.all().delete()
    SiteLanguages.objects.create(codes=[*codes[1:], codes[0]])
    assert 'data-drift="other"' in login("config").get(reverse(REGIONS)).text


def test_a_version_that_starts_later_is_not_shown_as_in_force() -> None:
    PlatformOperatorFactory.create(
        country="DE",
        allowed_vendor_countries=["AT"],
        valid_from=timezone.now() - dt.timedelta(days=10),
        valid_to=timezone.now() + dt.timedelta(days=30),
    )
    PlatformOperatorFactory.create(
        country="FR",
        allowed_vendor_countries=["BE"],
        valid_from=timezone.now() + dt.timedelta(days=30),
        open_ended=True,
    )
    body = login("config").get(reverse(REGIONS)).text
    assert "Germany (DE)" in body
    assert "Austria (AT)" in body
    assert "France (FR)" not in body
    assert "Belgium (BE)" not in body
    assert "data-config-fallback" not in body


def test_without_a_version_in_force_the_latest_is_shown_and_said_so() -> None:
    PlatformOperatorFactory.create(
        country="FR", valid_from=timezone.now() + dt.timedelta(days=30), open_ended=True
    )
    body = login("config").get(reverse(REGIONS)).text
    assert "France (FR)" in body
    assert "data-config-fallback" in body


def test_no_difference_warning_when_the_applied_set_matches(operator: PlatformOperator) -> None:
    SiteLanguages.objects.all().delete()
    SiteLanguages.objects.create(codes=[str(c) for c, _n in settings.LANGUAGES])
    assert "data-languages-differ" not in login("config").get(reverse(REGIONS)).text


def test_the_page_shows_the_operator_countries_and_the_owner_only_vendor_countries() -> None:
    PlatformOperatorFactory.create(
        open_ended=True, country="DE", dac7_authority_country="FR", allowed_vendor_countries=["AT"]
    )
    body = login("config").get(reverse(REGIONS)).text
    assert "Germany (DE)" in body
    assert "France (FR)" in body
    assert "Austria (AT)" in body
    assert "data-owner-only" in body, "the vendor countries are marked as the owner's"


def test_the_page_lists_the_current_feed_pairs_enabled_or_not(operator: PlatformOperator) -> None:
    FeedPairFactory.create(country="AT", language="de", enabled=True)
    FeedPairFactory.create(country="BE", language="fr", enabled=False)
    body = login("config").get(reverse(REGIONS)).text
    assert 'data-feed-pair="AT-de"' in body
    assert 'data-feed-pair="BE-fr"' in body
    assert body.count("data-feed-pair-enabled") == 1


def test_the_page_works_before_an_operator_exists() -> None:
    response = login("config").get(reverse(REGIONS))
    assert response.status_code == 200
    assert "data-language=" in response.text


def test_the_page_has_no_form_and_the_overview_links_to_it(operator: PlatformOperator) -> None:
    client = login("config")
    body = client.get(reverse(REGIONS)).text
    assert 'name="confirm"' not in body
    assert 'name="reason"' not in body
    assert reverse(REGIONS) in client.get(reverse(OVERVIEW)).text
    assert reverse(REGIONS) in login("owner").get(reverse(OVERVIEW)).text


@pytest.mark.parametrize("role", ["config", "owner"])
def test_a_post_writes_nothing(role: str, operator: PlatformOperator) -> None:
    client = login(role)  # the login itself is audited: count after it
    audits, languages = AuditLog.objects.count(), SiteLanguages.objects.count()
    pairs = FeedPair.objects.count()
    response = client.post(reverse(REGIONS), {"languages": "de", "confirm": "1"})
    assert response.status_code in (404, 405)
    assert AuditLog.objects.count() == audits
    assert SiteLanguages.objects.count() == languages
    assert FeedPair.objects.count() == pairs


@pytest.mark.parametrize("role", ["finance", "support", "catalog"])
def test_the_other_roles_get_404_on_get_and_post(role: str, operator: PlatformOperator) -> None:
    client = login(role)
    assert client.get(reverse(REGIONS)).status_code == 404
    assert client.post(reverse(REGIONS), {}).status_code == 404


def test_a_vendor_member_is_refused(operator: PlatformOperator) -> None:
    client: Any = Client()
    verified_login(client, VendorMemberFactory.create().user)
    assert client.get(reverse(REGIONS)).status_code == 403
