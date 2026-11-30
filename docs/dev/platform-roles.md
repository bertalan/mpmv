# Platform roles and the role-permission matrix (CORE.18)

<!-- Generated from apps/manager/roles.py by `make docs`; do not edit by hand. -->

Every change to the permissions of a role needs a new `manager` data migration that calls `sync_role_groups`: the drift check (manager.E004) skips only while a manager migration is pending, so without one `migrate` on a deployed database fails.

## Roles

| Role | Group | Permissions |
|---|---|---|
| Configuration and tax | Platform: configuration and tax | `manager.platform_config` |
| Catalogue and moderation | Platform: catalogue and moderation | `manager.platform_catalog`, `vendors.view_all_vendors`, `compliance.review_notices`, `vendors.revert_storefront_profile`, `wagtailadmin.access_admin` |
| Finance and payments | Platform: finance and payments | `manager.platform_finance`, `vendors.view_all_vendors`, `core.elevate` |
| Support | Platform: support | `manager.platform_support`, `vendors.view_all_vendors`, `core.elevate` |
| Site editor | Platform: site editor | `wagtailadmin.access_admin` |
| Platform owner | Platform: owner | `core.platform_owner`, `vendors.view_all_vendors`, `compliance.review_notices`, `vendors.revert_storefront_profile`, `wagtailadmin.access_admin`, `core.elevate` |

Incompatible pairs (refused unless the one-person-team setting is on): Configuration and tax + Finance and payments.

## Matrix

E edit, R read only, A audited support action, I impersonation within the policy, empty means no access (404).

| Section | Configuration and tax | Catalogue and moderation | Finance and payments | Support | Site editor | Platform owner | Tech. superuser |
|---|---|---|---|---|---|---|---|
| Platform: dashboard | R | R | R | R |  | R |  |
| Platform: map of the site (CORE.30) | R | R | R | R |  | R |  |
| Platform: configuration and tax (ARC.24) | E |  |  |  |  | R |  |
| Platform: owner-only settings (CMP.13, CMP.11 approvals) | R |  |  |  |  | E |  |
| Platform: trust rules, the versions of the badge thresholds (TRU.1) | E |  |  |  |  | E |  |
| Platform: catalogue, categories, attributes, taxonomies, imports |  | E |  | R |  | R |  |
| Platform: moderation (vendor events, storefront changes, content) |  | E |  |  |  | R |  |
| Platform: products, bulk publish, preview, translation status (CAT.11) |  | E |  | R |  | R |  |
| Platform: fitment scheme, the levels of the garage (FIT.1) | E |  |  |  |  | R |  |
| Platform: categories expected to declare fitment (FIT.1) | E | R |  |  |  | R |  |
| Platform: fitment nodes, proposals, merge and retire (FIT.1) |  | E |  | R |  | R |  |
| Platform: notices of illegal content (CMP.5) |  | E |  |  |  | R |  |
| Platform: 30 days' notice of termination of a vendor (CMP.5) |  | R |  |  |  | E |  |
| Platform: storefront profile changes, history and revert (CORE.9) |  | E |  |  |  | E |  |
| Platform: vendors (applications, plans) | R | R | R | R |  | E |  |
| Platform: approve or suspend a vendor (step-up, reason) |  | E |  |  |  | E |  |
| Platform: close a vendor definitively |  |  |  |  |  | E |  |
| Platform: holidays and closures of any shop (VEN.20) |  |  |  | E |  | E |  |
| Platform: approve or reject a vendor's return policy (VEN.40) |  | E |  |  |  | E |  |
| Platform: orders and customers |  |  | R | R+A |  | R |  |
| Platform: support actions (unlock, resend link) |  |  |  | A |  | A |  |
| Platform: carts prepared from a past order, one-time link (ORD.32) |  |  |  | A |  | A |  |
| Platform: stray-payment alerts, close one by hand (PAY.4) |  |  | R | A |  | A |  |
| Platform: a user's sessions, end them (CORE.24) |  |  |  | A |  | A |  |
| Platform: end every session, the panic button (CORE.24) |  |  |  |  |  | E |  |
| Platform: account activation and service messages (CORE.19) |  |  |  | A |  | E |  |
| Platform: start an impersonation session (CORE.10) |  |  |  | A |  |  |  |
| Platform: impersonation policy and full-access grants | R |  |  | R |  | R | E |
| Platform: one-person-team setting (BO-13) |  |  |  |  |  | R | E |
| Platform: finance (payouts, balances, refunds, reconciliation) |  |  | E |  |  | R |  |
| Platform: tax and DAC7 reports |  |  | E |  |  | R |  |
| Platform: staff and roles |  |  |  |  |  | E |  |
| Platform: home page and generic content pages in the Wagtail admin (CORE.21) |  |  |  |  | E |  |  |

## Site editor: how the Wagtail pages are narrowed (CORE.21)

The role's `change_page` grant sits on the page tree root, so Wagtail would let it edit everything.
The narrowing lives in the page permission tester, not in per-view hooks:

- `apps/cms/page_permissions.py` owns a seam: `register_narrower(key, fn)`, where `fn(user, page,
  action)` can only answer False to refuse. `Page.permissions_for_user` hands out a tester that
  consults every narrower on edit, delete, publish, unpublish, unschedule, move, copy, lock,
  unlock, reorder, submit for moderation and view revisions. Every admin view asks the tester, so
  convert alias, the wagtail-localize endpoints, preview, revision view and compare, history and
  usage are covered too.
- `apps/manager/site_editor.py` registers the site editor narrower from `ManagerConfig.ready()`:
  `kind_may_be_edited` decides by page type and section (the home page, or a `StandardPage` under
  the home); delete is refused on every page. `cms` never imports `manager`.
- Kept as belt and braces: the `before_edit_page` and `before_copy_page` hooks. Added where the
  tester is not enough: `before_convert_alias_page` (alias conversion needs only `can_edit`).
- Wagtail's chooser views check no permission, so `ManagerGateMiddleware` refuses the snippet
  choosers (`/admin/snippets/choose/`) to a narrowed user. The image and document choosers pick
  existing items only: the role has no upload permission.
- Not narrowed: a superuser, and a user whose other group carries its own page grant.
- Known gap: wagtail-localize's `convert_to_alias` on a translated page *in scope* needs only
  `can_edit`, so it is allowed there (it replaces the page with its source translation).
