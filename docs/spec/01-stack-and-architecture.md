# 01 — Stack and architecture

## 1.1 Evaluation of the Python alternatives

Criteria: fit with the domain (multivendor, per-vendor VAT, shipping by zone/weight, quotes,
split payment), cost of running it (components to keep in production, updates), development
speed, multilingual CMS and SEO.

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **A. Django + custom commerce + Wagtail (content and backoffice)** | Full control over the domain; one language and one deploy; Wagtail provides CMS, StreamField, images with renditions, page i18n, a modern admin; Postgres for everything | Commerce (cart, orders, payments) has to be written, but it is the small part | **Recommended** |
| B. Saleor (headless GraphQL) | Complete commerce, multi-channel, well maintained | No native multivendor; needs a separate frontend (Next.js): **two stacks**; custom VAT and shipping still have to be written as plugins or external apps; extra components (Celery, Redis) | Oversized and more expensive to run |
| C. django-oscar | Mature Django commerce, "partner" concept | Customization by forking apps; dated architecture; multivendor is partial; tax and shipping must be rewritten anyway | Adaptation cost exceeds the benefit |
| D. Wagtail at the center (August plan) | A single admin | Modeling products and orders as Wagtail pages is unnatural; tying the domain to the CMS complicates tests and API | Wagtail yes, but at the edges |
| E. "Turnkey" Python multivendor framework | — | None mature and maintained in 2026 (e.g. Shuup effectively stalled) | Rejected |

**Recommendation.** The hard domain (VAT, shipping, quotes, split) is already custom today and
would remain so with any framework. At the marketplace's scale (dozens of vendors, thousands of products,
dozens of orders per day) a lean commerce core in Django costs less than a generic framework
that has to be bent. Wagtail is used where it excels: pages, blog, taxonomy landing pages, vendor storefronts,
image management and staff backoffice.

## 1.2 Proposed stack

| Layer | Choice | Notes |
|---|---|---|
| Language | Python 3.13+ | The current pipelines run on 3.11: easy alignment |
| Framework | **Django 6.1**, upgrading to **6.2 LTS** (expected April 2027) before go-live | Decided in ADR-0001 (D-11). From 6.0 the task framework and CSP are built in |
| CMS and backoffice | **Wagtail** (latest LTS) | Pages, blog, images, snippets; ViewSets for the staff admin |
| DB | **PostgreSQL 17** | Single datastore: data, queues, full-text and trigram search, session cache |
| API | **django-ninja** (Pydantic schemas) | The pipelines already use Pydantic: shared contracts |
| Async tasks and cron | **Procrastinate** (PostgreSQL queue, periodic tasks, locks) behind `apps.core.tasks` | No Redis or Celery. Decided in ADR-0004 |
| Frontend | Django templates + **HTMX** + minimal Alpine.js; CSS with a lightweight build | No SPA; accessible (EAA) and fast; themes with design tokens, see [14](14-frontend-themes.md) |
| Search | Postgres FTS + `pg_trgm` (SKU prefix, typos) | Wagtail search backend on Postgres |
| Media | Hetzner Object Storage (S3 compatible, EU) + CDN (Cloudflare already in use); private buckets and signed URLs for documents | WebP/AVIF renditions generated in the platform |
| Payments | Stripe Connect (Express), behind a `PaymentGateway` interface | See [07](07-cart-orders-payments.md) |
| Email | EU transactional provider via API (SMTP as fallback) behind an `EmailSender` interface, sent through an outbox on the task queue (ARC.16) | Per-language templates; provider choice pending (owner question Q-48), wired on STAGE/LIVE in ARC.19 |
| Antibot | Cloudflare Turnstile | Already in use |
| Container | OCI images from a `Containerfile`; locally **Apple `container`** (Containerization framework, macOS 26), no Docker Desktop | `container` 1.0 has no compose: local orchestration via scripts/Makefile |
| Deploy | Same OCI images on a Hetzner Cloud VPS (EU, x86) under Podman Quadlets (app, worker, Caddy) + self-managed PostgreSQL 17 on a dedicated database VPS on the private network | Versioned images, rollback by tag. Decided in ADR-0007 (D-12), which supersedes ADR-0005 |
| Quality | ruff, mypy, pytest-django, coverage, pip-audit, secret scanning | See [12](12-security-infra-operations.md) |
| Testing | TDD; three suites: unit (pure functions), integration (real Django + PostgreSQL, no mocks), e2e (Playwright on a live server, screenshots) | [ADR-0006](../adr/0006-testing-strategy.md) |
| Observability | JSON logs + error tracking (Sentry or self-hosted GlitchTip) + healthcheck | |

## 1.3 Architecture: modular monolith

A single Django project, one app per *bounded context*. The logic lives in **services** (`services.py`)
and **pure functions** (`engine.py`). Views, APIs, commands and the MCP server are thin
adapters on top of the same services.

```
mpmv/                     # settings (base/dev/stage/live), urls, asgi/wsgi
apps/
  core/                   # base model, Money, Country, PlatformOperator, AuditLog, FeatureFlag, Geocoder, map tile proxy
  accounts/               # User, roles, MFA, sessions
  vendors/                # Vendor, VendorMember, VendorPlan, KYC/DAC7 documents, policies
  catalog/                # Product, Variant, translations, navigation taxonomies, attributes, media, redirects
  tax/                    # TaxRate, VendorTaxProfile, tax engine (resolve_tax)
  shipping/               # Carrier, Zone, VendorRate, weight bands, calculator, health, simulator
  cart/                   # Cart, CartLine, checkout service
  orders/                 # Order, VendorOrder, lines, snapshots, state machine, quotes
  payments/               # gateway interface, Stripe Connect, webhooks
  ledger/                 # LedgerEntry, commissions, payouts, reconciliation
  ingest/                 # supplier sources, adapters, staging, catalog upsert
  cms/                    # Wagtail pages: Home, Standard, Blog, Taxonomy landing, Vendor storefront, Legal
  fitment/                # D-38 proposal: fitment scheme and nodes, product fitment, matching engine, garage profiles (spec 17)
  events/                 # EventIndexPage and EventPage (Wagtail), recurrence, moderation, RSS/ICS feeds, maps (spec 15)
  themes/                 # theme registry, theme-aware template loader, design tokens (spec 14); theme files in themes/<slug>/
  trust/                  # TrustRules, VendorTrustSnapshot, the pure badge engine (spec 16)
  seo/                    # sitemap, JSON-LD, Google/Meta feeds, llms.txt, robots
  compliance/             # DAC7, GPSR, GDPR requests, DSA reports, withdrawal
  api/                    # django-ninja router /api/v1
  mcp/                    # MCP server: tools on top of the services
  manager/                # the Manager backoffice: shop and platform spaces, setup wizard views (adapter, spec 02)
```

### Dependency rules between apps

```mermaid
flowchart TD
  core --> accounts
  core --> themes
  core --> vendors
  themes -.pure palette functions, THM.11.-> vendors
  accounts --> vendors
  vendors --> catalog
  vendors --> tax
  vendors --> shipping
  catalog --> cart
  catalog --> cms
  tax --> cart
  shipping --> cart
  cart --> orders
  orders --> payments
  orders --> ledger
  payments --> ledger
  catalog --> ingest
  catalog --> seo
  cms --> seo
  catalog --> events
  accounts --> fitment
  catalog --> fitment
  fitment --> cms
  fitment --> events
  fitment --> seo
  ingest --> fitment
  cms --> events
  events --> seo
  events --> compliance
  orders --> compliance
  vendors --> trust
  orders --> trust
  trust --> seo
  trust -.snapshots.-> manager
  ledger --> compliance
  api -.adapter.-> orders & catalog & ingest & shipping & tax & events
  mcp -.adapter.-> api
  manager -.adapter.-> orders & catalog & ingest & shipping & tax & events & ledger & compliance
```

