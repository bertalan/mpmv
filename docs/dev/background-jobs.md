# Background jobs and schedules

Background jobs, cron schedules, retries and locks run on PostgreSQL with
[Procrastinate](https://procrastinate.readthedocs.io/) ([ADR-0004](../adr/0004-task-queue.md),
backlog ARC.9). Application code never imports Procrastinate: it goes through
`apps.core.tasks`, and an import-linter contract (`make imports`) rejects any other import.

## Running the worker locally

```sh
make db       # local PostgreSQL (Apple container)
make worker   # applies migrations, then runs `manage.py procrastinate worker`
```

The worker runs queued jobs and, in the same process, the scheduler that queues periodic jobs.
Stop it with Ctrl+C: it finishes the running job first. Within five minutes of starting, the
`core.heartbeat` job runs and the worker logs a line such as
`core.heartbeat beat 1 for the 2026-11-07T10:05:00+01:00 tick`.

Where to look:

- **Admin**: *Procrastinate → Jobs* lists every job with its status, attempts and events
  (read-only).
- **Database**: the `core_heartbeat` row named `core.heartbeat` holds the number of beats and
  the time of the last one; monitoring can alert when it gets old.
- **CLI**: `uv run python manage.py procrastinate healthchecks` checks the connection and the
  queue tables; `uv run python manage.py procrastinate --help` lists the other commands.

STAGE and LIVE run the same command in a dedicated `worker` container (ARC.5, [ADR-0007](../adr/0007-hosting-hetzner-self-managed-postgres.md)).

## Declaring a job

Jobs live in `apps/<app>/tasks.py`; the worker imports the `tasks` module of every installed
app. Names are stable identifiers, `<app>.<job>`, because they are stored in queued rows.

```python
from apps.core.tasks import enqueue, locked, periodic, task

from . import services


@periodic("30 7 * * *")  # 07:30 Europe/Rome, summer and winter time
@locked()  # never overlaps itself, never piles up
@task("ingest.stock")
def sync_stock(timestamp: int) -> None:
    services.sync_stock(dry_run=False)


@task("orders.send_confirmation")
def send_confirmation(order_id: int) -> None: ...


# In a service, inside the transaction that creates the order:
enqueue(send_confirmation, order_id=order.pk)
```

Rules:

- **Thin jobs.** A job is an adapter like a view or a management command: it calls a service,
  which holds the logic, the dry-run and the audit.
- **JSON arguments.** Pass ids and plain values, never model instances.
- **Transactions.** `enqueue` writes the job in the caller's transaction: if it rolls back, the
  job is never queued, and a job never runs before its data is committed.
- **Idempotent jobs.** A job can run more than once (retry after a crash, manual replay).

## Schedules

`@periodic(cron)` reads the cron expression as wall-clock time in the operator's business time
zone (ARC.27: `scheduler_tz()` reads `business_tz()` once per worker process, so a change applies
after a worker restart; Europe/Rome on STAGE and LIVE), so `30 7 * * *` stays at 07:30 across
daylight saving time changes; Procrastinate
alone would read it in UTC. The job receives `timestamp`, the Unix time of the tick. Each tick
is queued once even with several workers. A worker that starts within 10 minutes of a missed
tick still queues it; older ticks are skipped. `schedules()` lists what the scheduler sees, and
`Schedule.ticks(since, until)` lists the ticks it would queue in a period.

Jobs on `main` today (cron in Europe/Rome; a new job adds its row here):

