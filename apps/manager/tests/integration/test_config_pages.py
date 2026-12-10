"""ARC.24 slice 1: the "Configuration and tax" section of the Manager platform space.

The overview shows the operator version in force and the version history, read only. The
identity and contact group is the first editable one: form, dry-run preview (diff and start,
nothing written), confirmation behind the `operator_config` session level, then a new operator
version through `apps.core.services.change_operator_settings`, audited before and after.
"""

import datetime as dt
from typing import Any

import pytest
from django.db import connection
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts import levels
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.core.models import AuditLog, PlatformOperator
from apps.core.services import OPERATOR_SETTINGS_CHANGED
from apps.core.tests.factories import PlatformOperatorFactory
from apps.manager import config_views
from apps.vendors.tests.factories import VendorMemberFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("english_interface")]

OVERVIEW = "manager:platform:config"
IDENTITY = "manager:platform:config_identity"


def login(role: str, **kwargs: Any) -> Client:
    client = Client()
    verified_login(client, UserFactory.create(platform_role=role), **kwargs)
    return client


def stamp(delta: dt.timedelta) -> str:
    return (timezone.now() + delta).strftime("%Y-%m-%dT%H:%M")


def form(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "legal_name": "New Name Ltd",
        "support_email": "help@example.com",
        "compliance_email": "",
        "authority_contact_email": "authorities@example.com",
        "user_contact_url": "",
        "valid_from": stamp(dt.timedelta(hours=2)),
        "reason": "",
    }
    data.update(changes)
    return data


@pytest.fixture
def current() -> PlatformOperator:
    return PlatformOperatorFactory.create(
        legal_name="Old Name Ltd",
        vat_number="ATU12345678",
        support_email="help@example.com",
        authority_contact_email="authorities@example.com",
        valid_from=timezone.now() - dt.timedelta(days=30),
        open_ended=True,
    )


def audits() -> int:
    return AuditLog.objects.filter(action=OPERATOR_SETTINGS_CHANGED).count()


@pytest.mark.parametrize("role", ["config", "owner"])
def test_the_overview_shows_the_version_in_force_and_the_history(
    role: str, current: PlatformOperator
) -> None:
    client = login(role)
    body = client.get(reverse(OVERVIEW)).text
    assert "Old Name Ltd" in body
    assert "ATU12345678" in body, "the tax position is shown read only"
    assert "data-config-history" in body
    assert reverse("manager:platform:amendment_settings") in body
    menu = client.get(reverse("manager:platform:dashboard")).text
    assert reverse(OVERVIEW) in menu, "the section's menu entry opens the overview"


def test_the_overview_without_an_operator_says_so() -> None:
    response = login("config").get(reverse(OVERVIEW))
    assert response.status_code == 200
    assert "No operator version" in response.text


def test_the_overview_warns_about_overlapping_versions(current: PlatformOperator) -> None:
    with connection.cursor() as cursor:  # the database refuses overlaps: stand for a broken history
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")  # run the fixture's deferred checks
        cursor.execute(
            "ALTER TABLE core_platformoperator DROP CONSTRAINT core_platformoperator_no_overlap"
        )
    PlatformOperatorFactory.create(
        legal_name="Overlapping Ltd",
        valid_from=timezone.now() - dt.timedelta(days=1),
        open_ended=True,
    )
    body = login("config").get(reverse(OVERVIEW)).text
    assert "data-config-overlap" in body
    assert "More than one version is in force now" in body
    assert "No version is in force now" not in body
    assert body.count("<strong>Overlapping</strong>") == 2


def test_the_overview_has_no_overlap_warning_for_a_sound_history(
    current: PlatformOperator,
) -> None:
    body = login("config").get(reverse(OVERVIEW)).text
    assert "data-config-overlap" not in body
    assert "<strong>In force</strong>" in body


def test_only_the_configuration_role_gets_the_edit_link(current: PlatformOperator) -> None:
    assert reverse(IDENTITY) in login("config").get(reverse(OVERVIEW)).text
    assert reverse(IDENTITY) not in login("owner").get(reverse(OVERVIEW)).text