- An arrow `A → B` means that **B may import A**, never the other way round.
- `tax` and `shipping` do not know about `orders`: they receive a *context* (dataclass) and return a
  *decision*. This keeps them testable in isolation.
- `api`, `mcp` and `manager` contain no logic: they call the services.
- `events` sits one layer above `catalog` and `cms` ([15](15-events.md)); `shipping`, `cart`,
  `orders`, `catalog` and `cms` never import `events`. Vendor holiday closures are a vendor setting
  (VEN.20): the `shipping` service reads them and passes them to the shipping engine as data
  (`ClosedPeriod`), and `cart` gets the dispatch date from `shipping`.
- An import-linter rule in CI enforces the graph.

### Cross-cutting conventions

| Area | Rule |
|---|---|
| Money | `Decimal` with 2 decimal places in the DB (`MoneyField` = `DecimalField(12,2)`), internal calculations to 4 decimal places, `ROUND_HALF_UP` rounding **per line**; explicit currency: EUR, from the single constant `CURRENCY` in `apps/core/money.py` (every module imports it, never a `"EUR"` literal); amounts shown through the one money formatter, always with their currency (owner decision 2026-12-07, [19](19-multi-currency.md), CUR.1 to CUR.3) |
| Countries | ISO 3166-1 alpha-2 (`GR`, not `EL`); EU special territories modeled (see [05](05-tax.md)) |
| Platform operator | Country, VAT number, regime, commission VAT mode and DAC7 authority come from the versioned `PlatformOperator` (`apps.core.services.current_operator(at)`); never a literal such as `"IT"` in application code (guarded by `tests/unit/test_no_platform_country_literal.py`; tests and migrations excluded) |
| Identifiers | Internal `bigint` PK; UUID `public_id` for APIs and technical URLs; orders, ledger, stock, carts, feeds and URLs reference the internal identity. The vendor SKU is a label: unique per vendor on its match key, used only to match imports ([03](03-catalog.md)) |
| History | Configuration tables with `valid_from` / `valid_to`; orders store snapshots, not live references |
| Dry-run | Every mutating service accepts `dry_run=True` and returns a `ChangeSet` (diff), or takes its caller's `ChangeSet`; the only exceptions are listed under [Dry-run exceptions](#dry-run-exceptions) (guarded by `tests/unit/test_dry_run_guard.py`) |
| Audit | Every sensitive mutation writes an `AuditLog` (who, what, before/after, from where) |
| Languages | Order EN (primary, source) → IT → DE → FR → ES → later languages; all five at go-live for interface text, visitor content in EN only until after go-live, except the existing IT texts migrated from the current site and vendor-authored events, written in any enabled language (D-18, [15](15-events.md)); languages are configuration; no hardcoded text in templates |
| Time | UTC in the DB; Europe/Rome for cron jobs and documents |
| Field help | Every field that an editor, vendor or staff member fills in (Wagtail page and snippet panels, StreamField blocks, Manager forms, Django admin) has a `help_text` (or the form field's `help_text`) that says what to enter, why it matters and an example or a limit, in one or two sentences of plain words a non-technical vendor understands, with no jargon. A required field says what happens if it is left empty. The text is translatable and the Italian catalog has it (owner request of 2026-11-11; rule applied by ARC.30, backfilled by ARC.31; the CMS panels also follow it, see [10](10-content-seo-ai.md)). Self-explanatory fields (for example a page title) are on a short, reviewed allow-list. Italian help texts use the informal "tu"; the vendor-facing word for a catalog term is "categoria o etichetta" in Italian and "category or tag" in English, never the internal word for the term (owner, 2026-11-11) |
| Pure engines | `apps.*.engine` modules import no Django, no `models` and no `services` module (import-linter contract, ARC.18); the pure Django helpers they need come through `apps.core.text` |

### Dry-run exceptions

Owner decision Q-18 accepts four kinds of mutating service without `dry_run`: telemetry,
throttle counters, one-time code consumption and migration hooks. A preview makes no sense for
them, because the write is the point of the call or the call consumes something that cannot be
replayed. Two more kinds keep the list honest: *rolled back* (the service runs inside a
transaction that is always rolled back, so nothing is kept) and *follow-up* (a real mutating
service that should take `dry_run` and return a `ChangeSet` but does not yet; each is an open
debt, not an accepted design). The guard scans every module under `apps/<app>/`, sub-packages
included, except engines, views, admin, forms, URLs, app config, system checks, models,
migrations, tests, management commands and template tags. It sees direct ORM writes only, not a
write made through another module's service. The guard test `tests/unit/test_dry_run_guard.py`
names the same services and fails when a new mutating service has neither `dry_run` nor a place
in this table (ARC.18).

| Service | Category | Reason |
|---|---|---|
| `apps.accounts.services.start_totp_enrolment` | one-time code | Creates the pending device with a fresh secret; a preview would issue one too |
| `apps.accounts.services.confirm_totp_device` | one-time code | Verifying the code consumes it |
| `apps.accounts.services.use_recovery_code` | one-time code | Verifying a recovery code consumes it |
| `apps.accounts.services.register_passkey` | one-time code | Stores a registration whose one-time WebAuthn challenge is already spent |
| `apps.accounts.services.authenticate_passkey` | one-time code | Spends the one-time WebAuthn challenge and advances the signature counter |
| `apps.accounts.services.issue_action_token` | one-time code | Issues a single-use link; recording its generation is what revokes the older links |
| `apps.accounts.services.redeem_action_token` | one-time code | Spends the single sign-in use of a secure action link (CORE.15) |
| `apps.accounts.services.enrol_totp_key` | one-time code | Stores an authenticator key whose first code was just checked (VEN.24 claim page) |
| `apps.accounts.services.spend_email_bound_link` | one-time code | Spends the single use of an email-bound secure action link (VEN.24) |
| `apps.accounts.services.spend_session_free_link` | one-time code | Spends the single use of a session-free secure action link (CORE.33 password reset) |
| `apps.api.services.authenticate` | telemetry | Records when an API key was last used |
| `apps.api.services.record_refused_key` | throttle counter | Counts one refused-key (401) answer per client IP, blocking it past the limit (CORE.20) |
| `apps.api.services.purge_expired_refused_keys` | throttle counter | Deletes refused-key rows older than the window (CORE.20) |
| `apps.api.services.purge_mutation_log` | telemetry | Deletes API call log rows past their 12 months, which the trigger alone allows (CORE.29) |
| `apps.cms.services.sync_locales` | migration hook | Post-migrate handler that adds the missing Wagtail locales |
| `apps.core.language_services.sync_language_state` | migration hook | Post-migrate handler that records the configured languages (I18N.15) |
| `apps.cms.services.seed_site` | migration hook | Idempotent setup seed (`seed_cms`) that only adds missing sample pages |
| `apps.core.services.record_heartbeat` | telemetry | Operational heartbeat of a scheduled job |
| `apps.core.services.record_throttle_failure` | throttle counter | Counts one failed attempt |
| `apps.core.services.clear_throttle` | throttle counter | Forgets the failures of a key after a success |
| `apps.core.services.purge_expired_throttles` | throttle counter | Deletes expired counters |
| `apps.core.services.consume_rate_limit` | throttle counter | Counts one request against a fixed-window rate limit |
| `apps.tax.services.record_vat_validation` | telemetry | Append-only record of a VIES answer |
| `apps.tax.services.verify_vat_number` | telemetry | Asking VIES stores its answer in the append-only validation log; a check is a lookup |
| `apps.tax.services.verify_vat_number_for_order` | telemetry | Same lookup as `verify_vat_number`, always fresh and keyed to the vendor, for an order |
| `apps.tax.services.recheck_vat_number` | telemetry | Same lookup as `verify_vat_number`, forced past the cache by the background job |
| `apps.vendors.services.confirm_claim_identity` | throttle counter | Counts a wrong VAT number or TIN against the claim and locks it after too many (VEN.24) |
| `apps.vendors.services.submit_claim` | one-time code | Spends the claim link and the authenticator code that creates the account (VEN.24) |
| `apps.vendors.services.confirm_application` | one-time code | Spends the single-use email link that activates an applicant account (VEN.22) |
| `apps.vendors.services.submit_claim_as_account` | one-time code | Spends the claim link of an existing account that just signed in (VEN.24) |
| `apps.accounts.levels.create_grant` | one-time code | Mints the single-use elevation grant of a session, user and action |
| `apps.accounts.levels.spend_grant` | one-time code | Spends the single-use elevation grant with one conditional UPDATE |
| `apps.accounts.levels.grant_single` | one-time code | Mints a single-use elevation grant after a fresh sign-in check |
| `apps.accounts.levels.consume_single` | one-time code | Spends the single-use elevation grant of one action and audits the use |
| `apps.accounts.session_store.index_session` | telemetry | Bookkeeping row of a login session for the device list, not audited |
| `apps.accounts.session_store.touch_session` | telemetry | Refreshes the last-seen time and address of the session index row |
| `apps.accounts.session_store.prune_session_index` | telemetry | Drops index rows whose session is gone or expired |
| `apps.core.audit.record` | telemetry | Writes the append-only audit row that the caller's own dry run never reaches |
| `apps.core.cache_generations.bump` | telemetry | Advances a cache generation counter; stale caches are rebuilt, no business state changes |
| `apps.core.geocoding.services.purge_expired_geocode_cache` | telemetry | Deletes expired rows of the geocoding cache |
| `apps.core.geocoding.services.geocode_address` | telemetry | A lookup whose only write is the geocoding cache and the provider health counters |
| `apps.vendors.closure_cache.drop_closure_cache` | telemetry | Bumps the closure cache generation of a vendor inside the caller's transaction |
| `apps.cms.editor_roles.sync_editor_roles` | migration hook | Post-migrate handler that seeds the editor roles not seeded yet |
| `apps.manager.role_groups.sync_role_groups` | migration hook | Data migration and post-migrate handler that aligns the role groups with the role table |
| `apps.fitment.references.register_builtin_references` | migration hook | Post-migrate handler that registers the built-in fitment reference sources |
| `apps.seed.demo_home.seed_blog` | migration hook | Idempotent demo-home seed step (`seed_cms`) that only adds missing blog pages |
| `apps.seed.demo_home.seed_navigation` | migration hook | Idempotent demo-home seed step (`seed_cms`) that only adds missing menu entries |
| `apps.seed.demo_home.remove_contact_entries` | migration hook | Demo-home reset step that removes the seeded Contact menu entry before the pages go |
| `apps.orders.simulator.simulate_cart` | rolled back | Previews a virtual cart inside a transaction that is always rolled back |
| `apps.cms.editor_roles.grant_role_on_page` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): grants a role its page permissions |
| `apps.cms.editor_roles.grant_for_new_page` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): grants every bound role on a new page |
| `apps.fitment.references.register_node_reference` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): registers a node reference |
| `apps.fitment.references.register_proposal_reference` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): registers a proposal reference |
| `apps.ingest.image_job.import_batch` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): imports a batch of product images |
| `apps.ingest.sync.run_sync` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): runs a catalogue sync |
| `apps.ledger.refunds.submit_pending_refund` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): submits one recorded refund |
| `apps.ledger.refunds.submit_pending_refunds` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): sweep that submits recorded refunds |
| `apps.ledger.refunds.alert_refunds_near_due` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): sweep that alerts on refunds near due |
| `apps.ledger.refunds.retry_pending_reversals` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): sweep that finishes pending reversals |
| `apps.manager.site_editor_grant.grant_site_editor_page_access` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): grants the site editor group page access |
| `apps.orders.amendment_notices.amendment_applied` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): queues the notices of an applied amendment |
| `apps.orders.amendment_notices.package_cancelled` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): queues the notices of a cancelled package |
| `apps.orders.amendments.supersede_open_amendment` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): supersedes an open amendment |
| `apps.orders.amendments.withdraw_open_amendment` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): withdraws an open amendment |
| `apps.orders.amendments.discard_idle_drafts` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): discards idle amendment drafts |
| `apps.orders.staff_drafts.open_link` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): opens a staff draft link |
| `apps.orders.versions.create_version_one` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): writes the first order version |
| `apps.orders.versions.create_next_version` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): writes the next order version |
| `apps.payments.duplicates.flag_duplicate` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): flags a duplicate payment |
| `apps.payments.duplicates.refund_pending_duplicates` | follow-up | Needs dry_run + ChangeSet (ARC.18 follow-up): sweep that refunds pending duplicates |

