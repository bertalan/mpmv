# Runbook: payouts and transfers

Status: draft (OPS.3, slice 2). Legal and tax points are marked "to be confirmed by counsel".

Read this when a vendor says "I was not paid", when an alert names a payment without a vendor
transfer, a stale transfer reversal or a reconciliation difference, or when you must check what
the platform owes a vendor. Roles are the same as in the [incident runbook](incident-response.md).

## How money moves today

- The platform is not the seller and holds no customer money on its own bank account (D-08).
  There is no monthly payout run. Stripe Connect is the only provider (PAY.1).
- When an order is paid, `apps/ledger/settlement.py` posts the ledger lines (sale, commission,
  payment fee) and sends one **transfer** per vendor to that vendor's connected account
  (`apps/payments/connect.py`, model `ConnectedAccount`). The sweep `ledger.settle_pending_payments`
  (`apps/ledger/tasks.py`) repeats this every 10 minutes for anything still missing, so every
  step is safe to repeat.
- A vendor without a ready payout account gets no transfer. The ledger lines stay, so its
  balance is a receivable the platform owes it. The transfer goes out when the account is ready.
- A demo account (STAGE seed data) never reaches the provider. It is audited once as
  `ledger.transfer_blocked`, reason `demo_account`.
- The ledger is append-only. Fix a mistake with an `adjustment` entry, never with SQL
  ([incident runbook](incident-response.md), "Bad data").
- Orders keep a snapshot of the commission rule and tax they were computed with. Changing a rate
  later never rewrites a past order.

## Checklist

1. [ ] Name who acts: the owner decides money questions. Only a Finance and payments member (or
   the owner) may settle a stale reversal.
2. [ ] Find the vendor and the order or payment reference. Do not paste bank or card data into
   any note.
3. [ ] Read the vendor's balance and entries (section "Check a vendor's money").
4. [ ] Find the reason in the audit log (section "Find the reason").
5. [ ] Fix the cause at its source (vendor account, data, provider), not in the ledger.
6. [ ] Wait for the next 10 minute sweep, or run the checks below, and confirm the transfer.
7. [ ] Write what you did in the timeline note. If money is wrong on many orders, switch to the
   incident runbook, class B.

## Check a vendor's money

- **What the vendor sees.** The shop space pages `/manager/shop/money/` (balance and entries),
  `money/payouts/`, `money/statement/` and `money/export/` (CSV) read the vendor's own ledger
  (`apps/manager/money_views.py`). Only the vendor owner can open them. They are read only.
- **What staff see.** There is no platform finance page for payouts yet: not built yet (the
  platform section `platform.finance` is defined in `apps/manager/roles.py`, with no screen).
  Use the audit log in the technical Django admin (*Core, Audit logs*, fresh second factor,
  read only) and, for a shell check, `apps/ledger/services.py` (`vendor_balance`,
  `vendor_statement`) through the Django shell, read only.
- **Payout data of the vendor.** In the technical Django admin, *Vendors*, open the vendor. The
  read-only fields "Missing for payout" and "Onboarding checklist" list the legal data a payout
  still needs (VEN.12). The vendor's own account status is on its shop page
  `/manager/shop/payments/` (VEN.6, owner only).

## Find the reason

Open *Core, Audit logs* and filter by action. These actions exist today:

| Action | Meaning | What to do |
|---|---|---|
| `ledger.transfer_without_account` | The vendor has no ready payout account. The amount is a receivable | Ask the vendor owner to finish the provider onboarding on `/manager/shop/payments/`. The next sweep sends the transfer |
| `ledger.transfer_failed` | The provider refused or errored. The reason text has the provider's error type and code, never the request | Read the reason. Fix the cause (account restricted, balance, invalid data). The sweep retries on its own |
| `ledger.transfer_blocked` | A transfer was held on purpose (demo account, or an existing transfer that does not match) | Staff decide. Do not force a second transfer |
| `ledger.transfer_skipped_refunded` | The order was refunded before the transfer, so none is due | None, unless the vendor disputes it |
| `ledger.posting_blocked` | The ledger could not post an order (for example a VAT mode problem, `ledger.settlement_blocked_vat_mode`) | Fix the configuration named in the reason. The sweep posts the order afterwards |

