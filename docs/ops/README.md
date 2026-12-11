# Operations runbooks (OPS.3)

Step-by-step guides for the people who run the platform: the owner, the on-call developer and
the data protection contact (DPO or legal counsel). Developer guides are in [../dev](../dev/).

The pages hold no server names, addresses, keys or contact details. Those live in the private
operations notes. Roles stand in for names.

| Runbook | Status | Use it when |
|---|---|---|
| [Incident response](runbooks/incident-response.md) | slice 1 | Something is broken, attacked or leaking, and you need a first hour plan |
| [Personal data breach](runbooks/personal-data-breach.md) | slice 1, draft for counsel | Personal data may have been lost, altered, disclosed or reached by someone who should not have it (GDPR articles 33 and 34, 72 hour clock) |
| [Payouts](runbooks/payouts.md) | slice 2, draft | A vendor payout or transfer fails or must be checked |
| [Rate updates](runbooks/rate-updates.md) | slice 2, draft | Tax, shipping or commission rates change |
| [Vendor onboarding](runbooks/vendor-onboarding.md) | slice 2, draft | A new vendor joins or a claim must be handled |

Rules for these pages:

- Name only mechanisms that exist. Write other steps as plain procedures.
- Legal wording and deadlines are marked "to be confirmed by counsel" until counsel has signed
  them off.
- Every runbook starts with a checklist.