@pytest.mark.parametrize("role", ["finance", "support", "catalog"])
def test_the_other_roles_get_404_on_every_configuration_url(
    role: str, current: PlatformOperator
) -> None:
    client = login(role)
    for name in (OVERVIEW, IDENTITY):
        assert client.get(reverse(name)).status_code == 404
        assert client.post(reverse(name), {**form(), "confirm": "1"}).status_code == 404
    assert PlatformOperator.objects.count() == 1


def test_a_vendor_member_is_refused_on_every_configuration_url(current: PlatformOperator) -> None:
    """The platform space gate answers a vendor member with its explanatory 403 page before any
    section check (CORE.17 owner decision 2026-11-10); the row-level 404 is for platform roles."""
    client = Client()
    verified_login(client, VendorMemberFactory.create().user)
    for name in (OVERVIEW, IDENTITY):
        assert client.get(reverse(name)).status_code == 403
        assert client.post(reverse(name), {**form(), "confirm": "1"}).status_code == 403
    assert PlatformOperator.objects.count() == 1


def test_the_owner_reads_but_cannot_open_or_post_the_form(current: PlatformOperator) -> None:
    client = login("owner")
    assert client.get(reverse(IDENTITY)).status_code == 404
    assert client.post(reverse(IDENTITY), {**form(), "confirm": "1"}).status_code == 404
    assert PlatformOperator.objects.count() == 1


def test_the_form_is_prefilled_from_the_latest_version(current: PlatformOperator) -> None:
    body = login("config").get(reverse(IDENTITY)).text
    assert 'value="Old Name Ltd"' in body
    assert 'name="vat_number"' not in body, "the tax position is not in this group"


def test_the_preview_shows_the_diff_and_writes_nothing(current: PlatformOperator) -> None:
    response = login("config").post(reverse(IDENTITY), form())
    assert response.status_code == 200
    body = response.text
    assert PlatformOperator.objects.count() == 1
    assert audits() == 0
    assert "data-config-diff" in body
    assert "Old Name Ltd" in body
    assert "New Name Ltd" in body
    assert "help@example.com" not in body.split("data-config-diff")[1].split("</table>")[0], (
        "an unchanged field is not in the diff"
    )
    assert 'name="confirm"' in body
    assert 'name="legal_name" value="New Name Ltd"' in body


def test_the_confirmation_without_the_session_level_is_refused(current: PlatformOperator) -> None:
    client = login("config", level=levels.NO_WINDOW)
    response = client.post(reverse(IDENTITY), {**form(), "confirm": "1"})
    assert response.status_code != 302
    assert PlatformOperator.objects.count() == 1
    assert audits() == 0
    handler: Any = config_views.IdentityContactView.post
    assert handler.session_action == "operator_config"


def test_the_confirmation_adds_a_version_audited_before_and_after(
    current: PlatformOperator,
) -> None:
    response = login("config").post(reverse(IDENTITY), {**form(), "confirm": "1"})
    assert response.status_code == 302
    assert response["Location"] == reverse(OVERVIEW)
    new = PlatformOperator.objects.exclude(pk=current.pk).get()
    current.refresh_from_db()
    assert current.legal_name == "Old Name Ltd"
    assert current.valid_to == new.valid_from
    assert new.legal_name == "New Name Ltd"
    assert new.vat_number == "ATU12345678"
    entry = AuditLog.objects.get(action=OPERATOR_SETTINGS_CHANGED, target_key=str(new.public_id))
    assert entry.before is not None
    assert entry.before["legal_name"] == "Old Name Ltd"
    assert entry.after is not None
    assert entry.after["legal_name"] == "New Name Ltd"
    assert entry.actor_id is not None