### Marketplace configuration pages (ARC.24)

Owner decision 2026-11-09. The `PlatformOperator` and the other platform settings that have no
page today get pages in the Manager platform space, section "Configuration and tax", for the
Configuration and tax role ([02](02-core-identity-permissions.md), CORE.18):

| Page | What it edits | Owning service |
|---|---|---|
| Operator | Legal name, VAT number, country, regime, commission VAT mode, DAC7 authority (versioned `PlatformOperator`) | `core` |
| Countries | Selling countries and destination countries; the allowed vendor establishment countries are shown read-only and changed only by the platform owner (CMP.13) | `core`, `compliance` |
| Languages | Enabled languages within the supported set (D-18, [09](09-multilingual.md)) | `core` |
| Currency | EUR, read-only: EUR stays by owner decision of 2026-12-07; multi-currency is prepared and designed in [19](19-multi-currency.md) (CUR.1 to CUR.3 now; the editable display and vendor currencies of CUR.7 wait for D-50) | `core` |
| VAT rates and regimes | Rates with validity, regimes and exemption reasons per country (TAX.13, [05](05-tax.md)) | `tax` |
| Commissions | Plans and versioned commission rules (VEN.2, [04](04-vendors-commissions-ledger.md)) | `vendors`, `ledger` |
| Shipping rules | Carriers, zones and default rates; the advanced editor is SHP.6 ([06](06-shipping-and-quotes.md)) | `shipping` |
| Impersonation policy | Per platform role: may start, modes, maximum length, allowed "act as" groups; full-access grants to named users; the fixed hard floor shown with its reasons (CORE.10, [02](02-core-identity-permissions.md)). Changed **only by a superuser**, with a reason, so the Configuration role cannot raise its own power | `accounts` |

Every page follows the same flow: form, then a **dry-run preview** of the `ChangeSet` (the diff,
the effective date, how many vendors or open carts it touches), then confirmation behind an
**MFA step-up**. The service writes a new version with `valid_from` (history rule above) and an
`AuditLog` entry with before and after; past versions are read-only and can be restored only as
a new version. Orders keep their snapshots. The pages call the owning app's services; a setting
that has no service yet gets one in its own app, never logic in `manager`.

### First-start setup wizard (ARC.25, ARC.26)

Owner decision 2026-11-09. A fresh installation (STAGE, LIVE, a demo) is configured through a
guided wizard at `/setup/`, not by hand in the database.

