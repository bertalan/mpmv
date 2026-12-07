# Runbook: personal data breach (GDPR articles 33 and 34)

Status: draft for counsel (OPS.3, slice 1). Every legal point is marked "to be confirmed by
counsel". Do not treat this page as legal advice.

A personal data breach is a security incident that leads to the accidental or unlawful
destruction, loss, alteration, unauthorised disclosure of, or access to, personal data. Examples:
a copy of the database in the wrong hands, a vendor who sees another vendor's customers, an
e-mail sent to the wrong list, a stolen laptop with a session, a key published by mistake.

Run this together with the [incident response runbook](incident-response.md).

## The clock

- The platform operator is the controller for its own customer and vendor data. The notice to the
  supervisory authority (in Italy, the Garante) is due **without undue delay and, where feasible,
  within 72 hours of becoming aware** of the breach, unless the breach is unlikely to result in a
  risk to people. To be confirmed by counsel.
- "Aware" means a reasonable degree of certainty that a breach happened. Write down the moment
  in UTC. To be confirmed by counsel.
- If the notice is late, it must say why. To be confirmed by counsel.
- If the risk to people is **high**, the people concerned must also be told without undue delay
  (article 34). To be confirmed by counsel.
- Every breach is recorded, even when no notice is sent (article 33(5)).

## Checklist

1. [ ] Hour 0: write the time of awareness (UTC) and who reported it. Start the clock note.
2. [ ] Hour 0: tell the owner and the DPO or legal counsel. Name the incident lead.
3. [ ] Contain the breach (incident runbook, section "Contain").
4. [ ] Preserve evidence (incident runbook, section "Preserve evidence").
5. [ ] By hour 8: list what happened, what data, how many people (section 1).
6. [ ] By hour 24: score the risk (section 2) and get the counsel's advice on notifying.
7. [ ] By hour 48: if a notice is due, have the draft ready (section 3) and approved by the owner.
8. [ ] Before hour 72: send the notice to the authority, or record why none is due.
9. [ ] If the risk is high: notify the people concerned (section 4).
10. [ ] Tell processors and vendors where needed (section 5).
11. [ ] Fill the breach record (section 6), even if no notice was sent.
12. [ ] Review and fix the cause (incident runbook, "After the incident").

If you cannot complete a step in time, send a first notice with what you know. Article 33(4)
allows information to follow in phases. To be confirmed by counsel.

## 1. Establish the facts

Answer these in the breach record. "Unknown" is a valid answer for now. Update it as you learn.

1. What happened, and when did it start and end?
2. Which systems and which kinds of data: customer accounts, addresses, order history, vendor
   legal identity, IBAN, tax codes, KYC documents, e-mail content, audit log, API keys?
3. Roughly how many people, and which groups (customers, vendors, staff)? Which countries?
4. Was the data encrypted? Some fields are encrypted at rest (IBAN, tax code, KYC and DAC7 data,
   see [field encryption](../../dev/field-encryption.md)). Check whether the key was also exposed.
5. Is the data still out there, or was it only seen?
6. Who is the processor involved, if any (hosting, payments, e-mail, carriers)? The register is
   `apps/compliance/subprocessors.py`.

Tools that exist today:

| Question | Mechanism | Where verified |
|---|---|---|
| Who did what, and from where | Audit log, read only, asks for a second factor, filters by actor, action, source, date and vendor | `docs/dev/audit-trail.md` |
| Were sessions or keys misused | Audit actions `accounts.login.*`, `accounts.sessions.ended`, `accounts.mfa.recovery_code_used`, `api.client.issued`, `api.client.revoked` | `docs/dev/audit-trail.md` |
| Were any fields encrypted with an exposed key | `manage verify_encrypted_data` (read only) and `manage rotate_field_keys --dry-run` | `docs/dev/field-encryption.md`, `apps/core/management/commands/` |
| What is in a request in the logs | JSON logs with `request_id`, redacted | `docs/dev/observability.md` |
| What a customer's record holds | `export_customer_data` in `apps/compliance/gdpr.py` (staff use, audited) | `apps/compliance/gdpr.py` |
| Who the processors are | Sub-processor register | `apps/compliance/subprocessors.py` |

Not built yet:

- A tool that lists all people whose data a given object, table or time window touched: not
  built yet (no task; proposed in the PR that adds this runbook). Today the incident lead builds
  the list with ad hoc, read-only queries and writes down the query.
- Detection of exfiltration from the database host: not built yet (OPS.6 covers application
  anomalies only).

## 2. Score the risk

Use a simple table and keep the reasoning in the breach record. The scoring method is to be
confirmed by counsel (the EDPB guidelines on breach notification are the reference).

| Factor | Lower risk | Higher risk |
|---|---|---|
| Kind of data | Public or pseudonymous | Identity, address, IBAN, tax code, identity documents, passwords |
| Protection | Encrypted and the key is safe | Clear text, or the key was exposed |
| Volume | A few people | Many people |
| Reach | Seen by one trusted party | Published or taken by an attacker |
| Harm | Little | Fraud, identity theft, financial loss, harassment |
| Special people | None | Minors or vulnerable people |

