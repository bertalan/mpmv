"""Platform staff roles and the role-permission matrix (CORE.18, spec 02 §Role-permission matrix).

The single source of truth, as data, with no ORM: the groups and permissions of every platform
role, the incompatible role pairs and the matrix of platform sections by role. The menu, the
section checks, the data migration that seeds the groups, the drift system check, the generated
`docs/dev/platform-roles.md` and the parametric test of every cell all read it.

Section checks ask whether the actor is a member of a role the cell allows (`allows`); they never
call `has_perm`, which is true for every active superuser. The technical superuser is a
break-glass account: it appears only in the two break-glass rows and holds no role by itself.

Sync rule (CORE.27): the groups in the database come only from data migrations
(`apps/manager/migrations`, through `role_groups.sync_role_groups`). Every change to this file that
alters a group name or a role's permissions therefore ships a new manager data migration that calls
the sync, and `test_role_groups.py` fails on a database migrated without it
(`test_the_migration_seeded_each_group_with_exactly_its_permissions`,
`test_a_roles_change_without_a_sync_migration_is_drift`). Until that migration is applied the
drift check skips, so `migrate` is never blocked.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

PLATFORM_OWNER_PERMISSION: Final = "core.platform_owner"
VIEW_ALL_VENDORS_PERMISSION: Final = "vendors.view_all_vendors"  # Q-34
REVERT_PROFILE_PERMISSION: Final = "vendors.revert_storefront_profile"  # CORE.9, Q-16
# Wagtail's access to the editors' admin: the roles that edit or read the help texts (ARC.32,
# lane-a on #86) hold it, so the Help item and the "Help texts" snippet are reachable.
EDITORS_ADMIN_PERMISSION: Final = "wagtailadmin.access_admin"
# Opens a passkey window (CORE.25). Owner decisions (D-32): 2026-11-12 owner, support and finance;
# 2026-12-01 also the Configuration and tax role.
ELEVATE_PERMISSION: Final = "core.elevate"
REVIEW_NOTICES_PERMISSION: Final = "compliance.review_notices"  # CMP.5, Catalogue and moderation


class Access(StrEnum):
    """What a role may do in a section. A missing cell means no access (404)."""

    READ = "R"
    EDIT = "E"
    ACTION = "A"  # audited support actions
    READ_ACTION = "R+A"
    IMPERSONATE = "I"  # within the impersonation policy (CORE.10)

    @property
    def reads(self) -> bool:
        return True

    @property
    def writes(self) -> bool:
        return self in (Access.EDIT, Access.ACTION, Access.READ_ACTION)


@dataclass(frozen=True)
class Role:
    key: str
    group: str  # the Django group name, unique
    label: str
    permissions: tuple[str, ...]  # "app_label.codename", exactly these and no others


CONFIG: Final = "config"
CATALOG: Final = "catalog"
FINANCE: Final = "finance"
SUPPORT: Final = "support"
OWNER: Final = "owner"
SITE_EDITOR: Final = "site_editor"  # CORE.21
SUPERUSER: Final = "superuser"  # not a group: break-glass columns of the matrix only

ROLES: Final[tuple[Role, ...]] = (
    Role(
        CONFIG,
        "Platform: configuration and tax",
        "Configuration and tax",
        # `core.elevate`: owner decision 2026-12-01 (D-32). Only this role edits the configuration
        # pages whose confirmation is a step-up (`operator_config`), so it must be able to pass it.
        ("manager.platform_config", ELEVATE_PERMISSION),
    ),
    Role(
        CATALOG,
        "Platform: catalogue and moderation",
        "Catalogue and moderation",
        (
            "manager.platform_catalog",
            VIEW_ALL_VENDORS_PERMISSION,
            REVIEW_NOTICES_PERMISSION,
            REVERT_PROFILE_PERMISSION,
            EDITORS_ADMIN_PERMISSION,
        ),
    ),
    Role(
        FINANCE,
        "Platform: finance and payments",
        "Finance and payments",
        ("manager.platform_finance", VIEW_ALL_VENDORS_PERMISSION, ELEVATE_PERMISSION),
    ),
    Role(
        SUPPORT,
        "Platform: support",
        "Support",
        ("manager.platform_support", VIEW_ALL_VENDORS_PERMISSION, ELEVATE_PERMISSION),
    ),
    # CORE.21: edits the home page and generic content pages in the Wagtail admin, nothing else.
    # Only the admin access permission: the page grant is on the page tree (`site_editor.py`).
    Role(
        SITE_EDITOR,
        "Platform: site editor",
        "Site editor",
        (EDITORS_ADMIN_PERMISSION,),
    ),
    Role(
        OWNER,
        "Platform: owner",
        "Platform owner",
        (
            PLATFORM_OWNER_PERMISSION,
            VIEW_ALL_VENDORS_PERMISSION,
            REVIEW_NOTICES_PERMISSION,
            REVERT_PROFILE_PERMISSION,
            EDITORS_ADMIN_PERMISSION,
            ELEVATE_PERMISSION,
        ),
    ),
)

ROLE_KEYS: Final = tuple(role.key for role in ROLES)
_BY_KEY: Final = {role.key: role for role in ROLES}

# Pairs one person may not hold (separation of duties) unless the audited one-person-team
# setting (BO-13) is on. Unordered.
INCOMPATIBLE_PAIRS: Final[tuple[frozenset[str], ...]] = (frozenset({FINANCE, CONFIG}),)

E, R, A, RA = Access.EDIT, Access.READ, Access.ACTION, Access.READ_ACTION

# Section key -> {role key: access}. Keys are the Manager registry's section keys.
MATRIX: Final[Mapping[str, Mapping[str, Access]]] = {
    "platform.dashboard": {CONFIG: R, CATALOG: R, FINANCE: R, SUPPORT: R, OWNER: R},
    "platform.map": {CONFIG: R, CATALOG: R, FINANCE: R, SUPPORT: R, OWNER: R},  # CORE.30
    "platform.config": {CONFIG: E, OWNER: R},
    "platform.owner_settings": {CONFIG: R, OWNER: E},
    "platform.trust_rules": {CONFIG: E, OWNER: E},  # TRU.1 part 2: the versions of the trust rules
    "platform.catalog": {CATALOG: E, SUPPORT: R, OWNER: R},
    "platform.moderation": {CATALOG: E, OWNER: R},
    # CAT.11: the product list, bulk publish and the audited fields. CAT.30 (MQ-52): Support
    # reads the section; every write stays with Catalogue and moderation (the services refuse too).
    "platform.products": {CATALOG: E, SUPPORT: R, OWNER: R},
    # I18N.4: the translation queue, read by the same roles as the products.
    "platform.translations": {CATALOG: R, SUPPORT: R, OWNER: R},
    # FIT.1 part 2: the fitment scheme and the categories expected to declare fitment (operator
    # settings, Configuration and tax), and the nodes of the scheme (Catalogue and moderation).
    "platform.fitment_scheme": {CONFIG: E, OWNER: R},
    "platform.fitment_categories": {CONFIG: E, CATALOG: R, OWNER: R},
    "platform.fitment_nodes": {CATALOG: E, SUPPORT: R, OWNER: R},
    "platform.notices": {CATALOG: E, OWNER: R},  # CMP.5; still gated by compliance.review_notices
    # CMP.5 part 4; like a closure it is the owner's decision. Still gated by review_notices.
    "platform.terminations": {CATALOG: R, OWNER: E},
    "platform.profile_changes": {CATALOG: E, OWNER: E},  # CORE.9: history and revert
    "platform.vendors": {CONFIG: R, CATALOG: R, FINANCE: R, SUPPORT: R, OWNER: E},
    "platform.vendor_approval": {CATALOG: E, OWNER: E},
    "platform.vendor_closure": {OWNER: E},
    # VEN.20: any shop's holidays and closures (owner decision 2026-11-26): everyday support work.
    "platform.shop_closures": {SUPPORT: E, OWNER: E},
    # VEN.40: approve or reject a vendor's return policy. Not the profile reopen right
    # (`vendors.change_vendor`): a moderation decision, like the vendor approval.
    "platform.return_policy": {CATALOG: E, OWNER: E},
    "platform.orders_customers": {FINANCE: R, SUPPORT: RA, OWNER: R},
    "platform.support_actions": {SUPPORT: A, OWNER: A},
    # ORD.32: a cart prepared from a past order and its one-time link (no Catalog, Finance or
    # Configuration: 404, the Manager convention).
    "platform.order_drafts": {SUPPORT: A, OWNER: A},
    # PAY.4: the open stray-payment alerts; Support or the owner closes one, Finance reads.
    "platform.ingest_sources": {CATALOG: E, SUPPORT: R, OWNER: R},  # ING.13
    "platform.stray_payments": {FINANCE: R, SUPPORT: A, OWNER: A},
    # CMP.15: the Swiss small-consignment counter, read-only (tax and money roles, the owner).
    "platform.swiss_counter": {CONFIG: R, FINANCE: R, OWNER: R},
    "platform.user_sessions": {SUPPORT: A, OWNER: A},  # CORE.24: end one user's sessions
    "platform.sessions_panic": {OWNER: E},  # CORE.24: the "End every session" panic button
    "platform.activation": {SUPPORT: A, OWNER: E},
    "platform.impersonation_start": {SUPPORT: A},  # config: A only if the policy enables it
    "platform.impersonation_policy": {CONFIG: R, SUPPORT: R, OWNER: R, SUPERUSER: E},
    "platform.one_person_team": {OWNER: R, SUPERUSER: E},
    "platform.finance": {FINANCE: E, OWNER: R},
    "platform.tax_reports": {FINANCE: E, OWNER: R},
    "platform.staff_roles": {OWNER: E},
    # CORE.21: the home page and the generic content pages, in the Wagtail admin (`site_editor.py`).
    # No other role holds it by this row: the editor roles of the CMS (CORE.8) cover the rest.
    "platform.site_pages": {SITE_EDITOR: E},
}

SECTION_LABELS: Final[Mapping[str, str]] = {
    "platform.dashboard": "Platform: dashboard",
    "platform.map": "Platform: map of the site (CORE.30)",
    "platform.config": "Platform: configuration and tax (ARC.24)",
    "platform.owner_settings": "Platform: owner-only settings (CMP.13, CMP.11 approvals)",
    "platform.trust_rules": "Platform: trust rules, the versions of the badge thresholds (TRU.1)",
    "platform.catalog": "Platform: catalogue, categories, attributes, taxonomies, imports",
    "platform.products": "Platform: products, bulk publish, preview, translation status (CAT.11)",
    "platform.translations": "Platform: translation queue (I18N.4)",
    "platform.moderation": "Platform: moderation (vendor events, storefront changes, content)",
    "platform.fitment_scheme": "Platform: fitment scheme, the levels of the garage (FIT.1)",
    "platform.fitment_categories": "Platform: categories expected to declare fitment (FIT.1)",
    "platform.fitment_nodes": "Platform: fitment nodes, proposals, merge and retire (FIT.1)",
    "platform.notices": "Platform: notices of illegal content (CMP.5)",
    "platform.terminations": "Platform: 30 days' notice of termination of a vendor (CMP.5)",
    "platform.profile_changes": "Platform: storefront profile changes, history and revert (CORE.9)",
    "platform.vendors": "Platform: vendors (applications, plans)",
    "platform.vendor_approval": "Platform: approve or suspend a vendor (step-up, reason)",
    "platform.vendor_closure": "Platform: close a vendor definitively",
    "platform.shop_closures": "Platform: holidays and closures of any shop (VEN.20)",
    "platform.return_policy": "Platform: approve or reject a vendor's return policy (VEN.40)",
    "platform.orders_customers": "Platform: orders and customers",
    "platform.support_actions": "Platform: support actions (unlock, resend link)",
    "platform.order_drafts": "Platform: carts prepared from a past order, one-time link (ORD.32)",
    "platform.ingest_sources": "Platform: supplier sources and the new-vendor wizard (ING.13)",
    "platform.stray_payments": "Platform: stray-payment alerts, close one by hand (PAY.4)",
    "platform.swiss_counter": "Platform: Swiss small-consignment counter, read only (CMP.15)",
    "platform.user_sessions": "Platform: a user's sessions, end them (CORE.24)",
    "platform.sessions_panic": "Platform: end every session, the panic button (CORE.24)",
    "platform.activation": "Platform: account activation and service messages (CORE.19)",
    "platform.impersonation_start": "Platform: start an impersonation session (CORE.10)",
    "platform.impersonation_policy": "Platform: impersonation policy and full-access grants",
    "platform.one_person_team": "Platform: one-person-team setting (BO-13)",
    "platform.finance": "Platform: finance (payouts, balances, refunds, reconciliation)",
    "platform.tax_reports": "Platform: tax and DAC7 reports",
    "platform.staff_roles": "Platform: staff and roles",
    "platform.site_pages": (
        "Platform: home page and generic content pages in the Wagtail admin (CORE.21)"
    ),
}

# The only rows the technical superuser opens without holding a role.
BREAK_GLASS_SECTIONS: Final = frozenset(
    {"platform.impersonation_policy", "platform.one_person_team"}
)


def role(key: str) -> Role:
    return _BY_KEY[key]


def group_names() -> frozenset[str]:
    return frozenset(r.group for r in ROLES)


def role_for_group(name: str) -> str | None:
    return next((r.key for r in ROLES if r.group == name), None)


def access(section: str, role_keys: Iterable[str]) -> Access | None:
    """The strongest access the given roles have in `section` (None: 404). Unknown section: None."""
    cells = MATRIX.get(section, {})
    found = [cells[key] for key in role_keys if key in cells]
    if not found:
        return None
    for level in (E, RA, A, Access.IMPERSONATE, R):
        if level in found:
            return level
    return None  # pragma: no cover


def allows(section: str, role_keys: Iterable[str], *, write: bool = False) -> bool:
    level = access(section, role_keys)
    return level is not None and (level.writes or not write)


def incompatible(role_keys: Iterable[str]) -> list[tuple[str, str]]:
    """The incompatible pairs held together, sorted for stable messages."""
    held = set(role_keys)
    return sorted(tuple(sorted(pair)) for pair in INCOMPATIBLE_PAIRS if pair <= held)  # type: ignore[misc]


def render_matrix_doc() -> str:
    """`docs/dev/platform-roles.md`, generated: `tools/build_roles_doc.py` (make docs)."""
    columns = [*ROLES, Role(SUPERUSER, "", "Tech. superuser", ())]
    lines = [
        "# Platform roles and the role-permission matrix (CORE.18)",
        "",
        "<!-- Generated from apps/manager/roles.py by `make docs`; do not edit by hand. -->",
        "",
        "Every change to the permissions of a role needs a new `manager` data migration that "
        "calls `sync_role_groups`: the drift check (manager.E004) skips only while a manager "
        "migration is pending, so without one `migrate` on a deployed database fails.",
        "",
        "## Roles",
        "",
        "| Role | Group | Permissions |",
        "|---|---|---|",
    ]
    for r in ROLES:
        perms = ", ".join(f"`{p}`" for p in r.permissions)
        lines.append(f"| {r.label} | {r.group} | {perms} |")
    pairs = "; ".join(" + ".join(_BY_KEY[k].label for k in sorted(p)) for p in INCOMPATIBLE_PAIRS)
    lines += [
        "",
        f"Incompatible pairs (refused unless the one-person-team setting is on): {pairs}.",
        "",
        "## Matrix",
        "",
        "E edit, R read only, A audited support action, I impersonation within the policy,"
        " empty means no access (404).",
        "",
        "| Section | " + " | ".join(c.label for c in columns) + " |",
        "|---|" + "---|" * len(columns),
    ]
    for key, cells in MATRIX.items():
        row = " | ".join(str(cells[c.key]) if c.key in cells else "" for c in columns)
        lines.append(f"| {SECTION_LABELS[key]} | {row} |")
    return "\n".join(lines) + "\n"