| Job | Schedule | Retry | What it does |
|---|---|---|---|
| `core.heartbeat` | `*/5 * * * *` | none | Counts a beat in `core_heartbeat`, so monitoring sees the worker is alive (ARC.9) |
| `core.purge_throttles` | `17 4 * * *` | none | Deletes throttle counters whose lock and quiet period are over (CORE.5; also CORE.20 blocks) |
| `api.purge_refused_keys` | `22 4 * * *` | none | Deletes refused-key rows older than the window, of every IP (CORE.20) |
| `api.purge_mutation_log` | `12 4 * * *` | none | Deletes API mutation log rows older than 12 months; in batches of 2,000, each in its own transaction, at most 500 batches per run (the next night continues); one `api.mutation_log.retention_purged` audit entry with the count and cutoff per run; the table's trigger refuses any younger row (CORE.29, CMP.4) |
| `accounts.clear_sessions` | `37 4 * * *` | none | `clearsessions`: deletes expired sessions and the session index rows left without a live session (CORE.24) |
| `core.purge_geocode_cache` | `27 4 * * *` | none | Deletes geocoding cache entries past their 180 days (EVT.12) |
| `tax.check_profile_consistency` | `41 5 * * *` | none | Logs current tax profiles that disagree with the vendor's fiscal regime (TAX.2) |
| `vendors.check_establishments` | `47 5 * * *` | none | Logs active vendors established outside the allowed vendor countries (CMP.13); suspends nobody |
| `vendors.purge_unconfirmed_applications` | `23 * * * *` | none | Deletes "Sell with us" applications nobody confirmed (account, applicant vendor, memberships) `VENDOR_APPLICATION_RETENTION_DAYS` (3) days after the request; audited by count only, one entry per batch of 200; each row is locked and re-checked before deletion, so a confirming applicant is never deleted; a deletion can lag the 3 days by up to an hour (VEN.22, D-24) |
| `vendors.purge_retained_logos` | `53 3 * * *` | none | Deletes the previous logo files kept for a staff revert once `VENDOR_LOGO_REVIEW_DAYS` (14) days have passed since the change, unless staff confirmed, reverted or already purged it or a vendor uses the file now; one `vendor.logo_purged` audit entry per file (CORE.9, owner decision Q1) |
| `vendors.remind_unconfirmed_applications` | `41 * * * *` | none | Sends the one reminder (with the confirmation and cancel links) `VENDOR_APPLICATION_REMINDER_HOURS` (48) hours after the request of an unconfirmed "Sell with us" application; exactly one, idempotent, batches of 200 with a lock and re-check per row (VEN.22, D-24) |
| `cms.publish_scheduled` | `*/5 * * * *` | none | Publishes pages whose go-live has come and unpublishes expired ones (Wagtail's `publish_scheduled`), so scheduled blog articles appear on time (CMS.3) |
| `cms.purge_form_submissions` | `33 4 * * *` | none | Deletes the submissions of every form page older than the page's own retention (`retention_days`, 1 to 365, default 90); idempotent; one `cms.form_submissions_purged` audit entry per page, counts only (CMS.13) |
| `cms.purge_page_revisions` | `7 4 * * *` | none | Deletes page revisions older than 12 months beyond each page's latest 10; never the live, latest, scheduled or workflow-held revision, never snippet revisions; batches of 500; idempotent; one `cms.revision.retention_purged` audit entry per run, counts only. The same rule runs by hand with `manage.py purge_page_revisions [--dry-run] [--batch-size N]` (CMS.18) |
| `cart.shipping_health_report` | `40 4 * * *` | none | Runs the seven shipping health checks (SHP.8) and, only when a check finds something, enqueues one email a day to the staff alert address (idempotency key per business date); changes nothing |
| `compliance.flag_overdue_safety_cases` | `5 * * * *` | none | Alerts staff about each open GPSR safety case past its working-day deadline: an error in the log, one email to the operator's compliance address (else its support address) and an audit entry (CMP.3). Each case is flagged once (`overdue_alerted_at`), so reruns send nothing new |
| `compliance.apply_due_terminations` | `10 * * * *` | none | Closes each vendor whose notice of termination has run out (`effective_at` reached, never earlier) through the vendor closure service and marks the notice applied; a vendor already closed just has its notice marked applied (CMP.5 part 4, P2B art. 4) |
| `compliance.run_retention` | `45 3 * * *` | none | The retention lifecycle (CMP.4, D-29, D-30): orders past their active phase go to `restricted_tax_only`, past `tax_retention_until` to `anonymized`, pending account erasures complete; through the ORD.2 scrub services, one `compliance.retention_run` audit entry with counts only |
| `compliance.check_published_gpsr` | `15 3 * * *` | none | Logs one error per published product whose GPSR data is incomplete and enqueues at most one email a day to the staff alert address (idempotency key per business date) (CMP.3); unpublishes nothing |
| `compliance.swiss_counter_alerts` | `30 4 * * *` | none | Records and emails (platform owners and the staff alert address) the 70% and 90% levels of the Swiss small-consignment counter once per year and level (`SwissCounterAlert`, unique on year and level), so a rerun sends nothing new (CMP.15, article 20a MWSTG) |
| `fitment.cleanup_inactive_garage_profiles` | `20 4 * * *` | none | The 24-month garage cleanup (FIT.5 3/3, spec 17 §17.4.5): one service email per customer 30 days before the limit (`inactivity_notice_at` marks the profiles), then deletes each profile whose limit and 30-day notice period have both passed; `dry_run` aware, audited without the profile name |
| `ingest.publish_ready_drafts` | `*/15 * * * *` | none (the next tick retries) | Scheduled publication (ING.7): publishes the `ready` product drafts (EN only, D-18 bis) of every active source with `write_enabled` and an active vendor, through `catalog.services`, at most 200 per run; a draft the catalog refuses for good (publication rule, row error, retired product) moves to `needs_review` with the reason audited (`ingest.draft.needs_review`), so it cannot starve the batch; a draft that raises anything else is logged, counted as failed and moved to `needs_review` the same way, and the task never raises; one a person changed meanwhile is left alone; audited as `ingest.draft.published` |
| `ingest.stock_sync` | `30 8 * * *` | none | Applies each active supplier source's stock (ING.8): exact quantity, a 404 sets 0 and keeps the page published, stale data opens a review item and is never applied; a dry run unless the source's write flag is on; one `ImportRun` per source, always closed `succeeded` or `failed` (a failing source rolls back and never stops the next one); runs after the scrape (about 06:20 UTC, spec 08) so a late scrape is not read as stale; retries: none, the next day's run retries |
| `ingest.price_sync` | `0 9 * * *` | none | Applies each active supplier source's prices as net prices (ING.8, VAT rate from the tax engine); a change above 15 percent, a sale and stale data open a review item and write nothing; a dry run unless the source's write flag is on; same failure handling and no retries as the stock job (runs half an hour later) |
| `ingest.daily_report` | `10 0 * * *` | none | Emails the staff alert address (`OPS_ALERT_EMAIL`, else the support address) the import report of the business day that just ended (ING.10): runs, failures and errors per source, review items opened and still open, stale and missing items, identity anomalies; a source that cannot be read is named and the others still go out; once per day (outbox idempotency key), audit `ingest.daily_report.sent`; the same report is on the admin page `ingest/importrun/daily-report/`; never raises |
| `payments.sweep_stray_captures` | `13 3 * * *` | none | The stray-payment alerts (PAY.4, owner decisions 2026-11-21): closes each open alert flagged 14 or more days ago only when the provider confirms a refund of the whole payment amount (`payments.payment.stray_closed`, by `auto`); for the others of that age it sends support one reminder a day (`payments:stray-capture-reminder`, audited `payments.payment.stray_reminded` with the date), so a rerun sends nothing new; younger alerts are left alone; an unreadable provider counts as no refund |
| `payments.refund_pending_duplicates` | `*/10 * * * *` | none | Refunds the duplicate payments whose refund failed or was lost (PAY.4); the sweep behind `payments.refund_duplicate_payment` |
| `ledger.settle_pending_payments` | `*/10 * * * *` | none | Posts and transfers whatever a paid order still lacks: failed transfers, a vendor whose account became ready, a posting that was blocked and fixed (PAY.3); idempotent |
| `ledger.retry_pending_refund_reversals` | `*/10 * * * *` | none | Submits each amendment refund the provider has not taken yet (ORD.20), then retries the transfer reversal of each refund already paid out to the buyer (PAY.4), under the same idempotency key; each sweep on its own, so one failing never blocks the other |
| `ledger.alert_refunds_near_due` | `0 * * * *` | none | Alerts staff for each amendment refund the provider has not confirmed 4 days before its 14-day `due_by` (ORD.20); one email per refund and repeat window |
| `orders.discard_idle_amendment_drafts` | `*/5 * * * *` | none | Discards the amendment drafts idle for an hour (ORD.20, spec 07 Concurrency), so a forgotten draft never blocks its package; idempotent |
| `orders.send_payment_incomplete_notices` | `*/5 * * * *` | none | Queues the one payment-incomplete service message (PRM.11) for each order still awaiting payment inside its 15 to 60 minute window; the outbox key makes a rerun send nothing twice |
| `events.review_digest` | `30 8 * * *` | none | Emails the event moderators the events awaiting review (EVT.11); nothing while the queue is empty, at most one a day per moderator |
| `ledger.reconcile_with_provider` | `43 3 * * *` | none | The nightly ledger reconciliation (VEN.8, spec 04 flow 5): matches the ledger's transfers and reversals with the provider's for the business days since the last run (yesterday on the first run), stores a `ReconciliationRun` with its anomalies (`ledger.reconciliation_run`) and alerts staff (`ledger:reconciliation:<provider>:<date>`) when any differ; a provider that cannot be read alerts `ledger:reconciliation-failed:<provider>` and the next night catches up; a rerun of the same window does nothing; skipped with a warning while the provider cannot list its movements |
| `core.render_image` | on demand | default backoff | Makes the AVIF, WebP and JPEG renditions of one preset group of one `MediaImage` (argument `group`: `hero`, `content` = content and gallery, `card`, `thumb` = the cart line thumbnail (ORD.40; `backfill_renditions` queues it for older images), `logo`, `extras` = the gallery carousel and blog operations; no `group` = all groups, for jobs queued before the split); queued one job per group, hero first, so a large original is not decoded and encoded about 46 times in one job; queued by a `post_save` receiver when the file is new or replaced (not for fixture loads, saves without `file`, or unchanged files), in the saving transaction, with queueing lock `core.render_image:<pk>:<group>` so one job per image and group waits at a time (CMS, import, seed, product and logo images); a corrupt, oversized or missing file is logged, recorded, alerted once and fails the job at once (`PermanentJobError`, no retries); any other failure is retried, and after the last retry the error is recorded and one alert is raised (`apps.core.alerts`); a rendition that exists is reused, so a rerun is safe. Staff see the images without renditions and the failed jobs, and retry a group, at Images > Image renditions in the Wagtail admin (CAT.24) |
| `ingest.images` | on demand | default backoff; a permanent error (undecodable batch, not an images run, no fetcher) fails at once | Imports the photos of a batch of products for one queued `images` `ImportRun` (ING.6): fetches each photo through the server-chosen fetcher, licence-tags it, and for a `full` entry retires the product's source photos no longer offered; a finished run is left alone and a half-done run resumes after its last finished product; when the last retry fails the run is closed `failed` and one alert is raised |
| `core.send_email` | on demand | 5 retries, 1 min doubling to 1 h | Sends one outbox email ([transactional-email.md](transactional-email.md), ARC.16) |
| `tax.recheck_vat_number` | on demand | 8 retries, 1 min doubling to 1 h | Asks VIES again about a VAT number while VIES is down (TAX.5) |
| `accounts.send_activation_link` | on demand | none | Behind a self-service activation request (CORE.19): the lookup, the limit, the link and the email; the address travels sealed (encrypted), so no plain address sits in the queue |
| `accounts.send_password_reset` | on demand | none | Behind a password reset request (CORE.33): the lookup, the limit, the link and the email; the address travels sealed (encrypted), so no plain address sits in the queue |
| `ledger.transfer_payment` | on demand | none | Queued in the transaction that marks an order paid (PAY.3): sends each vendor's transfer; a provider failure is audited and left to `ledger.settle_pending_payments` |
| `payments.refund_duplicate_payment` | on demand | none | Queued in the webhook transaction that flagged a duplicate payment (PAY.4): refunds it in full; a provider failure is audited and left to `payments.refund_pending_duplicates` |
| `fitment.fail_stalled_csv_imports` | `*/10 * * * *` | none (the next tick retries) | Marks failed, removing file and staged rows, each CSV check with no progress for 30 minutes (`csv_import.STALLED_AFTER`), so a shop can upload again after a killed worker; audited `fitment.csv.check_failed`; idempotent |
| `fitment.check_csv_import` | on demand | none | Checks an uploaded fitment CSV (FIT.4, spec 17 §17.3.3), queued by the Manager import page with the stored file: checks the uploader's vendor rights again, stages the rows, empties the stored file and writes the dry-run report (products created and updated, fitment rows removed, lines to review); queued once per batch, with no run lock (a killed worker would hold it for good); a second run changes nothing; on error the import is marked failed and its staged rows removed |
| `fitment.apply_csv_batch` | on demand | none | Applies a staged fitment CSV batch of more than 2000 rows for a shop (FIT.4, spec 17 §17.3.3), queued by the Manager import page: checks the uploader's vendor rights again at run time (a member removed meanwhile writes nothing), claims the ready rows (`applying`) so a second apply writes nothing, then writes and commits one product at a time through `set_product_fitment`; the outcome is on the staged rows and in the audit trail |

The two daylight saving time nights follow cron's rules:

- **Spring** (02:00-02:59 does not exist): ticks in that hour run at 03:00, late but not lost.
- **Autumn** (02:00-02:59 happens twice): a schedule that names its hours, such as
  `30 2 * * *`, `0 1-3 * * *` or `0 */2 * * *`, fires on the first pass only, so a nightly job
  never runs twice. A schedule whose hour field is `*`, such as `*/5 * * * *`, follows real
  time and fires on both passes.

## Retries

Failed jobs are retried with exponential backoff: by default 5 retries after 30 s, 1, 2, 4 and
8 minutes (`DEFAULT_RETRY`). Pass `retry=Retry(...)` to `@task` to change it, or
`retry=NO_RETRY` for jobs that are better skipped than repeated, such as the heartbeat. After
the last retry the job stays `failed` in the admin.

## Locks

`@locked()` sets both locks of Procrastinate to the job name (or the key you pass):

- **lock**: two jobs with the same key never run at the same time; a job queued while another
  runs waits for it to finish;
- **queueing lock**: while one job with the key is waiting, `enqueue` and the scheduler do not
  queue another; `enqueue` returns `None` instead of a job id.

`enqueue(job, queueing_lock=key, ...)` sets only the queueing lock on one call (no run-time lock),
for example one waiting job per object: `core.render_image` uses `core.render_image:<image pk>:<group>`.

Use a narrower key for per-object exclusivity, for example `@locked("ingest.stock:vendor-a")`
on a job declared per source.

## Testing jobs

Integration tests run the worker in the test process with
`run_worker(wait=False, scheduler=False)`: it runs the jobs that are due and returns.
`defer_periodic(at)` queues the periodic jobs due at a given instant, as the scheduler does.
The worker uses its own database connections, so these tests are transactional
(`@pytest.mark.django_db(transaction=True)`) and empty the queue tables, which Django does not
manage, before and after each test. See `apps/core/tests/integration/test_tasks.py`.
