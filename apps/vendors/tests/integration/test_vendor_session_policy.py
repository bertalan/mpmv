"""CORE.26 slice 1: the per-vendor session policy, tighten only (spec 02, Trial, audit and vendor
policy; owner decision D-32 addition).

Done when (slice 1): a vendor loosening below the floor or relaxing the floor list is refused;
tightening applies; the AuditLog holds the diff; changing a platform default reaches a vendor that
has no override and not one that overrode it. Later slices: the passkey gate, the Manager shop
page, the platform vendor view, enforcement on existing sessions.
"""

import datetime as dt

import pytest
from django.core.exceptions import ValidationError

from apps.core import session_policy as sp
from apps.core.audit import AuditContext
from apps.core.models import AuditLog, PlatformOperator
from apps.core.tests.factories import PlatformOperatorFactory
from apps.vendors.models import VendorSessionPolicy
from apps.vendors.services import (
    SESSION_POLICY_CHANGED,
    effective_session_policy,
    set_vendor_session_policy,
)
from apps.vendors.tests.factories import VendorFactory, VendorSessionPolicyFactory

pytestmark = pytest.mark.django_db

OWNER = AuditContext(actor_label="vendor_owner:test", source=AuditLog.Source.ADMIN)


@pytest.fixture
def operator() -> PlatformOperator:
    return PlatformOperatorFactory.create(
        open_ended=True, valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC)
    )


def _set_platform(operator: PlatformOperator, policy: dict[str, object]) -> None:
    # Operator rows are never edited in place; the queryset update stands for a new version.
    PlatformOperator.objects.filter(pk=operator.pk).update(session_policy=policy)


def test_a_vendor_with_no_override_follows_the_platform(operator: PlatformOperator) -> None:
    vendor = VendorFactory.create()
    assert effective_session_policy(vendor) == sp.DEFAULT_POLICY


def test_tightening_applies_and_is_audited_with_the_diff(operator: PlatformOperator) -> None:
    vendor = VendorFactory.create()
    raw = {"idle_minutes": 5, "actions": {"export": "critical"}}
    set_vendor_session_policy(vendor, raw, ctx=OWNER)
    policy = effective_session_policy(vendor)
    assert policy.idle_minutes == 5
    assert policy.group_of("export") == sp.GROUP_CRITICAL
    entry = AuditLog.objects.get(action=SESSION_POLICY_CHANGED)
    assert entry.before is not None
    assert entry.after is not None
    assert entry.target_key == str(vendor.public_id)
    assert entry.before["policy"] == {}
    assert entry.after["policy"] == raw
    assert entry.actor_label == "vendor_owner:test"


def test_a_second_change_records_the_previous_policy_as_before(operator: PlatformOperator) -> None:
    vendor = VendorFactory.create()
    set_vendor_session_policy(vendor, {"idle_minutes": 5}, ctx=OWNER)
    set_vendor_session_policy(vendor, {"idle_minutes": 3}, ctx=OWNER)
    last = AuditLog.objects.filter(action=SESSION_POLICY_CHANGED).order_by("-id").first()
    assert last is not None
    assert last.before is not None
    assert last.after is not None
    assert last.before["policy"] == {"idle_minutes": 5}
    assert last.after["policy"] == {"idle_minutes": 3}


@pytest.mark.parametrize(
    "raw",
    [
        {"idle_minutes": 16},
        {"cap_minutes": 121},
        {"actions": {"export": "everyday"}},
        {"actions": {"payout_details": "sensitive"}},
        {"actions": {"owner_role_grant": "everyday"}},
        {"actions": {"mfa_disable": "sensitive"}},
    ],
)
def test_loosening_and_relaxing_the_floor_are_refused(
    operator: PlatformOperator, raw: dict[str, object]
) -> None:
    vendor = VendorFactory.create()
    set_vendor_session_policy(vendor, {"idle_minutes": 5}, ctx=OWNER)
    with pytest.raises(ValidationError):
        set_vendor_session_policy(vendor, raw, ctx=OWNER)
    assert VendorSessionPolicy.objects.get(vendor=vendor).policy == {"idle_minutes": 5}
    assert AuditLog.objects.filter(action=SESSION_POLICY_CHANGED).count() == 1


def test_a_dry_run_changes_nothing(operator: PlatformOperator) -> None:
    vendor = VendorFactory.create()
    changes = set_vendor_session_policy(vendor, {"idle_minutes": 5}, ctx=OWNER, dry_run=True)
    assert not changes.is_empty
    assert not VendorSessionPolicy.objects.exists()
    assert not AuditLog.objects.filter(action=SESSION_POLICY_CHANGED).exists()


def test_saving_the_platform_equal_values_is_a_no_op(operator: PlatformOperator) -> None:
    vendor = VendorFactory.create()
    changes = set_vendor_session_policy(vendor, {"idle_minutes": 15}, ctx=OWNER)
    assert changes.is_empty
    assert not AuditLog.objects.filter(action=SESSION_POLICY_CHANGED).exists()


def test_a_platform_change_reaches_a_vendor_with_no_override_only(
    operator: PlatformOperator,
) -> None:
    plain, tight = VendorFactory.create(), VendorFactory.create()
    set_vendor_session_policy(tight, {"idle_minutes": 10}, ctx=OWNER)
    _set_platform(operator, {"idle_minutes": 6})
    assert effective_session_policy(plain).idle_minutes == 6
    assert effective_session_policy(tight).idle_minutes == 6  # the stricter of the two
    _set_platform(operator, {"idle_minutes": 30, "cap_minutes": 240})
    assert effective_session_policy(plain).idle_minutes == 30  # follows the platform
    assert effective_session_policy(tight).idle_minutes == 10  # kept its own tightening


def test_an_unreadable_platform_policy_refuses_a_change(operator: PlatformOperator) -> None:
    _set_platform(operator, {"bogus": 1})
    with pytest.raises(ValidationError):
        set_vendor_session_policy(VendorFactory.create(), {"idle_minutes": 5}, ctx=OWNER)


def test_another_vendor_is_not_affected(operator: PlatformOperator) -> None:
    one, other = VendorFactory.create(), VendorFactory.create()
    set_vendor_session_policy(one, {"actions": {"export": "critical"}}, ctx=OWNER)
    assert effective_session_policy(other).group_of("export") == sp.GROUP_SENSITIVE


def test_a_row_written_directly_cannot_loosen_the_platform(operator: PlatformOperator) -> None:
    # No database constraint on the JSON mapping: `effective()` re-applies the stricter value.
    tight = VendorSessionPolicyFactory.create()
    assert effective_session_policy(tight.vendor).idle_minutes == 5
    assert effective_session_policy(tight.vendor).group_of("export") == sp.GROUP_CRITICAL
    loose = VendorSessionPolicyFactory.create(
        policy={"idle_minutes": 600, "actions": {"export": "everyday"}}
    )
    policy = effective_session_policy(loose.vendor)
    assert policy.idle_minutes == sp.DEFAULT_POLICY.idle_minutes
    assert policy.group_of("export") == sp.DEFAULT_POLICY.group_of("export")