Outcomes (to be confirmed by counsel):

- **No risk**: no notice. Record the decision and the reasons.
- **Risk**: notify the authority within 72 hours.
- **High risk**: notify the authority and the people concerned.

The decision belongs to the owner, on the advice of the DPO or legal counsel. The incident lead
gives the facts. Do not decide alone.

## 3. Notice to the authority

The authority has its own online form and procedure. Use it. The address and the portal details
are in the private operations notes. To be confirmed by counsel: whether one notice or a first
notice plus follow-ups is used.

The notice must hold (article 33(3), to be confirmed by counsel):

1. The nature of the breach, with the kinds and approximate numbers of people and records.
2. The name and contact of the DPO or the contact point.
3. The likely consequences.
4. The measures taken or proposed, including steps to limit the harm.

Steps:

1. The incident lead writes the facts. The DPO or counsel writes the notice.
2. The owner approves it.
3. Send it. Save the confirmation and the time (UTC) in the breach record.
4. Send follow-ups when new facts arrive. Keep the dates.

## 4. Notice to the people concerned

Only if the risk is high, or if the authority orders it. To be confirmed by counsel, including
the cases where no notice is needed (data was encrypted, later measures removed the risk, or it
would take disproportionate effort and a public statement is used instead).

The text is drafted by counsel. It must be in plain language and say (article 34(2)):

1. What happened.
2. The contact point.
3. The likely consequences.
4. What we did, and what the person can do (for example, change the password, watch for phishing).

Do not put detail in the text that helps an attacker. Do not put marketing in it.

How to send it with mechanisms that exist today:

- Customers and vendors with an account: transactional e-mail through the outbox
  ([transactional e-mail](../../dev/transactional-email.md)). A breach notice is a service message,
  so no marketing consent is needed. To be confirmed by counsel.
- Force a password change: the platform owner's panic button ends every session
  (`end_all_sessions`), and the password reset flow is available to customers. The breached
  password check (CORE.28) refuses known-leaked passwords on change.
- A bulk "send this notice to this list of people" tool: not built yet (no task; proposed in the PR
  that adds this runbook). Today a developer sends it as a reviewed one-off command with
  `dry_run`, following the repository rule for mutating services.
- A public notice on the website: not built yet (no task). The owner decides the channel.

## 5. Processors, vendors and other parties

- **Processors**: a processor that finds a breach must tell us without undue delay. If the breach
  is in their systems, ask for their facts in writing and keep them in the breach record.
  To be confirmed by counsel: what the data processing agreements say about timing.
- **Vendors**: vendors are controllers for the data they get for fulfilling orders. If the
  breach touches data they hold or data we gave them, tell them. Counsel decides how and when.
- **Payment provider**: if payment data or keys are involved, use the provider's own security
  contact right away. The platform does not store card numbers.
- **Police**: the owner decides on a report, with counsel.

## 6. The breach record

Article 33(5) asks for a record of every breach: the facts, the effects and the remedial action.
Keep it in the private incident folder, one file per breach, never in a public issue or in
this repository.

Template:

```
Breach record
Reference:
Time of awareness (UTC):            Reported by (role):
Time the breach started / ended (UTC):
What happened:
Data and systems affected:
People affected (groups, numbers, countries):
Encryption and key status:
Containment steps with times (UTC):
Risk score and reasons:
Decision on the authority (notify / not, who decided, time):
Decision on people (notify / not, who decided, time):
Notices sent (what, to whom, time, confirmation reference):
Remedial action and follow-up tasks (backlog IDs):
Closed on (UTC):
```

A register that is searchable and linked to the audit log: not built yet (no task; proposed in
the PR that adds this runbook). The record is a file for now.

## 7. After the breach

1. Review within 5 working days (incident runbook).
2. Fix the cause. Add a backlog row for each fix.
3. Check whether the record of processing activities or the privacy policy needs a change.
   They are part of CMP.4 and CMP.31.
4. Rehearse this runbook once a year and after each change to it. A drill is a table-top
   exercise with the owner and the DPO or counsel. To be confirmed by counsel.

## Gaps found while writing this runbook

| Gap | Status |
|---|---|
| Breach register linked to the audit log | not built yet (no task) |
| Tool to list the people affected by an object or time window | not built yet (no task) |
| Bulk notice sender with `dry_run` and an audit entry | not built yet (no task) |
| Restore procedure, needed when data was altered or destroyed | not built yet (OPS.1) |
| Anomaly alerts for exports and logins | not built yet (OPS.6) |
| Data processing agreement terms on notification timing | to be confirmed by counsel |

## Questions for the owner and counsel

1. Who decides to notify the authority: the owner on the advice of the DPO or counsel?
2. Is a DPO required, or is counsel the contact point? Who is named in the notice?
3. Is the platform the controller for all the data in a breach, or joint controller or processor
   for some of it (vendor data)?
4. Wording of the notice to the authority and of the notice to people, in the five languages
   of the site.
5. The deadline rules: when "aware" starts, how to count weekends, and the phased notice.
6. Is a breach notice a service message, so that it may be sent without marketing consent?
7. Should the platform keep the breach register in the application (a new task)?
