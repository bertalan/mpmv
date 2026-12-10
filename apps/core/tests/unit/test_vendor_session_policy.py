"""CORE.26 slice 1: the pure vendor layer of the session policy (tighten only, never below the
floor). The platform policy is the ceiling; the vendor override only moves toward stricter."""

import pytest

from apps.core import session_policy as sp
from apps.core import vendor_session_policy as vp

PLATFORM = sp.parse_policy({})


def test_a_vendor_can_tighten_its_shop_address_change() -> None:
    override = vp.parse_override({"actions": {"vendor_slug_change": "critical"}})
    vp.check_tightens(PLATFORM, override)
    assert vp.effective(PLATFORM, override).group_of("vendor_slug_change") == sp.GROUP_CRITICAL


def test_no_override_is_the_platform_policy() -> None:
    assert vp.effective(PLATFORM, vp.parse_override({})) == PLATFORM


def test_shorter_timers_apply() -> None:
    override = vp.parse_override({"idle_minutes": 5, "cap_minutes": 30, "single_seconds": 60})
    policy = vp.effective(PLATFORM, override)
    assert (policy.idle_minutes, policy.cap_minutes, policy.single_seconds) == (5, 30, 60)


def test_a_longer_timer_is_refused() -> None:
    with pytest.raises(vp.PolicyRefused, match="idle_minutes"):
        vp.check_tightens(PLATFORM, vp.parse_override({"idle_minutes": 16}))
    with pytest.raises(vp.PolicyRefused, match="cap_minutes"):
        vp.check_tightens(PLATFORM, vp.parse_override({"cap_minutes": 121}))
    with pytest.raises(vp.PolicyRefused, match="single_seconds"):
        vp.check_tightens(PLATFORM, vp.parse_override({"single_seconds": 121}))


def test_an_action_moves_to_a_stricter_group() -> None:
    override = vp.parse_override({"actions": {"content_edit": "sensitive", "export": "critical"}})
    vp.check_tightens(PLATFORM, override)
    policy = vp.effective(PLATFORM, override)
    assert policy.group_of("content_edit") == sp.GROUP_SENSITIVE
    assert policy.group_of("export") == sp.GROUP_CRITICAL
    assert policy.group_of("api_key") == sp.GROUP_SENSITIVE  # untouched


def test_an_action_cannot_move_below_the_platform_group() -> None:
    with pytest.raises(vp.PolicyRefused, match="export"):
        vp.check_tightens(PLATFORM, vp.parse_override({"actions": {"export": "everyday"}}))
    strict = sp.parse_policy({"actions": {"critical": ["export"]}})
    with pytest.raises(vp.PolicyRefused, match="export"):
        vp.check_tightens(strict, vp.parse_override({"actions": {"export": "sensitive"}}))


@pytest.mark.parametrize("action", sorted(sp.FLOOR_CRITICAL_ACTIONS))
def test_the_floor_list_cannot_be_relaxed(action: str) -> None:
    for group in ("everyday", "sensitive"):
        with pytest.raises(vp.PolicyRefused, match="floor"):
            vp.check_tightens(PLATFORM, vp.parse_override({"actions": {action: group}}))


def test_an_unknown_action_or_group_or_key_is_refused() -> None:
    with pytest.raises(vp.PolicyRefused):
        vp.parse_override({"actions": {"launch_missiles": "critical"}})
    with pytest.raises(vp.PolicyRefused):
        vp.parse_override({"actions": {"export": "free"}})
    with pytest.raises(vp.PolicyRefused):
        vp.parse_override({"customer_days": 1})
    with pytest.raises(vp.PolicyRefused):
        vp.parse_override({"idle_minutes": True})
    with pytest.raises(vp.PolicyRefused):
        vp.parse_override({"idle_minutes": 0})
    with pytest.raises(vp.PolicyRefused):
        vp.parse_override("nope")


def test_a_later_platform_tightening_still_wins_over_a_looser_stored_override() -> None:
    """The effective policy is always the stricter of the two, so it stays tighten-only even
    when the platform changes after the vendor chose."""
    override = vp.parse_override({"idle_minutes": 10, "actions": {"export": "sensitive"}})
    platform = sp.parse_policy({"idle_minutes": 3, "actions": {"critical": ["export"]}})
    policy = vp.effective(platform, override)
    assert policy.idle_minutes == 3
    assert policy.group_of("export") == sp.GROUP_CRITICAL


def test_a_later_platform_loosening_does_not_loosen_an_override() -> None:
    override = vp.parse_override({"idle_minutes": 5})
    platform = sp.parse_policy({"idle_minutes": 60, "cap_minutes": 240})
    assert vp.effective(platform, override).idle_minutes == 5


def test_idle_never_exceeds_the_cap() -> None:
    override = vp.parse_override({"cap_minutes": 10})
    policy = vp.effective(PLATFORM, override)
    assert (policy.idle_minutes, policy.cap_minutes) == (10, 10)


def test_a_failed_closed_platform_policy_stays_closed() -> None:
    policy = vp.effective(sp.FAIL_CLOSED_POLICY, vp.parse_override({"idle_minutes": 5}))
    assert policy.fail_closed
    assert policy.group_of("content_edit") == sp.GROUP_CRITICAL


def test_session_lifetimes_are_not_a_vendor_setting() -> None:
    policy = vp.effective(PLATFORM, vp.parse_override({"idle_minutes": 5}))
    assert policy.staff_idle_minutes == PLATFORM.staff_idle_minutes
    assert policy.customer_days == PLATFORM.customer_days


def test_normalised_override_drops_entries_equal_to_the_platform() -> None:
    override = vp.parse_override({"idle_minutes": 15, "actions": {"export": "sensitive"}})
    assert vp.normalise(PLATFORM, override) == {}
    kept = vp.parse_override({"idle_minutes": 5, "actions": {"export": "critical"}})
    assert vp.normalise(PLATFORM, kept) == {"idle_minutes": 5, "actions": {"export": "critical"}}
