"""CORE.26 guard: a shop-owner action must be tightenable by the vendor (or sit on the floor)."""

from apps.accounts.levels import SHOP_OWNER_ACTIONS
from apps.core import session_policy as sp
from apps.core import vendor_session_policy as vp


def test_every_shop_owner_action_is_tightenable_or_on_the_platform_floor() -> None:
    uncovered = SHOP_OWNER_ACTIONS - vp.VENDOR_ACTIONS - sp.FLOOR_CRITICAL_ACTIONS
    assert not uncovered, f"shop-owner actions a vendor cannot tighten: {sorted(uncovered)}"