| Step | What it sets |
|---|---|
| 1. Administrator | The first user: email, password, mandatory MFA enrolment (TOTP or passkey) before the next step; gets the platform owner and Configuration and tax roles (CORE.18). This is the only path that assigns the first platform owner |
| 2. Operator | Legal name, VAT number, country, regime: the first `PlatformOperator` version (ARC.24 services) |
| 3. Languages and countries | Selling languages and countries |
| 4. Currency and tax | Currency (EUR, read-only by owner decision of 2026-12-07, [19](19-multi-currency.md)), VAT rates from the reference source, regime check |
| 5. Payments | Shows whether the payment provider keys are present in the server environment and in which mode (test or live), never their values; the wizard stores no secret |
| 6. Basic shipping | One carrier, zone and default rate from a template, editable later |
| 7. Initial data | Empty start or demo data (ARC.25); import from a file or feed, or from an existing shop (ARC.26) |

The wizard is resumable (the state is saved after each step, as an `InstallationState`
singleton with the current step) and ends on an editable summary that links every value to its
ARC.24 page.

**No unauthenticated takeover.** The chosen design:

- `/setup/` and every URL below it answer **404** unless the installation is not completed
  **and** a valid setup token exists. There is no public setup URL by default.
- The token comes from the server: `manage.py setup_token` prints a one-time random token and
  stores only its hash, with a 60-minute expiry; a new token replaces the old one. For automated
  provisioning `MPMV_SETUP_TOKEN` in the server environment works the same way (compared by
  hash, spent on first use).
- The token is typed into a form and sent by POST, never in a query string (so it stays out of
  access logs, browser history and the Referer header); constant-time comparison, per-IP rate
  limit (CORE.5), and five failed attempts invalidate it.
- A valid token opens step 1 only and is spent there. From step 2 on, the wizard needs the new
  administrator's session with a verified second factor; the token gives no further access.
- When the summary is confirmed the installation is **completed** (audited): `/setup/` answers
  404 even with a token, and `setup_token` refuses to issue one.
- `manage.py setup_reset` reopens the wizard only where `LIVE_DATA` is off, after a typed
  confirmation, with an `AuditLog` entry; it keeps the data, and the steps prefill from it. On
  LIVE it refuses and changes nothing.
- A data migration marks an installation that already has a `PlatformOperator` and a staff user
  as completed, so the wizard never opens on a running STAGE.
- Setup pages are not cached and send `Referrer-Policy: strict-origin`.

**Initial data sources** (step 7). Each one shows a preview (dry-run: counts per entity, sample
rows, conflicts) before anything is written, and none of them changes existing data: they only
add rows, and a record that matches an existing one is reported and skipped, never updated.

| Source | Where it comes from | Guard |
|---|---|---|
| Empty start | Nothing | — |
| Demo data | The synthetic seed (ARC.10) | Offered only where `ALLOW_SEED` is on and `LIVE_DATA` off; the service refuses on LIVE as `seed.E001` does ([demo seed](../dev/demo-seed.md)) |
| Import from a file or feed | The supplier adapters of [08](08-import-pipelines.md) (ING.9, ING.13) | Dry-run first, per-source write flag |
| Import from an existing shop | A source connector ([13](13-migration-cutover.md), MIG.12 to MIG.14) | Read-only connector, schema validation, SSRF guard, preview; its credentials must be in the server environment, the page only shows that they are set |

## 1.4 Example of the service + pure function pattern

```python
# apps/tax/engine.py  — no I/O, no ORM
@dataclass(frozen=True)
class TaxContext:
    vendor_regime: VendorRegime  # OSS | DOMESTIC_ONLY | EXEMPT
    vendor_country: str
    product_fiscal_category: FiscalCategory
    destination_country: str
    destination_territory: str | None  # e.g. "ES-CN" Canary Islands
    customer: CustomerTaxStatus  # B2C | B2B_VALIDATED(vat_country)
    rates: RateTable  # rates valid on the order date


def resolve_tax(ctx: TaxContext) -> TaxDecision: ...


# apps/tax/services.py — reads the DB, builds the context, calls the engine
def tax_for_cart_line(line: CartLine, checkout: CheckoutData, on: date) -> TaxDecision: ...
```

## 1.5 Tasks

