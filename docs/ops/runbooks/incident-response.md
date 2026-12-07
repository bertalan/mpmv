# Runbook: incident response

Status: draft (OPS.3, slice 1). Legal points are marked "to be confirmed by counsel".

An incident is any event that harms, or may harm, the availability, integrity or confidentiality
of the platform or its data. If personal data may be involved, also open the
[personal data breach runbook](personal-data-breach.md) at once. Its 72 hour clock may already
be running.

## Roles

- **Incident lead**: the on-call developer. Decides the technical steps and keeps the timeline.
- **The owner**: decides on shutting down trading, on vendor and customer messages, and on
  anything legal or financial.
- **The DPO or legal counsel**: decides on notifications to the authority and to people.
- If one person holds several roles, write that down in the timeline.

## Checklist

1. [ ] Open the timeline note (a private note, never a public issue). Write the time you learned
   of the incident, in UTC, and who reported it.
2. [ ] Name the incident lead.
3. [ ] Classify it (table below).
4. [ ] Contain it (section "Contain").
5. [ ] Preserve evidence before you clean up (section "Preserve evidence").
6. [ ] If personal data may be involved, start the breach runbook now.
7. [ ] Fix or roll back, then check (section "Recover").
8. [ ] Tell the people who must know (section "Communicate").
9. [ ] Write the review within 5 working days (section "After the incident").

## 1. Classify

| Class | Examples | First response |
|---|---|---|
| A, personal data or secrets exposed | Leaked database copy, key in a public place, access by a stranger | Contain first, then the breach runbook |
| B, money or orders wrong | Wrong charges, payouts or tax on many orders, ledger errors | Stop the affected flow, ask the owner, keep the records as they are |
| C, outage | The site or the checkout is down | Recover (rollback), then find the cause |
| D, abuse | Credential stuffing, spam, scraping, a misused API key | Contain the account or key, review the audit log |

If unsure, use the higher class. You can lower it later.

## 2. Detect: where signals come from

These mechanisms exist today (OPS.2, see [observability](../../dev/observability.md)):

- **Alert e-mails.** `apps/core/alerts.py` sends an e-mail through the outbox and writes an ERROR
  line on the `mpmv.alerts` logger. The recipient is `MPMV_OPS_ALERT_EMAIL`, else the platform
  operator's support address. An alert repeats at most every `MPMV_OPS_ALERT_REPEAT_HOURS`
  hours (default 6).
- **The host check.** `uv run python manage.py check_ops` exits 1 when an alert is raised. It
  checks free disk space, WAL archiving and backup age. The host runs it on a timer.
- **Health.** `/healthz` (liveness) and `/readyz` (database, cache and storage). `/readyz`
  answers 503 with no reason. The reason is in the log.
- **Logs.** One JSON object per line on stdout, with a `request_id` that is also answered in
  the `X-Request-ID` header. Personal data and secrets are redacted by the filter in
  `apps/core/observability.py`. It is a safety net, so do not rely on it to keep logs clean.
- **Error tracking.** `MPMV_ERROR_TRACKER` is `none` or `log`. No external service is chosen
  yet, so errors appear as ERROR lines on `mpmv.errors`.
- **Audit log.** Staff open *Core, Audit logs* in the technical Django admin. It asks for a
  fresh second factor, is read only, and filters by actor, action, object type, source, date
  and vendor ([audit trail](../../dev/audit-trail.md)). Useful actions: `accounts.login.failed`,
  `accounts.login.locked_out`, `accounts.mfa.recovery_code_used`, `accounts.user.password_breached`,
  `api.client.issued`, `api.client.revoked`, `vendor.status_changed`, `ledger.transfer_failed`.
- **Reports from outside.** A customer, a vendor or a researcher writes to the support address.
  Anyone who receives such a report forwards it to the incident lead at once.

Not built yet:

- Alerts on failed logins, API key spikes or webhook failures: not built yet (OPS.6, the security
  operations dashboard).
- A public security contact file and a vulnerability reporting page: not built yet (no task;
  proposed in the PR that adds this runbook).
- An on-call rota and a paging tool: not built yet. Today alerts are e-mail only.

## 3. Contain

Pick the smallest step that stops the harm. Each step below is audited. Write the time of each
one in the timeline.

