# Runbook: rate updates (tax, commission, shipping)

Status: draft (OPS.3, slice 2). Tax figures and legal effect are marked "to be confirmed by
counsel or the tax adviser".

Use this when a VAT rate changes, when the platform or one vendor gets a new commission, or when
shipping prices or zones change. Roles: the Configuration and tax role edits rates, the platform
owner reads them (`apps/manager/roles.py`, section `platform.config`). The owner decides the
numbers. A person with both Finance and Configuration roles needs the one-person-team setting,
which shows a permanent warning.

## The one rule

Rates are **versioned, never edited**. A change is a new row that starts on a date. The old row
is closed on that date. Orders keep a snapshot of the rate or rule they were calculated with,
so a change never touches a past order (`apps/core/models.py`, `Versioned`).

## Checklist

1. [ ] Get the new figure, the start date and the source (law, notice, contract), in writing.
2. [ ] Pick the start date: it must be later than the start of the latest row of the same key,
   and later than that row's end. The service refuses anything else
   (`apps/core/validity.py`, `next_start_error`).
3. [ ] Add the row (sections below). Each form asks for a fresh second factor.
4. [ ] Read the list back: the old row now has an end date equal to the new start, the new row
   is open ended.
5. [ ] Check the audit log for the entry (action `tax.rate.configured` or `vendor.commission_rule_added`).
6. [ ] Test: preview a price or an order after the start date (section "Check").
7. [ ] Tell vendors if they are affected, with the notice period the contract needs. To be
   confirmed by counsel. The owner approves the text.

## VAT rates

- **Where.** Technical Django admin, *Tax, Tax rates*, "Add" (`apps/tax/admin.py`, `TaxRateAdmin`).
  A rate is one country (or one of its territories), one category (standard, reduced,
  super-reduced, zero, books), a percentage and a period.
- **Service.** `apps/tax/services.py`, `configure_tax_rate`. It closes the current row of the
  same country, territory and category, audits the change, and supports `dry_run`.
- **Missing rate.** A missing rate is a loud error, never a silent 0% (`current_rate`). If
  checkout fails with "no tax rate" after a change, you left a gap: add the missing row.
- **Territory VAT status** and postcode patterns are in *Tax, Territories*. Check them if a
  region changes.
- **A vendor's own VAT regime** is not a platform rate. The vendor owner asks on
  `/manager/shop/settings/tax-regime/`. Staff approve or reject in *Tax, Tax regime change
  requests* (needs a fresh passkey for `vat_regime`, TAX.2). See [vendor onboarding](vendor-onboarding.md).
- **Platform VAT on commissions.** The mode is part of the platform settings (*Manager,
  Configuration and tax*, read only today, `apps/manager/config_views.py`). Changing it is a
  `PlatformOperator` edit in the technical admin and a tax decision: to be confirmed by the tax
  adviser. Postings stop with `ledger.settlement_blocked_vat_mode` if the mode and the vendor
  data disagree.

## Commission rules

- **Where.** Technical Django admin, *Vendors, Commission rules*, "Add" (`CommissionRuleAdmin` in
  `apps/vendors/admin.py`). Rows cannot be changed or deleted: a database trigger refuses it.
  The add page needs the passkey gate `commission_change` and a fresh second factor.
- **Scope.** One vendor, one plan, or neither (the platform default). The engine picks vendor,
  then plan, then default (`apps/vendors/engine.py`, `select_rule`).
- **Fields.** Percent, base, payment fee percent, fixed fee and fee base. A 0% needs a
  `promo_label`. The database refuses overlapping periods in one scope.
- **Time zone.** A start time typed without a zone is read in the business time zone, not UTC.
  Read the date back after saving.
- **Service.** `add_commission_rule` in `apps/vendors/services.py` (audited).
- **Page cache.** A change purges and bounds the public page cache (SEO.6). If a public page
  still shows an old promo, see [page cache](../../dev/page-cache.md).

Guard against the known wrong cases of the legacy system (spec 04, cases REGOLA-ZERO,
PERC-CONGELATA, FEE-NETTO): no implicit zero, the percentage frozen on the order, and the fee
computed on the right base. If a result looks wrong, stop and ask the developer.

## Shipping rates and zones

- **Export, edit, import.** `manage.py shipping_config` (`apps/shipping/management/commands/shipping_config.py`):
  - `export [--vendor ID] [--csv]` prints the current configuration (the platform's, or one
    vendor's). Keep the file.
  - `import FILE [--vendor ID]` is a **dry run** that prints a per-row report. Add `--apply` to
    write. A file with errors changes nothing.
  - `save-template FILE --code C --name N [--standard]` and `copy-template --vendor ID
    [--code C] [--apply]` manage templates vendors can copy.
- **Look at it.** The technical admin lists carriers, country groups, zones, special areas,
  methods and pickup options, and *Shipping config versions* (read only snapshots).
- **Import and template changes are audited** with `source: command`.
- The shipping editor in the Manager, with a diff and restore, is not built yet (SHP.6).
- Shipping rates are not versioned like VAT. Before a large import, export a file and keep it
  as the way back: import it again to return.

## Check

1. In the technical admin, filter the list by country, category or scope, and read the dates.
2. In the Django shell (read only), `apps.tax.services.current_rate(country, category, at=...)`
   returns the rate valid at an instant. For a future start date, check the day after it.
3. Use the tax simulator (`apps/tax/simulator.py`) if you need a full price example. Ask the
   developer for the exact call.
4. Place a test order on STAGE after the start time and read its tax and commission lines.
5. After the start time, watch the alerts for a day: `check_ops`, `check_payments`, and the
   nightly reconciliation (see [payouts](payouts.md)).

## Rolling back

There is no delete. If a figure is wrong, add a new row that starts later with the right value.
If the wrong row is not yet in force and nothing used it, still do not hand edit the database:
ask the developer. Orders placed under the wrong rate keep it. Corrections for those orders are
a refund or an `adjustment` and need the owner (and counsel for tax effects).

## Not built yet

- A Manager screen for VAT and commission rates (the section exists, `platform.config`, but
  only identity and tax position are shown, read only). Rates use the technical admin.
- A scheduled reminder for known future rate changes.
