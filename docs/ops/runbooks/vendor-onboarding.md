# Runbook: vendor onboarding and claims

Status: draft (OPS.3, slice 2). Contract and legal wording is "to be confirmed by counsel".

Use this when a new vendor applies, when an imported vendor wants to claim its shop, when a vendor
cannot get activated or paid, or when a vendor must be suspended, closed or reopened. Roles: the
Catalogue and moderation role and the platform owner handle approvals. Staff never type a
vendor's password, payout data or contract acceptance for it.

## The path

Vendor status follows a state machine (`apps/vendors/engine.py`, `TRANSITIONS`):
applicant, onboarding, active, suspended, closed. A closed vendor can only go back to onboarding
(a reopening, VEN.21), never straight to active.

1. **Application.** The public form at the application page (`apps/vendors/application_views.py`)
   creates an inactive account and an applicant vendor. Only the emailed confirmation link
   activates the account. The applicant then enrols a second factor at first login. Unconfirmed
   applications get reminders and are purged by hourly jobs (`apps/vendors/tasks.py`).
2. **Review.** Staff open the technical Django admin, *Vendors*, filter status "Applicant".
   Check the legal name, country, VAT number and the establishment.
3. **Move to onboarding.** Use the admin action for that status (`change_status`, audited).
4. **Vendor completes the shop.** In its Manager shop space: contract acceptance, storefront
   profile, return policy, tax regime request, payout account (`/manager/shop/payments/`).
5. **Activate.** Use the admin action "active". It refuses until the checklist is met.

## Checklist

1. [ ] The applicant's email is confirmed and the owner has a second factor.
2. [ ] The establishment is in an allowed country (platform setting, CMP.13).
3. [ ] Read the vendor's "Onboarding checklist" in the admin (below).
4. [ ] The vendor accepted the contract in force. Staff cannot accept for it.
5. [ ] The platform duty data is complete (DSA article 30 data and the self-certification).
6. [ ] Plan and commission: the vendor follows the platform default unless a rule is added
   ([rate updates](rate-updates.md)).
7. [ ] Activate. Check the audit entry `vendor.status_changed`.
8. [ ] Tell the vendor which items still block payouts (below).

## The onboarding checklist

The vendor admin page shows it (`onboarding_checklist` in `apps/vendors/services.py`). Items:

| Item | Blocks activation? | Notes |
|---|---|---|
| Contract in force accepted | Yes | Only an acceptance of the current onboarding round counts (VEN.21) |
| Platform duties (CMP.25) | Yes | Name, address, telephone, email, trade register entry where registered, and the self-certification |
| DAC7 data | No | Blocks payouts only. Missing tax identifier of an EU seller is a payout block, not an activation block |
| Payout data | No | Read the "Missing for payout" field. Gates payouts (VEN.12) |
| Approved return policy | No | Reviewed in the return policy approval (VEN.45) |

A vendor can sell before it can be paid. Its receivable accumulates in the ledger and goes out
as transfers when the payout account is ready ([payouts](payouts.md)).

## Payout account

- Owner only. The vendor owner opens `/manager/shop/payments/` and the provider's onboarding
  link is created (`apps/payments/connect.py`, `start_onboarding`). The account is created once
  per vendor. The return from the provider re-reads its state, and provider webhooks update it.
- Staff do not enter or change a bank account for a vendor. Support impersonation never reaches
  it (hard floor). The audited staff change with verification (VEN.12) is not built yet.
- If the account stays restricted, the reason is at the provider. Point the owner there.

## Vendor claims (imported shops)

For an imported shop, staff send a claim link and decide on the claim
(`apps/vendors/services.py`, the claim functions; admin actions in `apps/vendors/admin.py`).

1. In *Vendors*, select the vendor and use "Send or regenerate the claim link". The link goes
   only to the legal email of record or the PEC address on file. No other address can be typed.
2. The claimant opens the link, answers the identity question (wrong answers lock the claim,
   status "Locked"), and submits.
3. Review the submitted claim. Compare the person with the legal contact. Ask the owner when in
   doubt. Approving grants the owner role, so it needs a fresh passkey per action
   (`owner_role_grant`).
4. "Approve the submitted claim" or "Reject the submitted claim". Both are audited.
5. A rejected claim restarts only through staff.

Never approve a claim on the strength of an email from another address or a phone call.

## Tax regime and plan

- The vendor owner requests a regime change on `/manager/shop/settings/tax-regime/`. Staff
  review it in *Tax, Tax regime change requests* (approve or reject, fresh passkey). Approving
  starts a new versioned vendor tax profile from its effective date. A wrong regime changes
  VAT on orders: ask the tax adviser when unsure.
- Plans are data (`VendorPlan`). The per-vendor plan assignment with dates (VEN.19) is not built
  yet, so a vendor is on the platform default or has its own commission rule.

## Suspend, close, reopen

- *Vendors* admin actions move the status. Closing revokes the vendor's API keys. Suspending
  keeps the data. Reinstating a suspended vendor is a staff decision and is not gated.
- Closing a shop that has open orders, or a 30 days' notice of termination, is a legal flow
  (CMP.5, platform section `platform.terminations`). The owner decides. To be confirmed by counsel.
- A reopened vendor starts again in onboarding with a new onboarding round, so it must accept
  the contract again.

## When something is wrong

- Activation refused: read the message. It names the failed item (establishment, contract or
  duties). Fix the item, not the rule.
- Vendor cannot log in or lost its factor: use the Support role's unlock and recovery flows,
  never a shared password. See [admin access](../../dev/admin-access.md).
- Suspected fraud, fake identity or a stolen account: treat it as an incident, class D, in the
  [incident runbook](incident-response.md), and suspend first.
- Personal data of the applicant in a ticket or chat: keep it out of public places. If it
  leaked, use the [breach runbook](personal-data-breach.md).

## Not built yet

- A Manager page for applications and claims. Staff use the technical Django admin today.
- Staff change of payout details with verification (VEN.12).
- Per-vendor plan assignment with effective dates (VEN.19).