| Need | Mechanism (exists today) | Notes |
|---|---|---|
| End one user's sessions | The Manager, *Support, End this user's sessions* (`support_end_sessions` in `apps/accounts/services.py`) | Needs the Support or platform owner permission and a written reason. Audit action `accounts.sessions.ended`. API keys are not touched |
| End every session | The panic button (`end_all_sessions`) | Platform owner only. Audited. Sends an alert e-mail to platform staff. API keys and signed links stay valid |
| Revoke an API key | The API client admin action *revoke* (`revoke_api_client` in `apps/api/services.py`) | Audit action `api.client.revoked`. A closed vendor's keys go with `revoke_vendor_keys` |
| Suspend a vendor | Vendor status change (`change_status` in `apps/vendors/services.py`) | Audit action `vendor.status_changed`. It has business consequences, so ask the owner first |
| Reset a user's second factor or password | The accounts admin and the password reset flow | Audit actions under `accounts.` |
| Block a route | Caddy and the app allow-list for the Django admin (OPS.5, [admin access](../../dev/admin-access.md)) | The admin is already reachable only from allowed networks |
| Stop a bad release | `mpmv-deploy rollback` on the host (see [deploy README](../../../deploy/README.md)) | Rollback does not revert migrations |
| Stop the whole site | Not built yet (no task; a maintenance mode is proposed) | Today: stop the app units on the host, with the owner's go |

Keep in mind:

- Ending sessions does not stop a person who knows the password. Reset it as well.
- Do not delete data to "clean up". Deleting evidence makes the review and the legal duties
  harder.

## 4. Preserve evidence

1. Export the relevant audit log rows (filter by date and actor) and save them in the private
   incident folder. The log is append-only: the database refuses updates and deletes.
2. Save the application logs for the period from the host's log store. Logs are JSON, one
   object per line.
3. Note the running release (`mpmv-deploy status`) and the time of the last deploy.
4. Write down every command you run, and the time, in the timeline.
5. Do not restore over the damaged database. Restore to a separate empty server (section 5).

## 5. Recover

1. **Bad release.** `mpmv-deploy rollback`. The post-deploy check (`mpmv-deploy check`) polls
   health, the home page and one media file. A failed deploy already rolls back by itself.
2. **Bad data.** Services have a `dry_run` mode that returns a change set. Use it first. Fix
   data through the services or management commands, never with hand-written SQL on the live
   database. The ledger is append-only: correct a mistake with an `adjustment` entry.
3. **Encrypted field problems.** After any restore, run `manage verify_encrypted_data`. It
   decrypts every value, read only, and names bad rows by public id.
4. **Secret exposed.** Rotate it. Today only the field encryption keys have a written rotation
   procedure (`manage generate_field_key`, then `manage rotate_field_keys --dry-run`, then
   `manage rotate_field_keys`, see [field encryption](../../dev/field-encryption.md)). A written
   rotation for the other secrets (payment provider keys, webhook secrets, the privacy pepper,
   the secret key, database and storage credentials) is not built yet (SEC.5 documented
   rotation is partial). Until it is, the on-call developer rotates them with the provider's own
   tools and records each step.
5. **Database loss or corruption.** Restore from the encrypted base backups and WAL archive to an
   empty server, at a chosen point in time. This is the goal of OPS.1 (pgBackRest). The
   restore procedure and the restore test are not built yet (OPS.1). The targets in spec 12 are
   RPO of 15 minutes and RTO of 4 hours, the RTO being to be confirmed. Until OPS.1 is done,
   treat a database loss as a class A incident and call the owner at once.
6. **Check.** `/readyz` answers 200, `manage check_ops` exits 0, the home page and a test
   checkout work on the restored system.

## 6. Communicate

- **Inside.** The incident lead updates the owner at least every hour while the incident is
  open, and at each change of class.
- **Vendors and customers.** The owner approves any message. Send it from the platform's
  e-mail channel. Do not put technical detail that helps an attacker in the text.
- **Authority and data subjects.** Only through the breach runbook, on the advice of the DPO or
  legal counsel.
- **Payment provider and other processors.** If their systems or keys are involved, tell them
  through their own security contact. The register of sub-processors
  (`apps/compliance/subprocessors.py`, public page `privacy/sub-processors/`) lists them.
- **Public statement.** Not built yet (no task). The owner decides the channel and the text.

Contact details for all of these are in the private operations notes, not in this repository.

## 7. After the incident

Write the review within 5 working days. Keep it in the private incident folder. It holds:

1. A timeline in UTC (detected, contained, recovered, closed).
2. The root cause, in plain words.
3. What worked and what did not.
4. Follow-up work as backlog tasks, each with an owner. Per the repository rules, propose a new
   row in the relevant spec table. Do not start unplanned work.
5. Whether this runbook needs a change. Change it in a pull request.

A fix made on STAGE to restore service is allowed, but it becomes a pull request the same day
([release](../../dev/release.md), "No hand edits on servers").

## Gaps found while writing this runbook

| Gap | Status |
|---|---|
| Restore procedure and restore test | not built yet (OPS.1) |
| Alerts on login failures, key spikes, webhook failures | not built yet (OPS.6) |
| Maintenance mode or a one-step "stop trading" switch | not built yet (no task) |
| Written rotation for every secret except field keys | not built yet (SEC.5, partial) |
| Public security contact and vulnerability reporting | not built yet (no task) |
| External error tracking and paging | not built yet (OPS.2 chose none) |
