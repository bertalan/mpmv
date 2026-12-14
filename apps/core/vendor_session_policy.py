"""The vendor layer of the session policy (D-32, CORE.26). Pure functions, no ORM.

The platform policy (`session_policy.SessionPolicy`, from `PlatformOperator`) is the ceiling and
the floor of the vendor layer: a vendor may only tighten it for its shop-space actions, with
shorter passkey-window timers or an action moved to a stricter group. It never goes below the
platform, and the floor's per-action list (payout and bank details, the owner-role grant, MFA
disable and the rest of `FLOOR_CRITICAL_ACTIONS`) can never be relaxed. Same pattern as the
CORE.10 impersonation policy.

The stored override is sparse (every key optional)::

    {"idle_minutes": 5, "cap_minutes": 30, "single_seconds": 60,
     "actions": {"export": "critical", "content_edit": "sensitive"}}

`effective` is always the stricter of the platform and the override, so it stays tighten-only
even when the platform policy changes after the vendor chose: a later platform tightening
reaches the vendor, a later loosening never loosens an override, and a vendor with no override
follows the platform defaults. The session lifetimes (customer and staff) are platform-only.
"""

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from apps.core import session_policy as sp

# The shop-space actions a vendor may tighten (spec 02: exports, payout details, members and
# roles, API keys, bulk edits, the shop address change, plus the everyday shop work that carries
# its own action key).
VENDOR_ACTIONS: Final = frozenset(
    {
        "catalogue_edit",
        "orders_in_progress",
        "content_edit",
        "export",
        "role_grant",
        "api_key",
        "bulk_edit",
        "sales_terms_publish",
        "vendor_slug_change",
        "ai_provider_key",
    }
)
_GROUPS: Final = {
    "everyday": sp.GROUP_EVERYDAY,
    "sensitive": sp.GROUP_SENSITIVE,
    "critical": sp.GROUP_CRITICAL,
}
_TIMERS: Final = ("idle_minutes", "cap_minutes", "single_seconds")
_KEYS: Final = frozenset({*_TIMERS, "actions"})


class PolicyRefused(ValueError):
    """A vendor policy that is malformed or loosens the platform policy."""


@dataclass(frozen=True)
class VendorOverride:
    timers: Mapping[str, int]
    actions: Mapping[str, str]  # action -> "everyday" | "sensitive" | "critical"


def parse_override(raw: object) -> VendorOverride:
    """The override for a stored or submitted mapping; `PolicyRefused` if it is malformed."""
    if not isinstance(raw, Mapping):
        raise PolicyRefused("the vendor session policy must be a mapping")
    unknown = set(raw) - _KEYS
    if unknown:
        raise PolicyRefused(f"unknown vendor session policy keys: {sorted(unknown)}")
    timers: dict[str, int] = {}
    for key in _TIMERS:
        if key not in raw:
            continue
        value = raw[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise PolicyRefused(f"{key} must be a whole number of at least 1")
        timers[key] = value
    actions_raw = raw.get("actions", {})
    if not isinstance(actions_raw, Mapping):
        raise PolicyRefused("actions must map an action name to a group")
    actions: dict[str, str] = {}
    for action, group in actions_raw.items():
        if group not in _GROUPS:
            raise PolicyRefused(f"{action}: the group must be one of {list(_GROUPS)}")
        if action not in VENDOR_ACTIONS and action not in sp.FLOOR_CRITICAL_ACTIONS:
            raise PolicyRefused(f"{action} is not a shop-space action a vendor can set")
        actions[str(action)] = group
    return VendorOverride(timers=timers, actions=actions)


def check_tightens(platform: sp.SessionPolicy, override: VendorOverride) -> None:
    """Raise `PolicyRefused` unless every part of `override` is at least as strict as `platform`."""
    for key, value in override.timers.items():
        if value > getattr(platform, key):
            raise PolicyRefused(
                f"{key}: {value} is longer than the platform's {getattr(platform, key)}"
            )
    for action, group in override.actions.items():
        if action in sp.FLOOR_CRITICAL_ACTIONS:
            if group != "critical":
                raise PolicyRefused(f"{action} is on the platform floor and cannot be relaxed")
            continue
        if _GROUPS[group] < platform.group_of(action):
            raise PolicyRefused(f"{action}: cannot go below the platform's group")


def normalise(platform: sp.SessionPolicy, override: VendorOverride) -> dict[str, Any]:
    """The sparse mapping to store: entries equal to the platform's are dropped, so a vendor that
    changed nothing keeps following the platform (check `check_tightens` first)."""
    stored: dict[str, Any] = {
        key: value for key, value in override.timers.items() if value != getattr(platform, key)
    }
    actions = {
        action: group
        for action, group in override.actions.items()
        if _GROUPS[group] != platform.group_of(action)
    }
    if actions:
        stored["actions"] = actions
    return stored


def effective(platform: sp.SessionPolicy, override: VendorOverride) -> sp.SessionPolicy:
    """The stricter of the platform policy and `override`, for the vendor's shop-space actions."""
    if platform.fail_closed:
        return platform
    values: dict[str, Any] = {
        key: min(getattr(platform, key), override.timers.get(key, getattr(platform, key)))
        for key in _TIMERS
    }
    values["idle_minutes"] = min(values["idle_minutes"], values["cap_minutes"])
    lists = {
        "everyday": set(platform.everyday),
        "sensitive": set(platform.sensitive),
        "critical": set(platform.critical),
    }
    for action, group in override.actions.items():
        if _GROUPS[group] <= platform.group_of(action):
            continue  # never loosen
        for members in lists.values():
            members.discard(action)
        lists[group].add(action)
    return dataclasses.replace(
        platform,
        everyday=frozenset(lists["everyday"]),
        sensitive=frozenset(lists["sensitive"]),
        critical=frozenset(lists["critical"]),
        **values,
    )
