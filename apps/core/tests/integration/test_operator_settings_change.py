"""ARC.24: a staff change of some operator settings is a new, audited operator version.

`change_operator_settings` copies the latest version, applies the given fields and adds the
result as a new version from `valid_from` (never an edit in place). The allowed vendor countries
stay with their owner-only service (CMP.13); a start in the past needs a reason (Q-24).
"""

import datetime as dt

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.utils import timezone

from apps.core.audit import AuditContext
from apps.core.models import AuditLog, PlatformOperator
from apps.core.services import (
    OPERATOR_SETTINGS_CHANGED,
    NoPlatformOperator,
    change_operator_settings,
    overlapping_operators,
)
from apps.core.tests.factories import PlatformOperatorFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_id=1, actor_label="staff:config", source="admin", ip="127.0.0.1")


@pytest.fixture
def current() -> PlatformOperator:
    return PlatformOperatorFactory.create(
        legal_name="Old Name Ltd",
        support_email="help@example.com",
        valid_from=timezone.now() - dt.timedelta(days=30),
        open_ended=True,
    )


def later(minutes: int = 10) -> dt.datetime:
    return timezone.now() + dt.timedelta(minutes=minutes)


def test_dry_run_returns_the_diff_and_writes_nothing(current: PlatformOperator) -> None:
    changes = change_operator_settings(
        {"legal_name": "New Name Ltd"}, valid_from=later(), ctx=CTX, dry_run=True
    )
    assert PlatformOperator.objects.count() == 1
    assert not AuditLog.objects.filter(action=OPERATOR_SETTINGS_CHANGED).exists()
    created = next(c for c in changes.changes if c.op == "create")
    assert created.fields["legal_name"] == ("Old Name Ltd", "New Name Ltd")
    assert "vat_number" not in created.fields


def test_a_change_is_a_new_version_and_the_old_one_is_closed(current: PlatformOperator) -> None:
    start = later()
    change_operator_settings({"legal_name": "New Name Ltd"}, valid_from=start, ctx=CTX)
    current.refresh_from_db()
    new = PlatformOperator.objects.get(valid_from=start)
    assert current.legal_name == "Old Name Ltd", "the old version is never edited"
    assert current.valid_to == start
    assert new.legal_name == "New Name Ltd"
    assert new.vat_number == current.vat_number, "the other settings are carried over"
    assert new.support_email == "help@example.com"
    assert new.allowed_vendor_countries == current.allowed_vendor_countries
    entry = AuditLog.objects.get(action=OPERATOR_SETTINGS_CHANGED, target_key=str(new.public_id))
    assert entry.before is not None
    assert entry.before["legal_name"] == "Old Name Ltd"
    assert entry.after is not None
    assert entry.after["legal_name"] == "New Name Ltd"


def test_the_same_values_again_change_nothing(current: PlatformOperator) -> None:
    changes = change_operator_settings({"legal_name": "Old Name Ltd"}, valid_from=later(), ctx=CTX)
    assert changes.is_empty
    assert PlatformOperator.objects.count() == 1


@pytest.mark.parametrize("name", ["allowed_vendor_countries", "valid_to", "public_id", "nope"])
def test_fields_outside_the_versioned_settings_are_refused(
    current: PlatformOperator, name: str
) -> None:
    with pytest.raises(ValidationError) as error:
        change_operator_settings({name: ["IT"]}, valid_from=later(), ctx=CTX)
    assert name in error.value.message_dict
    assert PlatformOperator.objects.count() == 1


def test_invalid_values_are_refused_before_writing(current: PlatformOperator) -> None:
    with pytest.raises(ValidationError) as error:
        change_operator_settings({"support_email": "not an email"}, valid_from=later(), ctx=CTX)
    assert "support_email" in error.value.message_dict
    assert PlatformOperator.objects.count() == 1


def test_a_start_in_the_past_needs_a_reason_that_is_audited(current: PlatformOperator) -> None:
    past = timezone.now() - dt.timedelta(days=2)
    with pytest.raises(ValidationError) as error:
        change_operator_settings({"legal_name": "New Name Ltd"}, valid_from=past, ctx=CTX)
    assert "reason" in error.value.message_dict
    change_operator_settings(
        {"legal_name": "New Name Ltd"}, valid_from=past, reason="Registry fix", ctx=CTX
    )
    new = PlatformOperator.objects.get(valid_from=past)
    entry = AuditLog.objects.get(action=OPERATOR_SETTINGS_CHANGED, target_key=str(new.public_id))
    assert entry.after is not None
    assert entry.after["reason"] == "Registry fix"


def test_a_start_before_the_latest_version_is_refused(current: PlatformOperator) -> None:
    with pytest.raises(ValidationError) as error:
        change_operator_settings(
            {"legal_name": "New Name Ltd"},
            valid_from=current.valid_from - dt.timedelta(days=1),
            reason="Too early",
            ctx=CTX,
        )
    assert "valid_from" in error.value.message_dict


def test_without_an_operator_there_is_nothing_to_change() -> None:
    with pytest.raises(NoPlatformOperator):
        change_operator_settings({"legal_name": "New Name Ltd"}, valid_from=later(), ctx=CTX)


def allow_overlapping_versions() -> None:
    """The database refuses overlapping periods; drop that guard for this test only (rolled back
    with the test transaction) to stand for a broken history."""
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")  # run the fixture's deferred checks
        cursor.execute(
            "ALTER TABLE core_platformoperator DROP CONSTRAINT core_platformoperator_no_overlap"
        )


def test_overlapping_operators_is_empty_for_a_sound_history(current: PlatformOperator) -> None:
    assert overlapping_operators() == []


def test_overlapping_operators_lists_every_version_in_force_at_once(
    current: PlatformOperator,
) -> None:
    allow_overlapping_versions()
    second = PlatformOperatorFactory.create(
        valid_from=timezone.now() - dt.timedelta(days=1), open_ended=True
    )
    assert overlapping_operators() == [current, second]
    assert overlapping_operators(timezone.now() - dt.timedelta(days=10)) == []