def test_nothing_changed_writes_nothing(current: PlatformOperator) -> None:
    client = login("config")
    response = client.post(reverse(IDENTITY), {**form(legal_name="Old Name Ltd"), "confirm": "1"})
    assert response.status_code == 302
    assert PlatformOperator.objects.count() == 1
    assert audits() == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"support_email": "not an email"},
        {"user_contact_url": "http://example.com/contact"},
        {"legal_name": ""},
    ],
)
def test_invalid_values_are_refused_with_field_errors(
    bad: dict[str, str], current: PlatformOperator
) -> None:
    client = login("config")
    for extra in ({}, {"confirm": "1"}):
        response = client.post(reverse(IDENTITY), {**form(**bad), **extra})
        assert response.status_code == 200
        assert "field--invalid" in response.text
    assert PlatformOperator.objects.count() == 1
    assert audits() == 0


def test_a_start_in_the_past_needs_a_reason(current: PlatformOperator) -> None:
    client = login("config")
    past = stamp(-dt.timedelta(days=2))
    refused = client.post(reverse(IDENTITY), {**form(valid_from=past), "confirm": "1"})
    assert refused.status_code == 200
    assert "field--invalid" in refused.text
    assert PlatformOperator.objects.count() == 1
    preview = client.post(reverse(IDENTITY), form(valid_from=past, reason="Registry fix"))
    assert "keep their snapshot" in preview.text, "the back-dating warning"
    done = client.post(
        reverse(IDENTITY), {**form(valid_from=past, reason="Registry fix"), "confirm": "1"}
    )
    assert done.status_code == 302
    assert PlatformOperator.objects.count() == 2


def test_the_italian_overview_shows_translated_values_and_country_names() -> None:
    PlatformOperatorFactory.create(
        country="IT",
        dac7_authority_country="IT",
        allowed_vendor_countries=["IT", "FR"],
        tax_regime=PlatformOperator.TaxRegime.SMALL_BUSINESS,
        commission_vat_mode=PlatformOperator.CommissionVatMode.NONE,
        valid_from=timezone.now() - dt.timedelta(days=30),
        open_ended=True,
    )
    client = Client()
    user = UserFactory.create(platform_role="config", preferred_language="it")
    verified_login(client, user)
    body = client.get(reverse(OVERVIEW)).text
    assert "Regime forfettario / piccole imprese (IVA non addebitata)" in body
    assert "Nessuna IVA su commissioni e competenze" in body
    assert "Small-business" not in body
    assert "Italia (IT)" in body
    assert "Italia (IT), Francia (FR)" in body
    assert "Modifica identità e contatti" in body
    assert "(Europe/Rome)" not in body, "the zone is named in the caption, not in each cell"
    assert "Europe/Rome" in body


def test_the_preview_names_the_zone_and_builds_its_sentence_without_a_double_period(
    current: PlatformOperator,
) -> None:
    client = login("config")
    past = stamp(-dt.timedelta(days=2))
    body = client.post(reverse(IDENTITY), form(valid_from=past, reason="Registry fix")).text
    start = body.split("data-config-start")[1].split("</dl>")[0]
    assert "(Europe/Rome)" in start
    assert "Registry fix" in start
    assert ".." not in start
    assert "Who runs the platform and how people" not in body.split("data-config-diff")[0], (
        "the group description lives on the form page, not between the warning and the diff"
    )
    assert "Who runs the platform and how people" in client.get(reverse(IDENTITY)).text


def test_a_stored_non_eu_vendor_country_is_warned_about(current: PlatformOperator) -> None:
    """CMP.18: legacy or hand-edited data stays visible, with a warning naming the countries."""
    client = login("config")
    assert "data-config-stray-countries" not in client.get(reverse(OVERVIEW)).text
    PlatformOperator.objects.filter(pk=current.pk).update(
        allowed_vendor_countries=["IT", "GB", "US"]
    )
    body = client.get(reverse(OVERVIEW)).text
    assert "data-config-stray-countries" in body
    warning = body.split("data-config-stray-countries")[1].split("</div>")[0]
    assert "GB" in warning
    assert "US" in warning
    assert "Ital" not in warning
    assert "not accepted" in warning