| ID | Micro-task | Pri | Hours | Depends on | Done when |
|---|---|---|---|---|---|
| ARC.1 | ADR-0001 stack (`docs/adr/`) approved, versions pinned | P1 | 4 | — | ADR signed off in the repo |
| ARC.2 | ADR-0003 boundaries of the custom commerce layer (what is not built in-house); ADR-0004 task queue (django-tasks vs Procrastinate) | P1 | 4 | ARC.1 | ADRs in the repo |
| ARC.3 | Repo bootstrap: app structure, per-environment settings, env, pre-commit, Makefile | P1 | 8 | ARC.1 | `make check` and `make test` green locally |
| ARC.4 | CI: ruff, mypy, pytest, coverage, import-linter (dependency graph), pip-audit, secret scan | P1 | 8 | ARC.3 | Pipeline green on PRs |
| ARC.34 | CI speed (owner decision 2026-11-15, no new infrastructure): the "Unit + integration" job runs as 4 parallel shards (deterministic crc32 split of the test ids through `MPMV_TEST_SHARD=i/N` in `conftest.py`, each shard with its own PostgreSQL service) and a job checks that the shard union equals the full collection, each test once; PRs that change only `docs/**`, `*.md`, spec files or locale catalogs skip the container image and E2E jobs but keep static checks, secret scan and the tests; the required check names stay stable (an aggregate "Unit + integration" needing the shards, and gate jobs "Container image" and "E2E (Playwright)" that report success when their job was skipped on purpose); dependency caches (uv, Playwright browsers) keyed on the lockfile | P1 | 4 | ARC.4 | A PR waits about 6 to 8 minutes on "Unit + integration" instead of 20; a docs-only PR skips image and E2E; branch protection needs no change; the shard check fails when a test is missing or duplicated |
| ARC.5 | Containers: OCI `Containerfile`, local stack with Apple `container` (network, volumes, app, worker, Postgres), Linux runtime for STAGE/LIVE, versioned images | P1 | 10 | ARC.3 | `make dev` with `container`; release image, Quadlet units, and deploy and rollback tooling tested locally and in CI |
| ARC.6 | `core`: base model, `MoneyField`, Country, `ChangeSet`/dry-run, `AuditLog` | P1 | 12 | ARC.3 | Tests on rounding and audit |
| ARC.7 | `PlatformOperator` (country, VAT number, regime, DAC7 authority) as configuration; `require_sales_terms` (VEN.35, default off): when on, a vendor without a sales terms version is on request; refund settings (D-41, 2026-11-13), versioned like the rest: vendors may refund outside the platform (yes/no), commission and collection-cost reversal on a vendor-side refund (default yes, D-05), the refund-fee surcharge default (a plan may override, VEN.33), and the platform-initiated refund cases (platform error, vendor default); a new version may start in the past (owner decision Q-24, 2026-11-13): it is allowed for a user with the operator permission, audited with its reason, and the form warns that orders, ledger lines and DAC7 figures already computed keep their snapshot and are not recomputed | P1 | 4 | ARC.6 | No "IT" constant in the tax code; `require_sales_terms` is off by default, and when switched on (a new version) a vendor without terms is on request; a change of a D-41 refund setting creates a new version and an order refunded later uses the version in force at refund time; orders placed before a back-dated operator version keep their old snapshot |
| ARC.8 | Feature flags per environment and per vendor + kill switch (checkout, import, payments) | P2 | 6 | ARC.6 | Flags manageable from the admin |
| ARC.9 | Task worker + cron scheduler on Postgres, with locks and retries | P1 | 8 | ARC.2 | Test job scheduled and observable |
| ARC.10 | Synthetic data seed: vendors with all regimes, EN/IT products, zones, orders | P1 | 10 | CAT.1, TAX.1, SHP.1 | Reproducible `make seed`, used by the tests |
| ARC.11 | Test harness per ADR-0006: unit / integration / e2e suites, auto-markers, Playwright with screenshots, CI reports | P1 | 6 | ARC.3 | `make test-unit`, `make test`, `make test-e2e` green; e2e screenshots saved |
| ARC.12 | Adopt factory_boy for test data: one DjangoModelFactory per model in `apps/<app>/tests/factories.py`, Faker with a fixed seed, synthetic data only; convert hand-written builders; document in ADR-0006 and CONTRIBUTING | P1 | 4 | ARC.6 | Every model has a factory used by the tests; no hand-written model builders left |
| ARC.13 | STAGE environment on Hetzner: provision the single STAGE VPS (app, worker, Caddy and PostgreSQL together, owner decision 2026-11-08), multi-arch release image (amd64 and arm64, the arm64 variant built on a native GitHub arm64 runner, no QEMU), deploy from tag, rollback (including a deliberately unhealthy release), smoke tests; database TLS with `sslmode=verify-full`, the server certificate signed by a free internal CA (openssl or step-ca) whose root certificate the app container mounts (owner decision MQ-11); a worker health check on the ARC.9 heartbeat that restarts a stuck worker automatically and alerts staff (owner decision MQ-10); includes the STAGE checks of CORE.7 (OpenAPI published) and I18N.1 (`/it/`, `/de/`, `/fr/` and `/es/` active) | P1 | 11 | ARC.5 | Tag deploy and automatic rollback proven on STAGE; the release image is published for amd64 and arm64; on STAGE the app connects to PostgreSQL with `verify-full` and refuses a server certificate not signed by the internal CA; a worker whose heartbeat stops is restarted and staff get an alert; CORE.7 and I18N.1 STAGE checks pass |
| ARC.15 | Media and private document storage ([ADR-0009](../adr/0009-private-vendor-documents.md), Proposed): public media (images) on its own storage path behind the CDN (S3-compatible Hetzner Object Storage EU via django-storages when chosen); private vendor documents behind a `PrivateDocumentStore` interface (put, open, delete, exists, addressed by vendor and SHA-256), local private backend first on STAGE (volume outside `MEDIA_ROOT` and any static root, streamed by Caddy through an internal-only redirect after the app authorised and audited), S3-compatible private bucket with server-side presigned URLs of at most 60 seconds as the later backend (infra choice for LIVE decided by lane-a and the owner); write-once blobs at `private/<vendor id>/<hash prefix>/<sha256>`; signed expiring links (HMAC-SHA256 with the purpose-specific key `DOCUMENT_LINK_KEY` derived by HKDF, payload of purpose, version id, user or session binding, expiry and nonce; TTL 5 minutes default, 15 maximum; optional single use per document class; authorisation re-checked at read time); one default-deny `can_read_document` rule (vendor members by `current_vendor`, platform staff by CORE.18 section, customers only through a hash in their own order snapshot, 404 otherwise); download headers `attachment`, `nosniff`, stored media type, sandbox CSP, `no-store`, `no-referrer`; the private store in the backup set with a restore drill that verifies every blob against its hash | P1 | 8 | ARC.5, ARC.13, ARC.6 | Uploads work on STAGE with a read-only container filesystem; a private document is served only through a valid signed link, a tampered, expired, replayed (single-use class) or foreign-session link answers 403 or 404 and the same file has no path under any public root or static route; the token is absent from access logs; a path built from vendor id and hash cannot escape the private root (traversal test); swapping the backend implementation changes no model or view code (contract test run against both backends, the S3 one against a local emulator); the restore drill detects a missing and a corrupted blob; response headers match the list above (test) |
| ARC.16 | Transactional email code: `EmailSender` interface with test (in-memory) and console backends, outbox on the task queue with retries, exponential backoff and idempotent sends, per-language templates (gettext, EN fallback) with a text and a CSP-safe HTML body and no tracking pixels, provider-neutral bounce and complaint ingestion with a signed-webhook stub and address suppression | P1 | 5 | ARC.9 | OTP, reminder and order emails are sent through the outbox; a transient failure retries and a permanent one stops; a hard bounce suppresses later sends; no email contains a tracking pixel |
| ARC.17 | Remove the e-invoicing leftovers of the no-invoicing principle (coherence check 5): `PlatformOperator.einvoice_channel` and its choices (migration), admin, factory and tests, and comments that say the platform writes FatturaPA XML | P1 | 1 | ARC.7 | No model, admin, service, factory or test refers to an e-invoice channel; `makemigrations --check` is clean |
| ARC.18 | Architecture guards (coherence checks 2 and 5, owner decision Q-18): an import-linter contract that forbids `django.db` and any `services` or `models` module in `apps.*.engine`; the accepted exceptions to the dry-run rule (telemetry, throttle counters, one-time code consumption, migration hooks) listed in the §1.3 conventions with a guard test that names them | P1 | 2 | ARC.4, ARC.6 | `lint-imports` fails when an engine imports `django.db`; a new mutating service without `dry_run` that is not on the list fails the guard test |
| ARC.19 | Transactional email on STAGE/LIVE: EU provider adapter behind `EmailSender` (provider choice pending, owner question Q-48), DKIM/SPF/DMARC DNS, provider webhook endpoint registration, deliverability check; provider (owner decision Q-48, 2026-11-13): the sender is configurable by the operator: a self-hosted SMTP server with the classic settings (host, port, TLS, user, password from the environment) by default, or a generic provider through SMTP or its API, with presets where available (for example Brevo, Scaleway, Amazon SES); with a self-hosted server the checklist warns about deliverability (reverse DNS, SPF, DKIM, DMARC, IP reputation) | P1 | 3 | ARC.16, ARC.13 | STAGE sends an OTP email through the provider with DKIM, SPF and DMARC passing; a test bounce reaches the webhook and suppresses the address |
| ARC.20 | Trusted input for AI agents: on GitHub, only comments, reviews and issues by the owner account and known bots (Dependabot, GitHub Actions) count as instructions or coordination for the lanes; everything else is untrusted data and is never acted on; external spam reviews are hidden as spam and the repository keeps interaction limits for collaborators only | P1 | 1 | — | `docs/dev/parallel-lanes.md` and `CLAUDE.md` state the rule; interaction limits are `collaborators_only` with a renewal date before they expire |
| ARC.21 | STAGE abuse tests: deliberately stress and break STAGE before go-live. Scenarios: load test of storefront, API and admin with a scripted tool chosen in the task (record the choice in the PR); kill the app and worker containers mid-request and check systemd restarts them; restart PostgreSQL under load; fill the disk until the alerts fire; expire or swap the database certificate and check the app refuses to connect; deploy a deliberately unhealthy release and check the automatic rollback; restore the database from backup to an empty server (with OPS.1). App-to-database network failures need a two-VPS setup, so they are repeated on LIVE-equivalent servers before cutover (MIG.9) | P1 | 8 | ARC.13, OPS.2 | Each scenario has a scripted run, a short report with numbers (requests per second, p95 latency, time to recover), and every finding is fixed or becomes a new backlog row |
| ARC.22 | Public STAGE demo mode (owner decision 2026-11-08): once STAGE is up it becomes a public demo that anyone can reach, with published demo passwords, data reset every 60 minutes and no search engine indexing. A `MPMV_DEMO_MODE` setting, off by default; a Django system check refuses to start when it is on in the LIVE settings. Demo accounts: a customer, a vendor owner and a staff member with limited rights; never a superuser, and no account can manage users, permissions, groups or API keys; the technical Django admin stays restricted (OPS.5). Demo passwords come from server environment configuration (never the repo) and are shown in a demo panel on the STAGE login page. Demo accounts are exempt from MFA and from account lockout (otherwise anyone could lock them for everyone); a per-IP rate limit applies instead. No outbound email: messages land in an in-app demo mailbox; payments use the provider's test mode only. Hourly reset: the database is restored from a snapshot of the synthetic seed (ARC.10) and uploaded media are wiped; a site-wide banner shows "Demo: data resets at HH:MM, do not enter real data"; uploads accept images only, with a size cap. Not indexable: an `X-Robots-Tag: noindex, nofollow` header on every response, a robots meta tag in the base layout and a `robots.txt` that disallows crawling. ARC.21 abuse tests run with demo mode off, in a maintenance window | P1 | 6 | ARC.13, ARC.10, CORE.5, ARC.16 | On STAGE with demo mode on, each demo login works from the login-page panel; a demo account cannot reach user, permission or key management; no email leaves the server; a reset restores the seed and wipes uploads within the hour, and the banner shows the next reset time; every response carries the noindex header; LIVE settings with demo mode on fail the system check |
| ARC.23 | Release gate with production parity (STAGE findings 2026-11-08: no writable media, volume ownership, a Podman flag missing on the host, the deploy script off PATH over ssh, units copied by hand, slow rollback): a CI parity smoke on amd64 and arm64 deploys the built image with its own `mpmv-deploy` under the real Quadlet units (systemd --user, Podman's quadlet generator), the production Caddyfile, env files shaped like the examples with throwaway values and PostgreSQL over TLS `verify-full`, then migrates, seeds and checks pages, a media file and `/healthz`; the release workflow pushes only after it passes; units, Caddyfile and `mpmv-deploy` ship inside the image and are installed and rolled back with the tag; `mpmv-deploy doctor` before every deploy; post-deploy check of health, home page and a media file through Caddy within 60 s; release rules in `docs/dev/release.md` | P1 | 8 | ARC.13 | A release image that cannot write media, cannot migrate, cannot serve a page, a `/media/` file or `/healthz` under the real units fails CI before it is pushed; the server's units always match the deployed tag; a bad release rolls back with its units in under 60 s |
| ARC.24 | Marketplace configuration pages (owner decision 2026-11-09, spec 01 §1.3): "Configuration and tax" section of the Manager platform space for the operator (`PlatformOperator`), countries, languages, currency (read-only EUR), VAT rates and regimes, commissions and shipping rules; every page form → dry-run `ChangeSet` preview (diff, effective date, impact counts) → confirmation with MFA step-up → new version with `valid_from` and AuditLog before and after; past versions read-only, restore only as a new version; pages call the owning app's services (missing services added in their own app); owner-only settings (CMP.13) read-only for the Configuration role; the impersonation policy page (CORE.10) on the same flow, changed only by a superuser with step-up and a mandatory reason | P1 | 17 | ARC.7, CORE.17, CORE.18 | A Configuration user changes the operator VAT number: the preview shows the diff and writes nothing (row counts unchanged), the confirmation without step-up is refused, with step-up a new version exists and the AuditLog has before and after; an order placed before keeps its snapshot; Finance, Support and Catalog users get 404 on every configuration URL, GET and POST, and vendor members get 403 (CORE.17); a Configuration user cannot change the allowed vendor establishment countries; a Configuration user's change to the impersonation policy is refused and a superuser's change without a reason is refused; the no-country-literal guard stays green |
| ARC.25 | First-start setup wizard at `/setup/` (owner decision 2026-11-09, spec 01 §1.3): `InstallationState` singleton, steps administrator with mandatory MFA, operator, languages and countries, currency and tax, payments (presence and mode of the environment keys only, no secret stored), basic shipping, initial data (empty or demo); resumable, editable summary at the end, completion audited; access only with a one-time setup token from `manage.py setup_token` or `MPMV_SETUP_TOKEN` (hash stored, 60 min expiry, POST form only, constant-time check, per-IP rate limit, invalidated after five failures, spent on step 1, then the administrator's MFA session); 404 when completed or without a valid token; `manage.py setup_reset` audited and refused where `LIVE_DATA` is on; data migration that marks running installations completed; `consume_setup_token` added to the dry-run exceptions table as a one-time code | P1 | 14 | ARC.24, CORE.4, CORE.5, CORE.18, ARC.10 | Without a valid token every `/setup/` URL answers 404 on GET and POST; a wrong, expired or used token is refused, and the sixth attempt is refused even with the right token; a token in the query string is ignored; the wizard cannot pass step 1 without a confirmed second factor; after a closed browser the administrator logs in with MFA and resumes at the saved step; after completion `/setup/` is 404 with a fresh token and `setup_token` refuses; `setup_reset` with LIVE settings exits non-zero and changes nothing, on STAGE it is in the AuditLog; with LIVE settings the demo option is absent and a forged demo POST writes nothing; an e2e test with screenshots runs a fresh install to the summary; an existing installation is marked completed by the migration |
| ARC.26 | Wizard initial data from imports (owner decision 2026-11-09): step 7 offers "import from a file or feed" (ING.9 adapters, ING.13 source wizard) and "import from an existing shop" (MIG.12 connectors) with a dry-run preview (counts per entity, sample rows, conflicts); connector credentials must already be in the server environment (named by reference), and the page only shows whether each one is set, never a value and never an input for it; imports only add rows, a record matching existing data is reported and skipped, never updated; the same flow is reachable later from the platform space "Imports" section for the Catalogue and moderation role (catalog data) and the platform owner (customers and orders) | P2 | 8 | ARC.25, ING.13, MIG.13 | The preview writes nothing; an import over a populated installation leaves every existing row unchanged (checksums before and after); a WooCommerce fixture shop imported through the connector shows its preview counts and then loads them; a Catalog user cannot start a customer or order import (404); with the credential variable missing the page says which variable to set and offers no field to type the secret |
| ARC.27 | Business time zone (D-31): storage stays UTC (`USE_TZ=True`, `TIME_ZONE='UTC'`); `PlatformOperator` gets a `business_time_zone` field in the versioned configuration of ARC.7, seeded by a migration from the configuration (`MPMV_BUSINESS_TIME_ZONE`; owner 2026-11-25: Europe/Rome comes only from the configuration, the default and fallback is UTC; STAGE and LIVE set Europe/Rome); one helper `business_tz()` next to `current_operator()` is the only reader, with a check that no code reads `BUSINESS_TIME_ZONE` directly (the setting stays a bootstrap default); fiscal year, order numbering year, retention dates, legal deadlines and scheduled jobs use it, and a document date (invoice, amendment, payment day) reads the operator version valid at that date (`business_tz(at)`), so a zone change is safe only from 1 January; the order triggers read the same zone through `business_time_zone_at(ts)` (ORD.41; until then they stayed in Europe/Rome and any other zone failed closed through orders.E101), and an unknown configured name fails every command (core.E931); no per-vendor time zone | P1 | 4 | ARC.7 | A seed operator in Europe/Rome puts an order at 23:30 UTC on 31 Dec in the next business year only when the local date says so; changing the field changes the helper; the import-contract check fails on a direct read of the setting; the migration seeds the configured zone, and with nothing configured the zone is UTC |
| ARC.28 | Show times in the viewer's time zone (D-31 follow-up, display only; starts after ARC.27 of PR #226 is merged, which is listed here in text because that row is not on main yet): templates and the Manager show times in the viewer's time zone (profile or browser), with the business time zone shown where a legal deadline is meant; no change to storage or to any calendar computation | P3 | 6
| ARC.29 | Refuse `MPMV_DEMO_MODE` and `MPMV_FORCE_NOINDEX` in the LIVE settings through a Django system check registered with a deploy tag, so a stray demo or force-noindex flag on LIVE cannot noindex the shop (finding from the SEO.8 review); the check has its own error id, a message naming the offending variable and runs under `manage.py check --deploy` | P1 | 2 | ARC.22, SEO.8 | `manage.py check --deploy` with the LIVE settings fails with the check's error id and a clear message when `MPMV_DEMO_MODE` is true, and likewise for `MPMV_FORCE_NOINDEX`; it passes with both off and with STAGE settings; a unit test covers each case |
| ARC.30 | Plain-language help on every editor field (owner request of 2026-11-11, rule in the cross-cutting conventions "Field help"): a sweep test walks the Wagtail page and snippet models and their panels, the StreamField block definitions, the Manager forms and the Django admin forms of the editor-facing apps, and fails on any editor-facing field without `help_text`, naming the model or form and the field; a short allow-list (in one file, each entry with a reason) covers self-explanatory fields such as a title; a second check fails when a help text has no Italian entry in the catalog; the help-text guideline (what to enter, why, example or limit; what happens if a required field is empty) is written in `docs/dev` with good and bad examples. Fields that fail today are listed in the test as a counted baseline that only shrinks, removed as ARC.31 fixes them | P1 | 8 | CMS.2, I18N.9, VEN.31 | The sweep test fails on a seed model, block and Manager form field added without `help_text`; it passes for an allow-listed field and fails for an allow-list entry with no reason; a help text missing in the Italian catalog fails the catalog check; the baseline count is printed and a test fails if it grows; the guideline page exists |
| ARC.31 | Backfill of field help texts in ordered parts, each part removing its fields from the ARC.30 baseline and adding the Italian strings: (1) events and CMS (the event page, page panels, blocks, snippets and settings panels), (2) catalog, (3) vendors, (4) the Manager shell and its forms, (5) the remaining apps with editor-facing fields; texts are short, written for a non-technical vendor and reviewed in Italian by the owner's reviewer | P2 | 16 | ARC.30 | After each part the baseline of ARC.30 lists no field of that area and the sweep passes for it; every new string is in the Italian catalog; an e2e screenshot of the event page editor and of one Manager form shows the help text under the fields; parts (1) to (5) are merged in that order |
| ARC.32 | Contextual help button (owner request of 2026-11-11, placement decided by lane-a), everywhere a signed-in user can be: storefront, account, Manager, the Wagtail admin and the technical Django admin. Placement: a real button with a question mark in a circle in the top bar, right side, immediately left of the user menu, in the same spot in every space; the Wagtail admin gets it through hooks (global admin JS and CSS and a header or menu item), the Django admin through an `admin/base_site.html` override; on narrow screens it stays in the header bar, never floating over content or the cart and checkout buttons; the user menu also has a "Help" item that opens the same modal. Content: a translatable `HelpEntry` snippet (wagtail-localize) keyed by route name or page type, rich text cleaned by the CMS.12 sanitiser, editable by platform staff, with a general entry as fallback when no entry matches; vendor-facing pages may link to the vendor guide. Synergy with ARC.30: on a page with a form the modal also lists "Fields on this page" with each field's help text, read from the same form definitions. Accessibility (CMP.9, WCAG 2.2 AA): button with the accessible name "Help for this page", modal dialog with focus trap, Esc closes it, focus returns to the button, no single-key shortcut, target at least 44 px. CSP: no inline script or style; the modal body is fetched from a server endpoint or rendered server-side per language; nothing user-specific or uncached-sensitive is placed in a cached page (the button is in the signed-in chrome only, which is never cached). Shipped in parts (shared component and storefront, account and Manager, Wagtail admin, Django admin) once the ARC.30 rule exists. Admin placement (deviation accepted by lane-a, 2026-11-11): Wagtail 8.1 has no header or account-menu hook, so in the Wagtail admin the help is a "Help for this page" item in the sidebar Help menu; in the Django admin it is a button left of `#user-tools`. The roles that edit snippets (Catalogue and moderation, platform owner) get `wagtailadmin.access_admin` through the role sync | P1 | 20 | ARC.30, CMS.12, CMP.9, I18N.9, CORE.17 | A sweep test over the URL map of every space, both admins included, finds the button on every signed-in page and none on an anonymous page; the modal opens the entry for the route or page type and the general entry for a route without one; a page with a form lists its fields with their help texts; an a11y e2e check passes (accessible name, focus trap, Esc, focus return, 44 px, no single-key shortcut, axe clean) in each space; no CSP violation on any page with the button; a cached public page carries no help markup; e2e screenshots on desktop and on mobile width show the button in the header and the open modal |
| ARC.33 | Module system, extension points taken from the first module (owner decision D-40, 2026-11-13): a module is an installable Django app that declares name, version, the core versions it supports and its settings; a registry of installed modules; enable or disable per installation in the Manager platform space; entitlement per vendor through the vendor plan (VEN.2, VEN.19) for modules sold in a premium plan (the accounting connector, CMP.36 to CMP.38, is one: plan feature `accounting_connector`, D-48 (a)); a replaceable checkout flow (the core defines what a checkout must call: addresses, shipping, terms, place order, start payment; the core multi-page flow is the default); named template slots; URLs and Manager menu entries; the existing domain signals as events; modules are UI and orchestration only, never tax, price, payment or terms logic; distribution of paid modules from a private package outside this public repository, with a licence key per installation for the annual subscription (an expired key stops updates, never the running module); modules may declare activation options (e.g. ORD.18's mixed-cart policy); the premium vendor plan with a monthly fee lists the modules it includes; `docs/dev/modules.md` how to write one | P2 | 16 | ARC.8, VEN.19 | A sample module in the tests is discovered, enabled and disabled from the Manager, adds a page and a slot, and replaces the checkout flow; a module that declares an unsupported core version is refused at startup with a clear error; a vendor without the entitlement never gets the module's features |
| ARC.35 | Operator takeover runbook (D-46 point 11, consolidated tax and legal opinion 2026-11-15; contract basis CMP.5 clause (k)): a new `PlatformOperator` version for the successor with its `valid_from` at the cutover date T; the P2B notice to every vendor on a durable medium at least 15 days before T, reusing the VEN.16 vendor-notice machinery; a Stripe reconnection flow per vendor (the successor's own platform account; each vendor links its connected account to it), with transfers to a vendor held, audited, until its reconnection is done and released afterwards; a DAC7 period split at T (CMP.1 aggregates of the outgoing operator up to T, of the successor from T); invoicing by period (CMP.2 statements before T name the outgoing operator, from T the successor); the PR is flagged for human review (tax, payments) | P2 | 6 | ARC.7, VEN.16, PAY.1, CMP.1, CMP.2, CMP.5 | A test operator change at date T: transfers to vendors not yet reconnected wait (no transfer, audited hold) and go out after reconnection; DAC7 aggregates split at T between the two operators; statements for periods before and after T name the right operator; the notice cannot be scheduled less than 15 days before T |
| ARC.36 | Help content in the repository and its coverage guard (owner decision 2026-11-17: the help is the same for every operator and does not change per site; agents write it in the five languages). The ARC.32 entries stop being hand-made in Wagtail: each help entry is a versioned file per language under `help/<lang>/<kind>/<key>.md` (kind `route` or `page_type`, plus `general`), plain Markdown with a title, converted to the CMS.12-sanitised rich text; a `sync_help` command (idempotent, dry-run aware, called by `seed` and by the deploy) creates or updates the `HelpEntry` rows from the files, the files win, and the Wagtail snippet becomes read-only for help rows that come from files (a staff note field may stay); a **coverage sweep** walks the URL map of every signed-in space (storefront account, Manager vendor and staff spaces, checkout, the Wagtail and Django admin screens the roles use) and the Wagtail page types, and fails on a route or page type with no help file in every enabled language, against a counted baseline that only shrinks (like ARC.30) and an allow-list with reasons (technical or redirect-only routes); a check fails when a help file names a route or page type that no longer exists; the five-language files of one entry must share the same keys and headings; DE, FR and ES help follows I18N.13 (vendor and staff help formal, customer help informal) and is an AI draft until the professional translator's review, so it sits behind the I18N.19 language gate like the catalogs and the sweep requires every *enabled* language only; operator-specific facts (fees, windows, thresholds, names, addresses) are never written in a help file but filled from settings and `PlatformOperator` through named placeholders, and an unknown placeholder fails a test; each file carries a last-checked date, and the sweep warns when the view or template of its route changed after that date; the rule enters CONTRIBUTING and the lane checklist: a PR that adds a signed-in screen or a page type adds its help files in the five languages | P1 | 8 | ARC.32, ARC.30, I18N.13 | `sync_help` on a fresh database creates every entry in the five languages and a second run changes nothing; editing a file and re-running updates the entry; the sweep fails on a new route without help and passes once the files exist; the baseline file lists today's debt and can only shrink; a stale key fails; an unknown placeholder fails; a placeholder renders the operator's current value; the modal on a covered Manager page shows the file's text in the user's language |
| ARC.37 | Help content backfill, in parts, each part removing its routes from the ARC.36 baseline: (1) vendor Manager (products, orders and amendments, shipping, payments and statements, events, documents and compliance, staff and settings), (2) platform staff Manager (moderation, vendors, orders and refunds, configuration), (3) customer account, cart and checkout, withdrawal and returns, (4) Wagtail admin screens the roles use and the Django admin, (5) the general entries; plus a **vendor guide** (getting started, catalogue and images, orders and changes after payment, shipping, money and statements, events, compliance and suspension, API and the accounting module) and a **customer help** section (ordering, payment, shipping, changes and cancellations, withdrawal and returns, account and privacy), as CMS pages generated from the same help files and linked from the modal; texts short and plain, written for a non-technical vendor or customer, each statement checked against the spec and the code it describes, no promise the product does not keep, legal and tax wording only quoted from the approved (L) texts | P1 | 24 | ARC.36 | Each part empties its routes from the baseline; the vendor guide and customer help pages exist in the five languages and are reachable from the modal and the footer; a review checklist per part records that each page was compared with the screens on STAGE |
| ARC.38 | Demo seed follows the operator's languages (follow-up of the I18N.15 review, 2026-11-18): `apps/seed` writes its demo content in the primary language and every other enabled language of `MPMV_LANGUAGES` instead of the fixed English and Italian pair (`SOURCE_LANGUAGE`, the `("en", "it")` loops and the `slug["en"]` lookups); a language with no demo text falls back to a marked placeholder copy only for the demo, never on LIVE; `seed --reset` still removes exactly what the seed created | P3 | 4 | ARC.10, I18N.15 | With `MPMV_LANGUAGES=it,de` the seed creates the demo pages and products with Italian as the source and a German version, and no English page; with the default set it creates the same content as today; a test fails if seed code names a language literal outside its demo text tables; `seed --reset` leaves no seeded row in any language |
| ARC.39 | Fast local test databases (lane-a decision, 2026-11-30): a fresh test database costs a full migration run (about 35 s on an idle Mac, up to 25-30 minutes observed while many agents ran in parallel), paid again by every worktree and agent with its own `MPMV_TEST_DB_NAME`. `make test-db-template` migrates one template database (`test_mpmv_template`) and stamps it with a fingerprint (migration file names and contents, the `post_migrate` seeding modules, `uv.lock`, Python and Django versions); with `MPMV_TEST_DB_TEMPLATE=1` each session replaces the per-worktree test database with a fresh `CREATE DATABASE ... TEMPLATE` clone (dropped at the end) when the fingerprint matches, otherwise the normal creation runs; it never touches a database whose name does not start with `test_`, and it is off in CI | P2 | 3 | ARC.4 | With the template built, a fresh `MPMV_TEST_DB_NAME` database is ready in a few seconds instead of a full migration run (measured 3 s against 35 s on an idle Mac; timings in the PR); a stale template (any migration or `uv.lock` change) is ignored and the normal creation runs; unit tests cover the fingerprint, the `test_` name guard and the template-or-fallback choice; CI runs unchanged (the variable is never set there); the dev docs describe the target |
| ARC.40 | Cache coherence across processes (lane-a review of 2026-12-01): the default cache is LocMem, one per process (each gunicorn worker and the task worker), so a generation number kept in it moves only in the process that bumped it and the other workers serve the old payload until it expires (the footer could link an unpublished page for up to an hour). Generation numbers move to PostgreSQL, the only shared store (P3, ADR-0001: no Redis), like `SiteLanguages.sitemap_version`: one `CacheGeneration` row per cache name, bumped with `F() + 1` in the transaction of the change, read with a per-process memo of a few seconds; payloads stay in the local cache keyed by that number. Slices: (1) the mechanism, the CMS.17 footer and the ARC.32 help; (2) the CMS.14 snippet generation, the VEN.20 closure generation as a column on the vendor bumped in the closure's own transaction (no `on_commit` cache counter), and a readiness check that tests the shared store instead of a LocMem round trip | P1 | 4 | CMS.17, CMS.14, OPS.2 | A test with two separate LocMem caches (two processes) shows a footer edit, a help edit and a new help entry made in one process in the other once the memo expires; the bumping process sees its own bump at once; a rolled-back change leaves the generation alone; the snippet and closure generations pass the same two-process test; no generation number is stored in the default cache (a test fails on a `get_or_set` or `incr` of a generation key there); the readiness cache check reads the generation table, not a LocMem round trip |
| ARC.41 | Dry-run for the ARC.18 follow-up services (owner decision Q-18 extension, 2026-12-10): the 21 functions that `DRY_RUN_EXCEPTIONS` (`tests/unit/test_dry_run_guard.py`) lists with the reason "needs dry_run + ChangeSet (ARC.18 follow-up)" each gain `dry_run=True` and return a `ChangeSet` (or take the caller's `ChangeSet`). By module: `cms.editor_roles` (`grant_role_on_page`, `grant_for_new_page`); `fitment.references` (`register_node_reference`, `register_proposal_reference`); `ingest.image_job` (`import_batch`); `ingest.sync` (`run_sync`); `ledger.refunds` (`submit_pending_refund`, `submit_pending_refunds`, `alert_refunds_near_due`, `retry_pending_reversals`); `manager.site_editor_grant` (`grant_site_editor_page_access`); `orders.amendment_notices` (`amendment_applied`, `package_cancelled`); `orders.amendments` (`supersede_open_amendment`, `withdraw_open_amendment`, `discard_idle_drafts`); `orders.staff_drafts` (`open_link`); `orders.versions` (`create_version_one`, `create_next_version`); `payments.duplicates` (`flag_duplicate`, `refund_pending_duplicates`). May ship in per-app slices; the ledger, orders and payments slices are tax, payments and ledger code and are flagged for human review | P2 | 12 | ARC.18 | Each listed function accepts `dry_run=True`, writes nothing in that mode and returns a `ChangeSet` (or fills the caller's); its entry leaves `DRY_RUN_EXCEPTIONS` and its row leaves the "Dry-run exceptions" table in this spec (`test_spec_lists_the_same_exceptions` stays green); after the last slice no entry carries the reason "follow-up" and the category is removed from the table; each slice has a test per function that a dry run leaves the database unchanged |