If Stripe stored an error for an unchanged request, each sweep within 24 hours gets the same
error back. The first run after that window sends a fresh request. This is a known limit, see
[payment providers](../../dev/payment-providers.md).

## Alerts that concern payouts

Alerts reach `MPMV_OPS_ALERT_EMAIL` (see the incident runbook, section 2).

1. **Payment without a transfer** (`payments:no-transfer`, ORD.10). A payment succeeded and no
   vendor transfer exists after the grace period. Check it with
   `manage.py check_payments` (exit 1 and an `ALERT` line when raised, 0 when all is well). The
   host may run it on a timer next to `check_ops`. Cause is usually one of the audit actions above.
2. **Stale transfer reversal** (`refund-reversal-stale:<refund id>`, PAY.8, PAY.9). A refund
   was paid to the buyer, but the call that takes the vendor's share back is older than the
   provider's key window. It is never called again by itself, because the first call may have
   worked. Do not retry blindly. See "Settle a stale reversal".
3. **Refund near its due date** (`ledger.alert_refunds_near_due`, ORD.20). A refund is not
   confirmed by the provider 4 days before its 14 day limit. Check the refund at the provider
   first. The limit comes from consumer law, to be confirmed by counsel.
4. **Reconciliation** (`ledger:reconciliation`, VEN.8). Provider reconciliation is not built
   yet against the real provider. The nightly job (03:43 business time,
   `ledger.reconcile_with_provider`) and its engine exist, but the Stripe adapter has no
   `list_transfer_movements` (only the fake provider has it). With Stripe the job only logs a
   warning and compares nothing, so no anomaly alert can come from it. Do not rely on it to
   catch a missing or wrong transfer: check the provider dashboard against the ledger by hand.
   It is planned as VEN.8 slice 3. The models are `ReconciliationRun` and
   `ReconciliationAnomaly` (`apps/ledger/models.py`); there is no screen for them either.

Anomaly kinds are in `apps/ledger/reconciliation_engine.py`: missing in the ledger or at the
provider, amount, account, currency or kind mismatch, reversal problems, a duplicate or an
unreferenced ledger line, and `reversal_pending_at_provider` (a known, waiting reversal).

## Settle a stale reversal

Only a Finance and payments member acts. The Manager screen for this is not built yet (PAY.10).
Until then use the command, from the server shell (server access is the trust boundary, the
`--actor` is declared and not verified, `apps/ledger/management/commands/resolve_stale_reversal.py`):

1. Open the provider dashboard and look at the transfer's reversals. Write down what you see.
2. Rehearse: `manage.py resolve_stale_reversal <refund public id> reversed --ref <reversal
   reference> --actor <finance member email> --reason "<what the dashboard shows>" --dry-run`
3. Choose the outcome from the dashboard:
   - `reversed` with `--ref`: the provider did reverse it. The refund finishes, no provider call.
   - `not_reversed`: it did not. The retry is re-armed under a new key and the next sweep calls
     the provider once.
4. Run again without `--dry-run`. The audit entry records the declared actor, `source: command`
   and `step_up: server_shell`, and keeps only a hash of the reason.
5. Check that `ledger.refund_reversal_resolved` appears and the alert stops. Then read the audit
   entry and confirm the actor is who you expect: `--actor` is declared, not verified.

## What not to do

- Do not edit or delete ledger rows, and do not insert a transfer by hand.
- Do not create a second transfer at the provider for a payment that already has one.
- Do not give the vendor bank or card details from any system. Vendors change payout details
  themselves, with a fresh passkey per action (spec 02, critical actions).
- Do not promise a date for a failed transfer before the reason is known.

## Not built yet

- A platform finance screen (balances, payout list, reconciliation runs): no task row is
  complete for it yet. Ask the owner whether to add one to spec 04 or PAY.10.
- A minimum payout amount or waiting period: spec 04 describes `payout_eligibility`, but the code
  does not have it today. Transfers go out per payment.
- Provider reconciliation against Stripe (VEN.8 slice 3): the adapter lacks
  `list_transfer_movements`, so the nightly job only logs a warning.
- The operator takeover reconnection (ARC.35).
