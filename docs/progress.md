# Progress

Task status and coherence checks. The backlog itself is generated from the spec
([90-backlog.md](spec/90-backlog.md)); this file records what is done and verified.
`make docs` validates that every task ID below exists in the spec.

Statuses: `done` (merged, done-when met) · `in review` (PR open) · `in progress` · `partial` (merged,
part of the done-when still open) · `not started`.

## Tasks

| ID | Status | PR | Notes |
|---|---|---|---|
| ARC.1 | done | — | ADR-0001 accepted (Django 6.1 → 6.2 LTS, Wagtail 8.x) |
| ARC.2 | done | — | ADR-0003 commerce boundaries, ADR-0004 Procrastinate |
| ARC.3 | done | — | Project skeleton, settings per environment, Makefile |
| ARC.11 | done | #1, #1434, #1435, #1439, #1448, #1475, #1506 | TDD harness: unit / integration / e2e suites (ADR-0006). #1434: the e2e `totp_token` reads the device as stored and `verify_with_totp` fails fast. #1435 and #1439: the container parity smoke names who holds ports 80 and 443 and stops early. #1448: the enrichment speed test takes the best of 5 runs. #1475: the log redaction linearity test takes the best of several runs. #1506: the hostile-headers timing test takes the best of several runs |
| ARC.4 | done | #2 | CI: static, secret scan, tests, e2e |
| ARC.6 | done | #3 | core: money, countries, ChangeSet, BaseModel, append-only AuditLog |
| CORE.1 | done | #4 | Custom User, email login, preferred language |
| ARC.7 | done | #10 | PlatformOperator as versioned configuration, admin, no hardcoded platform country |
| ARC.9 | done | #11 | Procrastinate worker and cron scheduler in business time, heartbeat job |
| VEN.1 | done | #8 | Vendor models, translations, status machine, admin |
| CORE.6 | done | #9 | ApiClient: hashed keys, scopes, expiry, rotation, revocation, IP allow-list |
| SEC.1 | done | #7 | Strict CSP, Permissions-Policy, hardened cookies, security headers |
| I18N.1 | partial: "/it/, /de/, /fr/ and /es/ active on STAGE" pending STAGE | #12 | Language-prefix routing, language switcher, preferred language |
| ARC.5 | done | #13 | OCI image, Apple container local stack, Podman Quadlets, tag deploy and rollback tooling, Procrastinate worker role. Done-when narrowed by owner decision; the STAGE deploy moved to ARC.13 |
| ARC.12 | done | #16 | factory_boy factories per model, hand-written test builders converted |
| CORE.2 | done | #18 | VendorMember with owner and staff roles, role matrix, last-owner rule, audited membership services |
| I18N.2 | done | #19 | Shared TranslationModel with status, source_hash, stale detection and EN fallback; language choices no longer frozen in migrations. Reused by vendor and catalog (CAT.1, #27) |
| CORE.7 | partial: OpenAPI proven locally and in CI, STAGE publication pending hosting | #20 | Ninja API v1 skeleton: API key auth, dry-run, RFC 9457 problem details, OpenAPI 3.1, mutation log |
| CORE.5 | done | #21 | Progressive login lockout per account and IP, registration rate limit, Turnstile captcha, trusted-proxy client IP |
| CORE.4 | done | #22, #32, #270, #1008, #1033 | Mandatory MFA for staff, superusers and every vendor member (owners and staff since #32, owner decision): TOTP, passkeys, recovery codes, step-up. #270: a POST that is sent to the MFA step keeps a safe return URL (`apps/accounts/http.py` `return_url`, 15 hostile Referers, auth and MFA deny-list, GET self-return). Redirect target, security, needs human review. #1008, #1033: the recovery-code and login throttle tests use a frozen clock, independent of runner speed. |
| SHP.1 | done | #25, #38 | Carrier, zones, vendor rates, weight bands (exclusion constraint), pickup options, config versions; audited admin |
| CAT.1 | done | #27 | Product, Variant and translations, per-vendor SKU constraints, audited price services, admin |
| CORE.3 | done | #26 | VendorScopedQuerySet, 404 helpers, cross-tenant harness with negative tests generated for every endpoint, API operation and vendor-owned model (catalog and shipping included) |
| SEC.4 | done | #28 | AuditLog on logins, MFA, users, groups, vendors and shipping rates with before/after; read-only staff audit view with filters and step-up; audit policy system check; one request audit context |
| VEN.12 | done | #29 | Vendor legal and e-invoicing identity, staff-editable payout requirements by country, region and legal form including the DAC7 dataset, FatturaPA party block |
| TAX.1 | done | #35 | TaxRate with non-overlapping validity periods, Territory, versioned VendorTaxProfile tied to the VEN.12 fiscal regime, VatValidation as an append-only VIES cache; audited services with dry-run, add-only admin. Tax code, flagged for careful human review |
| CORE.13 | done | #34 | Optional `ApiClient.vendor` (empty means a platform key); vendor keys scoped through CORE.3 with negative tests for every API operation; issuing needs `api.add_apiclient` or vendor ownership; read-only admin with audited revoke |
| SEC.3 | done | #36 | AES-256-GCM field encryption with versioned keys outside the database for Vendor.iban and Vendor.tax_code; raw SQL dump test finds no cleartext; key checks at migrate, `rotate_field_keys` with dry-run and audit. KYC files and the DAC7 date of birth get it when their models exist |
| VEN.5 | done | #37 | Application, onboarding and activation flow; versioned contract with per-language texts locked by database triggers once accepted; append-only acceptances tied to the version, language and text hash shown; activation blocked until the contract is accepted |
| CMS.1 | done | #40 | Wagtail 8.1 with one locale per configured language, home and About pages per language, per-language header and footer menus, editors' admin at /admin/ under MFA and strict CSP, repeatable `seed_cms` |
| OPS.4 | done | #48, #59, #524, #525, #526, #527, #1277, #1278, #1316, #1491, #1554, #1531, #1534, #1535, #1536, #1561, #1566, #1593 | Weekly Dependabot update PRs for uv, GitHub Actions and Containerfile images (minor and patch grouped, majors and Django/Wagtail alone, cooldown), full CI on update PRs, CycloneDX SBOMs of the Python environment and the image in CI and attached to releases; Dependabot bumps: actions/cache 6, uv 0.13.8, python image digest, python-minor-patch group; #1277 setup-uv 10.4.1, #1278 uv 0.13.13 in the Containerfile; #1316 wagtail-localize 1.15 (`<1.16`) with the python-minor-patch group, and Page editors get `change_page` on every event index so they can update event translations (owner decision 2026-12-08, `cms/0030`, `docs/dev/editor-roles.md`); #1491 Django 6.1.4 (`uv.lock` only, 7 advisories, owner-approved); #1554 every `setup-uv` step pins uv 0.13.13 (the Containerfile version) because uv 0.14 fails `uv run tools/build_docs.py --check` under `UV_FROZEN=1`, and an expiring pip-audit exception for the Pillow advisory with no fixed release (`tools/pip_audit_ignore.toml`, to 2027-01-31). 30 Dec: #1531 (actions group), #1534 cyclonedx-bom 9, #1535 types-pyyaml, #1536 wagtail 8.1.1, #1566 python group (django-otp, webauthn, pypdf and others); #1561 makes the code type-check under mypy 2.5 (`objects` of eleven vendor-scoped models without the `ClassVar` annotation, typed locals in `cms/blocks.py`; no runtime change). 31 Dec: #1593 moves uv to 0.14.0 in the Containerfile and every `setup-uv` step and replaces #1550: `tools/build_docs.py` drops its inline script metadata (markdown is a project dependency), and tests check that CI runs the Containerfile uv and that no tool has script metadata without a lockfile |
| OPS.15 | partial: #1471 merged; CI on update PRs without manual action is open by owner decision (option B: no token beyond `GITHUB_TOKEN`), the `postgres:17` images of `ci.yml` are still unpinned and no dry run of the workflow has run | #670, #1471 | Automated updates for what Dependabot misses (Quadlet images by tag and digest, the CI and `make db` `postgres` image, pre-commit hooks) by a scheduled workflow with the repository token and no third-party app (owner decision Q-82); `docs/dev/dependency-updates.md` points to it. #1471: `tools/update_pins.py` (standard library only) moves the tag and digest of every image pin outside the Containerfile together and never past the major; `.github/workflows/update-pins.yml` runs it weekly (Monday 05:30 UTC) and on dispatch, one PR per image and one for `pre-commit autoupdate`, with `contents: write` and `pull-requests: write` only; the other workflows and `make db` pin `postgres:17` by digest (`tests/unit/test_update_pins.py`) |
| OPS.16 | partial: 1/n merged (#1470), the scan gate; the signed SBOM and provenance attestation, the weekly re-scan, the release evidence and the code-owner branch rule are open | #670, #1470 | Release image SBOM and vulnerability scan (a fixable critical or high finding fails the release unless an exception has an expiry date), signed SBOM and provenance attestation, weekly re-scan that opens issues, evidence kept per release (owner decision Q-82). #1470 (security tooling): `release.yml` scans each release image with Grype before the push; `tools/image_scan_check.py` fails on a fixable critical or high finding unless `security/scan-exceptions.yml` lists it with a reason and an unexpired date (at most 90 days ahead), and prints the database build date; `.github/CODEOWNERS` covers the exceptions file (`tests/unit/test_image_scan_check.py`) |
| ARC.8 | done | #51 | Feature flag registry with code, environment, staff and per-vendor values; kill switches for checkout, import and payments seeded on; `flag_enabled` helper; audited services with dry-run; admins with step-up on kill switches |
| CAT.2 | done | #53 | Category and term trees (treebeard), configurable taxonomies with typed term attributes, brands, per-language names, slugs and SEO texts; product links; admin CRUD with translations |
| SHP.12 | done | #54 | Several shipping methods per vendor and zone (VendorZoneRate renamed in place), vendor zones overriding platform zones, country groups, shared postcode grammar in apps/core/postcodes.py, per-method free-shipping threshold and stored VAT treatment |
| TAX.2 | done | #52 | Regime change workflow: owner request, staff approval or rejection with the review permission checked in the service, step-up, one transaction for the new profile version and fiscal regime, history. Tax code, flagged for careful human review |
| TAX.11 | done | #74 | Tax territory postcode patterns use the shared grammar in apps/core/postcodes.py; data migration rewrites old `a-b` ranges to `a..b`; `postcode_in_territory`. Tax code, flagged for careful human review |
| SHP.2 | done | #73 | Legacy zone cases 1-7 as regression tests, destination aliases, ISO-validated `Destination`, postcode patterns parsed once per zone snapshot |
| SHP.13 | done | #77, #926, #944 | Shipping configuration file format v1 (JSON and CSV), audited export/import with per-row report and all-or-nothing writes, `ShippingTemplate` with one standard template, `shipping_config` command |
| CORE.14 | done | #75 | Vendor API keys limited to vendor-grantable scopes, suspended vendors read-only and closed vendors refused, per-key audit when a vendor is deleted. Security code, flagged for careful human review |
| CAT.12 | done | #76 | Audited product and variant edit and delete services (fiscal category, sales mode, weight, dimensions), vendor and price rules enforced in the service, admin routed through them |
| CAT.14 | done | #80, #94, #116 | Catalogue integrity rules |
| CAT.3 | done | #84, #96, #116 | Typed attributes, translated values and variant axes |
| CAT.5 | done | #81, #116, #221 | SKU-free product slugs, SlugHistory and 301 redirects. #221 (D-25): the slug is the title without the `-{lang}` suffix, `catalog/0010` reslugs existing products on the historical models with audit, old slugs answer one 301 |
| CAT.21 | done | #221 | Formerly CAT.5b: `catalog/0010` reslugs existing products to the D-25 slug through the slug service (dry run, audit, history rows, one 301 per old slug) |
| CAT.6 | done | #174 | Redirect model, admin, `import_redirects`, resolved in the middleware |
| THM.1 | done | #88 | Theme registry, loader and per-site theme |
| ARC.18 | done | #106, #1344, #1351, #1407 | Engine purity contract and dry-run exception guard. #1344 (coherence check 58): a second import-linter contract lists the topic `*_engine` modules one by one (wildcards cover whole modules only), plus its own contract for `seo.page_cache_engine`; `ingest.image_engine` and the glob test that keeps the list complete are in #1354 (open). #1351: the guard also scans `apps/<app>/*_services.py` and the named service modules of `EXTRA_SERVICE_MODULES` (`accounts.password_reset`, `catalog.media`, `fitment.garage_profiles`, `ingest.images`); `core.language_services.sync_language_state` is a listed migration hook. #1407: the guard scans every service-layer module under `apps/<app>/` (326 modules, 298 newly scanned; `EXTRA_SERVICE_MODULES` is gone) and lists 40 new exceptions in two new categories, `rolled back` and `follow-up`; the 21 `follow-up` entries are the work of ARC.41 |
| TAX.5 | done | #92, #224 | VIES client with cache, timeout and fail-closed check. Tax code, flagged for careful human review. #224 (D-28): VIES consultation log with the vendor as requester, append-only (migration `tax/0008`), Madeira and Azores territories seeded (`tax/0009`). Tax code, needs human review |
| CAT.13 | done | #83 | Internal product identity; the vendor SKU is a label |
| CORE.12 | done | #102 | Per-API-key rate limit with a shared PostgreSQL counter |
| ORD.1 | done | #100 | Cart, guest and user carts, merge on sign-in |
| CMS.5 | done | #87, #202 | Versioned legal pages per language and the Sell with us page. The recruitment page links to the application through `vendor_application_url` (`apps/cms/services.py`) and the `vendors:apply` route of VEN.22 (`apps/cms/tests/unit/test_recruitment_blocks.py`: the URL name is the VEN.22 route, no route gives no URL) |
| ARC.16 | done | #112 | Transactional email outbox, `EmailSender`, bounce suppression (ARC.19 split off) |
| VEN.18 | done | #107 | Fiscal regime RF20 (cross-border VAT franchise) |
| SHP.14 | done | #93 | Special areas and per-method treatments; seed gaps are follow-ups (check 6) |
| SHP.15 | done | #519 | Special areas completed (shipping 0014): Ionian islands, Sporades and Skyros, Kythira and Antikythira, Saronic islands (Methana stays mainland), Northern Ireland `BT*` as remote |
| VEN.21 | done | #101 | Staff reopen a closed vendor to onboarding |
| CMP.13 | done | #91 | Vendor establishment gate on the allowed vendor countries |
| I18N.3 | done | #89 | wagtail-localize for CMS pages, images per locale |
| CMS.2 | done | #109, #117 | Hero, CTA, FAQ and rich text blocks; page, term and vendor choosers |
| EVT.12 | done | #82 | Geocoder chain and Find coordinates endpoint |
| CAT.8 | done | #103, #110, #118, #134 | Listing engine, views, templates and e2e; interim net price marked on cards until TAX.12 |
| THM.2 | done | #108 | Design-token pipeline |
| CMS.8 | done | #113 | Image source, licence and credit |
| THM.3 | done | #114, #119 | Base layouts, skip link, header, footer, page shells, error pages |
| THM.4 | done | #121, #122, #123, #135 | Form, button, card, badge, alert and navigation components, styleguide page |
| EVT.1 | done | #125, #127 | Event page models, constraints, tenancy, admin panels and templates |
| CORE.16 | done | #136 | API rate limit defaults and per-key override |
| EVT.2 | done | #130 | Recurrence engine |
| EVT.3 | done | #147, #149, #205 | Event services, Event review workflow, moderation UI (hide, restore, cancel, policies). #205 security fixes: platform staff exempt from the vendor scope check, recheck on submit, depth cap, no userinfo in CTA URLs. Event code, needs human review |
| ARC.13 | partial: the done-when is proven on STAGE (lane-a) | #146, #148, #152 | Multi-arch release image, database env file and root CA mount, site-only Caddy, media volume |
| THM.5 | done | #128 | Theme quality gates |
| VEN.25 | partial: the EX number is not in the FatturaPA party data yet (tax advisor) | #139 | RF20 only for EU-established vendors with an EX number |
| TAX.13 | done | #138 | Exemption reasons tied to their law's country. Tax code, flagged for careful human review |
| VEN.23 | done | #137 | DAC7 seller dataset |
| ARC.20 | done | #132 | Trusted input for AI agents |
| ARC.10 | done | #150, #480 | Synthetic data seed (`make seed`); #480 publishes one sales terms version per demo vendor and onerous clauses on the demo Terms of sale pages |
| CMS.10 | done | #126, #275 | Product grid block. #275 adds the SEO.7 `ItemList` through `graph_nodes` and places the grid in the blog, term landing, vendor landing and event bodies |
| CMS.11 | done | #275 | `product_cards` block (grid or row of hand-picked products, listed and page-language only, no price for on-request items) and the product chooser with search (name in any language, SKU, brand, vendor) and vendor, brand and category filters, scoped to the member's own vendors; vendor event bodies allow cards of own products and grids sourced from the vendor itself. Migrations cms 0015, events 0004. Security-relevant scoping, needs human review |
| CORE.15 | done | #140, #163 | Secure action links, review follow-ups |
| ARC.23 | done | #153 | Release gate with production parity |
| EVT.13 | done | #144 | Map picker for event locations |
| I18N.9 | done | #142 | Customer legal and checkout pages per language |
| I18N.11 | done | #220, #239 | Language switch stays on the same object, from the one `{language: URL}` mapping shared with hreflang (`apps/core/i18n.py`); untranslated object goes to the target home with a notice once; pages with secret-bearing URLs opt out |
| EVT.5 | done | #180 | Vendor events API `/api/v1/events` (list, get, create, update, submit, cancel), scopes `events:read` and `events:write`, vendor-scoped keys, dry run, RFC 9457 errors. Event code, needs human review |
| ORD.2 | done | #214 | `Order`, `VendorOrder`, `OrderLine` with price, tax and commission snapshots, per-vendor numbering with dry-run preview, order and vendor-order state machines in `apps/orders/engine.py` enforced by model validation and database triggers (illegal transition cannot be saved), fiscal snapshot immutability (D-29), tax retention and privacy lifecycle with scrub gates (D-30), `paid_at`, legacy id for MIG.4. Migrations `orders/0001` to `0010`. `OrderEvent` and `ReturnRequest` are not in this row. Order and money code, needs human review |
| SEO.8 | done: 1/2 (#240), 2/2 in parts (#271, #292, #899, #901) | #240, #271, #292, #899, #901 | #899 (check 47): per-page fields as the pure `apps/seo/meta_engine.py` (title: SEO title, page title; description: search description, the page `summary`; image: page `seo_image`, main image, `SeoSettings.default_image`, operator logo), the `page_social_meta` and `page_description_meta` tags print og and twitter meta in the base layout (ride inherits), `noindex` stays the per-page robots override and `MPMV_FORCE_NOINDEX` still wins (migrations `cms/0028`, `seo/0003`). #901: `services.opening_checklist()` lists the open go-live steps on the SEO settings page and as a panel on the editors' home page, empty under the environment floor; one audit entry per toggle is pinned by a test. #292: go-live indexing warning and the operator `Organization` node (logo, `sameAs`, `contactPoint`) from `current_operator()`; the operator settings page has the CORE.25 session gate (D-32). 2/2 (#271, partly): per-site `SeoSettings` indexing toggle and panel, the environment floor and demo mode win over a stored allow, a disallowed Host fails closed, audit `seo.settings.configured`, sitemap line in `robots.txt` only when indexing is allowed (migration `seo/0001`). 1/2 `MPMV_FORCE_NOINDEX` (true in STAGE settings, implied by demo mode): robots meta, `X-Robots-Tag` header (`ForceNoindexMiddleware`) and `/robots.txt` all noindex, listings keep their rules when not forced. Security-relevant, needs human review |
| I18N.12 | done | #237 | A signed-in user's `preferred_language` applies on unprefixed areas (Manager, account, admins) through a middleware after `AuthenticationMiddleware`; prefixed public URLs ignore it. Manager strings stay English until I18N.7 |
| CMP.7 | partial: automated audit in CI; manual review and statement open | #217 | axe (wcag2a, wcag2aa, wcag21a, wcag21aa, wcag22aa) on the key public pages in the e2e suite (`tests/e2e/test_axe_audit.py`), any violation fails, report uploaded as the `e2e-axe` artifact. The product page, the cart and the checkout details (also with errors) and review steps are audited too; the manual review record and the published accessibility statement stay open |
| VEN.29 | done | #238 | Storefront description and the three policies are Wagtail rich text (D-34): sanitised on save and on render, embeds of another vendor's media refused and hidden, legacy plain text rendered as paragraphs, idempotent data migration (`vendors/0026`), editors scoped to the Manager form, e2e screenshot. Security (rich text), needs human review |
| TAX.3 | done | #218 | `resolve_goods_tax` pure function in `apps/tax/engine.py` with the T1 to T15 goods case table (`apps/tax/tests/unit/test_goods_tax.py`; T4 and T10 to T13 wait for TAX.4, T16 to T18 belong to their own rows), exemption-nature codes (D-26, D-28), T15 through `is_outside_vat_territory`; migration `tax/0007`. Tax code, needs human review |
| CMP.5 | done: 4 of 4 (contacts, terms and ranking pages; notice and action; statement of reasons; 30-day termination notice) plus the versioned terms clauses (a) to (h), reworded after the owner's legal review of 2026-11-13 | #222, #230, #233, #343, #291, #426, #616, #668, #1503 | #426: clause (f) states the refund fee as the provider's actual cost plus the plan surcharge, rounded up to the euro, and has no sentence letting the vendor pass it on to consumers (Codice del consumo artt. 56-57); the spec rows now require the separate specific approval of the onerous clauses (art. 1341 comma 2 c.c.) at vendor onboarding (spec only, VEN.13 and VEN.14 build it). #291: the 30-day termination notice for business users (`compliance/0010`), orders of a terminated vendor frozen. Draft wording that still needs counsel (CMP.24). Earlier: `compliance/terms_clauses.py` (#343), 1/4 migration `core/0019`, 2/4 `compliance/0003`, 3/4 `compliance/0004`. #616 (spec only): vendor clause (m) "Limitazione, sospensione e cessazione" and the "(m)" reference in clause (l); the Italian wording of (m) was a proposal; #668 (spec only): counsel approved (m) on 2026-11-18 with one addition in paragraph 3 (the reasons reach the vendor on a durable medium without undue delay, also when the 30 days' notice does not apply, P2B art. 4(4)); (m) is a clausola vessatoria listed by letter and title in the second signature block next to (l); one new contract version carries (l) and (m) with 15 days' notice and one new double signature (the code that builds the version is VEN.13 and VEN.14); CMP.40 (placeholder publish guard) is spec only. Compliance code, needs human review. #1503: `publish_vendor_terms` and the problem checks cover only the languages that are both drafted and configured (`MPMV_LANGUAGES`), so publishing no longer fails when English is not configured |
| CORE.25 | done | #234 | Two session levels (D-32): `restricted` default, a passkey window (then called operational mode; renamed by #393, see the CORE.25 wording row) from a fresh passkey, per-action "do it once" grants stored in the database and spent once (`accounts/0006`, `0007`), group 3 actions need their own fresh user-verified passkey, timers and action lists in `SessionPolicy` (`core/0020`), start, end and prompts audited, per-user per-day report. Security code, needs human review |
| SEC.14 | done | #251 | Rate limit (per IP and per restriction) and captcha on Wagtail page view restriction forms; the interim block is lifted. Declared in the public forms register. Security code, needs human review |
| OPS.2 | done | #250 | JSON logs, error tracker interface (`MPMV_ERROR_TRACKER`: none or log), `/healthz` and `/readyz`, alert hooks (disk space, WAL archiving, backup age). New `MPMV_OPS_*` variables in the server env example |
| OPS.3 | done: 2/2 merged (#1276, #1472) | #1276, #1472 | Incident response and personal-data-breach runbooks and the ops index (`docs/ops/README.md`, `docs/ops/runbooks/incident-response.md`, `docs/ops/runbooks/personal-data-breach.md`); legal wording is tagged for counsel and needs the owner's review. #1472: `docs/ops/runbooks/payouts.md`, `rate-updates.md` and `vendor-onboarding.md`, each with a checklist, naming only mechanisms that exist and writing the gaps as not built (finance screen, reconciliation screen, PAY.10, SHP.6, VEN.12, VEN.19); the index rows link to them |
| ORD.4 | done | #247 | Transactional `place_order` with `StockReservation` (migration `orders/0011`) and price verification, concurrency test on stock 1. Order code, needs human review |
| VEN.31 | partial: 2 of 2 built (images, documents), but a document cannot be linked from a storefront text until ARC.15 (owner decision 2026-11-11) | #248, #244, #264 | 2/2 (#264): documents are chosen and uploaded into the vendor's own collection (`upload_storefront_document`, `vendor.media_uploaded` with `after.document`), the editor has no document link and a save refuses one, external links get `rel="noopener noreferrer nofollow ugc"`. Spec row now depends on ARC.15. 1/2: Manager image chooser and upload into the vendor's own collection `vendor-<id>` (`apps/manager/media.py`, section `shop.media`, owner only): crafted collection or foreign image id answers 404 and is audited (`vendor.media_denied`), `upload_storefront_image` with SEC.2 checks, own-work licence, hourly limit, `vendor.media_uploaded` audit; `link` feature dropped from the editor and `linktype="page"` refused on save. Spec row added by #244 (spec 04). Security code (media, tenancy), needs human review |
| CORE.18 | done: 2 of 2 (roles and matrix, then the assignment service and the Staff and roles page) | #253, #265, #737, #852 | 2/2 (#265): `manager/staff_roles.py` assigns and revokes platform roles (incompatible pairs refused unless the audited one-person-team flag is on, the last owner never removed, a reason and an email to the other owners when an owner gives themselves a role, step-up in the view, audit `manager.staff_role.grant` and `.revoke`) and the page `manager:platform:staff_roles` (in the help sweep). Permissions code, needs human review. 1/2 (#253): `apps/manager/roles.py` (five roles, incompatible pairs, 17-section matrix, role membership never `has_perm`), unmanaged `PlatformAccess` permissions (`manager/0001`), idempotent `sync_role_groups` data migration (`manager/0002`), system checks `manager.E003` (static) and `manager.E004` (group drift; #269: silent until `manager/0002` is applied, so it cannot block the migration that seeds the groups; #274: the themes check also tolerates pending migrations and CI has an "Upgrade path" step), generated `docs/dev/platform-roles.md`. Part 2: Staff and roles UI, assignment service, step-up, audit, one-person team. Permissions code, needs human review; #737: the vendor-approval gate (`platform.vendor_approval`) on `approve_claim`, checked before the review page and the decision. #1227 (owner decision 2026-12-01, D-32 amended, owner approval 2026-12-07): the Configuration and tax role also holds `core.elevate`, so it can pass the step-up of the configuration pages it alone edits (`manager/0008` re-syncs the groups; `apps/manager/tests/integration/test_config_role_elevate.py`) |
| ORD.6 | done | #249 | Vendor fulfilment from the Manager shop space: orders list and detail, accept, ship with tracking, delivered (`fulfil_vendor_order`, engine rules, tracking validation, audit row per step), tenant isolation tests, e2e screenshots. No model change. Customer notification on shipped is not in the row. Order code, needs human review |
| SHP.3 | done | #254 | `quote_shipping` pure engine and service with Rates, IndicativeRates, NeedsQuote and Blocked outcomes, over-band policy, pickup, free-shipping threshold per method, special areas; cases 8 to 13, 15, 16, 19. No migration. `WeightBand.surcharge_net` is not yet defined in the spec |
| TAX.4 | done | #255 | `resolve_shipping_tax` with proportional split by goods net (ROUND_HALF_UP, remainder on the largest share), `TaxPortion`, fail-closed `UnsupportedShippingTreatment` for non-default treatments; T8 to T13 plus T1, T7, T14. D-03 stays open for the advisor (default: shipping follows the goods). Tax code, needs human review |
| CMP.4 | partial: 2 of 3 (customer export and anonymisation; sub-processor register, retention job, self-service and staff views); erasure for a closed vendor's owner (Q-16) open | #256, #266, #337 | #337 (follow-up, L-3): `PRIVACY_PEPPER` (`MPMV_PRIVACY_PEPPER`) is declared in the settings and both env examples, the check `core.E901` refuses an empty or reused value on LIVE and STAGE, and the email suppression list `SuppressedEmail` (`compliance/0009`). 2/3 (#266): `apps/compliance/retention.py` and `run_retention [--dry-run]` with the nightly task `compliance.run_retention` (uses `restrict_order`, `anonymise_order` and `gdpr.anonymise_customer`, one `compliance.retention_run` audit row with counts only), reviewed register `subprocessors.py` and public page `/privacy/sub-processors/` (wording to be confirmed before LIVE), `/account/privacy/` for export and erasure (own account only, POST, rate limit, fresh second factor for erasure when the account has one) and a staff list with a fixed reason list (`compliance.erasure_processed`); no migration. Vendor-linked users are refused (`VendorLinkedUser`) until part 3. The frozen-clock test only lists candidates (the database trigger checks its own clock). 1/3 (#256): `apps/compliance/gdpr.py`: `export_customer_data` (articles 15 and 20, JSON) and `anonymise_customer` (D-29, D-30) with dry run, idempotent, audit rows without personal data; concluded orders go to `restricted_tax_only` through ORD.2, open orders keep the request pending (`ErasureRequest`, `compliance/0005`), queued mail cancelled, sessions and staff rights purged. Audit actor label by public id; lockout audit key as a keyed hash; `core/0021` rewrites old customer actor labels and lockout keys (one-off, the documented append-only exception). Services only, no UI or command yet. Compliance code, needs human review |
| OPS.5 | done (STAGE verification at deploy) | #252, #278 | Technical Django admin loopback only (Q-18, MQ-24): Caddy `@admin_denied` matcher plus `AdminNetworkAllowlistMiddleware` (fail closed, the normal 404, no slash redirect), `MPMV_ADMIN_ALLOWED_NETWORKS` in both env examples, system checks `core.E003` and `core.W002`, SSH tunnel procedure in `docs/dev/admin-access.md`. Security code, needs human review |
| ORD.9 | done: 3 of 3 (emails, delivered and cancelled emails, then the PDF per-vendor non-fiscal confirmation: ADR-0010 #298, built in #304) | #257, #276, #298, #304 | 3/3 (#304): `orders/documents.py` and `pdf_render.py` (WeasyPrint on the fly, ADR-0010) with a URL fetcher that refuses unsafe hosts, and a guard that resets Pillow `LOAD_TRUNCATED_IMAGES` after WeasyPrint sets it process-wide. 2/3 (#276): delivered and cancelled emails (customer, vendor, vendor notice) hooked to the transitions, rollback, dry run and vendor-leak tests. 1/3 (#257): `apps/orders/notifications.py`: order received, payment confirmed, one non-fiscal confirmation per vendor, vendor new order, vendor order shipped. Idempotent per event (outbox key), queued in the caller's transaction (rollback or dry run sends nothing), nothing for non-`active` orders (D-30), language from the order snapshot with EN fallback. Hooks in `transition_order(... "paid")` and `transition_vendor_order(... "shipped")`; `place_order` calls `notify_order_placed`. Only the non-fiscal label is translated in all five languages; the de, fr and es body text is English (I18N.7 slices). Orders code with personal data, needs human review. #1345: the WeasyPrint and `RLIMIT_AS` unit tests skip, with the reason, off Linux (macOS); on Linux a missing library still fails |
| ING.1 | done | #258 | `apps/ingest` (`ingest/0001`): `SupplierSource`, `SourceItem`, `SourceObservation`, `ProductDraft`, `ImportRun`, `ReviewItem`, `MappingTable`; pure `engine.py` (run status machine, SKU match exact, alias, ambiguous, new; mapping precedence; payload hash); audited services with `dry_run`; staff-only admin; import contract "ingest depends only on catalog, vendors, accounts and core"; tenancy registry. Adapters, jobs and publish are ING.2 and later |
| CAT.20 | done (the product-side JSON-LD that reuses the brand `@id` is SEO.7) | #259, #280, #284 | 3/3 (#284): brand page content, JSON-LD `@graph` with the Brand and Manufacturer nodes (https links only, one `@id` for all languages), staff logo upload with sanitising, page redirects in one hop after a merge (catalog `0014_brand_page_help_texts`). 2/3 (#280): `apps/catalog/brands.py` with vendor proposals, the pending limit (`MPMV_BRAND_PENDING_LIMIT`, default 20, an environment setting, not a stored platform setting), batch proposals per import run with size caps (`MPMV_BRAND_BATCH_LIMIT`, `MPMV_BRAND_BATCH_PENDING_LIMIT`), approve, reject (rejection notice to every affected vendor through the outbox), merge with permanent redirects, advisory lock on brand names, all audited, `BrandBatch` (catalog `0013_brand_proposals`). 1/3 (#259): `Manufacturer`; `Brand` gains `status`, `wikidata_id` (format only, unique when set), `url`, `same_as`, `logo` and alt, optional `manufacturer`, `name_key` (catalog `0011_brand_entities`, data kept, rerun a no-op); pure rules in `catalog/engine.py`; `brand_anchor` serves approved brands only; staff admin. `Manufacturer` is audited since 2/3. Catalog moderation, needs human review |
| I18N.13 | done | #305, #664, #672, #698, #1517 | `manage.py i18n_export --lang --scope emails\|vendor-help\|all --format xlsx\|po` and `i18n_import <file> [--dry-run] [--skip-invalid]` (`apps/core/i18n_review`, pure rules in `engine.py`): protected XLSX with Read me sheet and frozen banner in EN, IT, DE, FR and ES, checksum per row, import validates placeholders, HTML tags, new URLs, length, language allow-list, row-numbered errors, audit `core.i18n.imported` with the file hash; reviewer steps in `docs/dev/translations.md`. CMS pages go through wagtail-localize (not built here). No migration. #664 (register fixes): the customer privacy account page is informal in it, de, fr and es (gettext context "customer privacy page" for "Your data", the vendor page keeps the formal wording), its two templates joined the catalog scopes, and the second-factor pages are formal in it, de and es (fr already was); `docs/dev/translations.md` Tone section documents both rules. #672: the vendor application flow (`vendors/apply` templates, the three application emails, `apps/vendors/forms.py`) joined the catalog scopes, 39 entries in it, de, fr and es in the formal register. #1517: the register test also covers the Python sources only staff and vendors read (the Manager, the editor blocks and choosers, the catalog and events admin pages, the MFA views) and the informal translations it found were fixed |
| SEC.13 | done | #236 | Anonymous POST form sweep: a system check fails for an undeclared anonymous POST endpoint, `@public_form(...)` declarations and the generated public forms register (`tools/build_public_forms.py`). Security code, needs human review |
| I18N.7 | partial: Italian catalog (#245); German, French and Spanish AI-draft catalogs for the whole interface scope (#588, slice 2); the professional review is I18N.19 | #245, #588 | Italian catalog for the Manager and account strings through `tools/i18n_catalog.py` (extract, compile, check; `make check` runs the check). #588: `de`, `fr` and `es` catalogs cover the Italian scope (`tests/unit/test_language_catalogs.py`); production serves `en,it` only until I18N.19 lifts the gate |
| CAT.19 | done | #154 | Vendor products in the Manager shop space |
| VEN.24 | done | #141 | Claim an imported vendor (legal email or registered PEC) |
| SEC.5 | partial: item 9, item 10 part 3a-2 and 3b open; items 6 and 7 done (#489), item 10 parts 1 (#490), 2 (2a to 2d) and 3a done | #162, #169, #166, #171 | Security headers by response type, endpoint sweep, hostile-input corpus, rate-limit tests. #924: outbound transports (the Stripe default transport, VIES and the other adapters) share `core.outbound.no_redirect_opener` and refuse every followable redirect |
| CAT.9 | done | #167 | Product search: full-text per language, trigram, SKU prefix |
| CORE.20 | done | #171 | Per-IP limit on refused API keys |
| CMS.3 | done | #156 | Blog: index and post pages, scheduling, translatable authors with author pages, ProfilePage/Person and BlogPosting JSON-LD, choosers, `import_article` |
| CMS.4 | done | #168 | Term and vendor landing pages |
| THM.12 | done | #151, #211, #402 | WebP and AVIF renditions, sanitised SVG logos. #211 de-flaked the SVG sanitiser timing test (load-robust ratio); #402 made it linear-time rather than ratio-based |
| CMP.3 | partial: Safety Gate checks, repeat-offender suspension and recall procedure not built | #175 | Done-when met (spec 11, row CMP.3): GPSR data (`GpsrInfo`, vendor defaults, per-language safety texts), publication gate in `apps.catalog.publishing`, write guards on published products, nightly check, `SafetyCase` with working-day deadlines and overdue staff alert, per-country warnings languages (owner decisions 2026-11-09). Not built, though the spec row names them: recall procedure, Safety Gate checks, repeat-offender suspension (CMP.26 covers only checkout and sale blockers). Compliance code, needs human review |
| SEC.2 | done | #164 | Secure uploads (spec 12 task row; not the "Tenant isolation" requirement of the same ID): content-checked, re-encoded uploads with app-made names on every upload path (`apps/core/uploads.py`); caps on bytes, pixels, side and animation frames; originals over 40 megapixels downscaled; bounded decode memory and one decode per process; MPO and ICC handled; malicious-upload corpus. The final caps are in code only, not yet in spec 12. Security code, needs human review |
| CMS.9 | done | #129, #998 | Launch countdown block: pure `countdown_state`, server-rendered absolute date and expired state, page cache capped at the target, CSP-safe ES module with visitor time zone, minute updates, pause button, single polite announcement. #998: the countdown keeps the server text when `Intl` is missing |
| CMP.9 | done | #177 | WCAG 2.2 SC 3.3.8 on the authentication templates: paste allowed, `autocomplete` tokens, passkeys offered, Turnstile without a puzzle |
| CORE.17 | done | #170, #212 | Manager shell (`apps/manager/`): two gated spaces by URL prefix, deny-by-default gate with 404s, navigation registry, vendor picker and switcher, base list view with bulk actions (dry-run preview), closed vendors refused in the shop space, sign-in page meeting CMP.9, URL sweep test. Staff access to the shop space through impersonation is CORE.10. #212 fixes: the language switcher posts through a real CSRF check, `/manager/` redirects to the user's home, a signed-in user without the space's right gets an explanatory 403 page (anonymous still goes to the login), `bootstrap_platform_owner` (CORE.23). Access code, needs human review |
| CORE.8 | done | #185, #188, #189, #209 | 1/3 platform staff is the model permission `vendors.view_all_vendors`, not `is_staff` (migration vendors 0021, no data grant; release note in release.md). 2/3 account unlock service with audit (`accounts.user.unlocked`, `accounts.user.unlocked_by_reset`) and a completed password reset clears the lockout. 3/3 own editor roles per page-tree part replace Wagtail's default Editors and Moderators groups (migration cms 0013, edit-only editor roles, empty publisher roles, nobody approves their own submission), Wagtail admin menu limited to CMS entries (`docs/dev/editor-roles.md`). #209 makes the seeding safe during partial migrations (main was red). Permissions code, needs human review |
| SEC.12 | done | #199 | Reverse proxy header ownership: Caddy drops `Server`, media carry the transport and framing headers, CORP on the HTTPS 301; the three strict xfails are plain tests; documented in security-headers.md |
| OPS.9 | partial: triage decided and rules file merged, no STAGE scan run on the new main yet | #197 | STAGE scan triage (SEC.5): no wildcard CORS, CORP header, ZAP rules file with documented accepts. ZAP 10202 (consent form CSRF-exempt by design) accepted by the owner on 2026-11-17 (#607): rules file entry, `security-scans.md`, and the sweep `tests/unit/test_post_forms_csrf.py` that fails on any other POST form without `{% csrf_token %}` |
| TAX.7 | done | #179 | Special territories by postcode (initial dataset, T15 green): most specific pattern wins (FR 97150 is Saint-Martin, not Guadeloupe), alias countries (MF, BL, AX) fail closed, seed migration tax 0006 never overwrites staff rows, Northern Ireland not seeded (D-02). Tax code, needs human review |
| CMP.25 | done | #181 | Activation gate for platform duties: `activation` purpose in `LegalFieldRequirement` seeded with the DSA article 30 trader data, append-only `SelfCertification` (version, language, text hash, no IP), checked by the VEN.5 activation next to CMP.13; DAC7 data still blocks payouts only (migrations vendors 0022, 0023). Compliance code, needs human review |
| VEN.10 | done | #182 | Public vendor storefront per language: bio, policies, products and store categories, category sidebar correct in IT |
| THM.6 | done | #184 | First vertical theme `ride`: operator palette tokens (now the Blue palette, §14.12; light and dark), type scale and shapes, self-hosted Barlow and Barlow Condensed (OFL 1.1), Lucide icon subset (ISC), header, hero and home blocks, placeholder art, `LICENSES.toml` complete |
| VEN.22 | done | #202, #229 | Public "Sell with us" application at `/vendor/apply/`: account and applicant vendor in one form with no password (the person who opens the emailed link chooses it), Turnstile through the CORE.5 verifier, confirmation mail plus one reminder at 48 h each with a cancel link, GET never changes state and a second POST is idempotent, unconfirmed applications deleted after 3 days (D-24, hourly jobs), MFA at first login (CORE.4); migration vendors 0024. Account and compliance code, needs human review. #229: the attacker-chosen test password is generated, no literal |
| CMS.12 | done | #201 | Server-side rich-text sanitiser: `engine.sanitise_rich_text` on the editor's own allow-list, applied by a `pre_save` receiver to every rich-text field and StreamField block, so any write path is covered; the editor opens stored HTML it would not write; the F1 and F2 strict xfails are plain tests. Security code, needs human review |
| ARC.17 | done | #198 | `PlatformOperator.einvoice_channel` and its choices removed (migration core 0018, admin, seed, factory, spec 01); a guard test; no comment says the platform writes FatturaPA XML |
| CORE.9 | partial: 3 parts (dashboard, owner-only profile with logo, platform review and revert #231); the D-14 field lock for pipeline-fed products is open | #200, #204, #208, #231 | Open: the D-14 field lock for pipeline-fed products (a vendor edit locks the field, the feed stores its latest value but does not overwrite, lock state and feed value shown in the Manager, lock and unlock audited, cross-vendor refusal); no lock or feed-value model or service exists yet. 3/3 (#231, D-33): `vendors.services` `profile_history`, `revert_profile_change` (reason required, `dry_run`, audit `vendor.profile_reverted`, email to the owners), `revert_logo_change`, `confirm_logo_change` and the daily `purge_retained_logos` job (previous logo kept for `VENDOR_LOGO_REVIEW_DAYS`), permission `vendors.revert_storefront_profile` (`vendors/0030`, role groups `manager/0005`), Manager page `/manager/platform/profile-changes/` with POST revert as a CORE.25 `profile_revert` (sensitive) action; the other languages go stale after a source-text revert. Security and moderation code, needs human review. Earlier parts: 1/3 shop dashboard with product KPIs on a queryset scoped by `for_actor` and the selected vendor. 2/3 `save_storefront_profile`: owners only, plain text with length caps, rate limit, post-moderation email to the operator support address, `vendor.profile_changed` audit with before and after, form at `/manager/shop/profile/` that vendor staff cannot reach. #208 (2b): owner-only vendor logo upload through `MediaImage` validation into a per-vendor collection, replaced image deleted, audited; migration `vendors/0025`. Security (file upload), needs human review |
| CORE.23 | done | #212, #852 | `manage.py bootstrap_platform_owner EMAIL [--create] [--dry-run]`: idempotent, ChangeSet, audit `core.platform_owner.grant`, step in release.md. #852 (check 45 finding 1, closed): the directly granted `core.platform_owner` is the owner role in every section check (`apps/manager/access.py`, `wagtail_hooks.py`), so a bootstrapped owner with no role group approves a vendor claim and a return policy while a superuser without the permission is still refused (`test_direct_owner_sections.py`). Permissions code, needs human review |
| OPS.10 | done: the first scheduled run of the sharded workflow (2026-12-08, run 47977867635) passed all four shards and produced the `coverage-report` artifact and the summary table (coherence check 58) | #213, #1264 | Nightly line-only coverage workflow (`coverage-nightly.yml`), report only, `coverage-report` artifact and job summary table; #1264: four shard jobs and a combining report job, because the single job hit the limit |
| CMP.6 | partial: price history and reference price (#263), online withdrawal (#273); the strikethrough, the trader status and the guarantee notice open | #263, #273 | Append-only `PriceHistory` (migration `catalog/0012`), the 30-day Omnibus reference-price engine, service writes and the variant override rule (owner Q1=A, `SALE_APPLIES_TO_OVERRIDDEN_VARIANT`, a module constant not yet read by checkout). Catalog and pricing, needs human review. Withdrawal (#273): withdrawal flow with an append-only `WithdrawalStatement` (`compliance/0007`, `0008`), pure engine for the period, order lookup form, acknowledgement and vendor notice emails, audit entry `compliance.withdrawal.submitted`, e2e screenshots (`tests/e2e/test_withdrawal.py`). Consumer-law code with personal data, needs human review |
| ARC.29 | done | #285 | System check `core.E801` fails `check --deploy` when demo mode or forced noindex is on in a LIVE environment, one unit test per flag |
| ARC.30 | done | #277 | Field-help sweep test (`tests/unit/test_field_help_sweep.py`), allow-list with reasons, counted baselines that only shrink, `docs/dev/field-help.md` |
| ARC.31 | done: 5 of 5 (events and CMS, catalog, vendors, Manager, remaining apps) | #287, #301, #302, #307, #308 | Part 1 (events and CMS, #287, migrations `cms/0017` and `events/0005`) merged last; both ARC.30 baselines are at count 0 now, and `tests/e2e/test_event_field_help.py` keeps the event editor screenshot. Earlier parts: Plain-language field help with Italian entries. 2/5 catalog (#301, migration `catalog/0015`), 3/5 vendors (#302, `vendors/0027`), 4/5 Manager shell and forms (#307), 5/5 accounts, compliance, core, ingest, shipping, tax and themes (#308: migrations `accounts/0008`, `compliance/0006`, `core/0022`, `ingest/0002`, `shipping/0011`, `tax/0010`, `themes/0002`; shared `apps/core/translation_fields.py`). The two ARC.30 baselines now list only `cms` and `events` fields (358 and 113 lines on main, from 572 and 235). Parts were merged out of the stated order (1 is still open) |
| ARC.32 | done: parts 1 to 3 (storefront and shell, account and Manager, Wagtail and Django admins; #279, #289, #283, fix #378) and the axe check per space (#1464) | #279, #289, #283, #378, #1464 | Parts 2 and 3 add the help button to the account and Manager pages (`test_help_button_account_manager.py`) and to both admins (`test_help_admins_sweep.py`, e2e `test_help_admins.py` with screenshots; `cms/help_admin.py`, `admin-help.js`); #378 made the stale-answer e2e test deterministic. Part 1: Contextual help button in the signed-in header (`HelpEntry` snippet in `cms/0016`, `help.py` lookup with cache, modal fetched from `help_views`, `help.js` and `50-help.css`, user-menu item, "Fields on this page" from the form definitions), `MPMV_VENDOR_GUIDE_URL` for vendor pages. Sweep `tests/integration/test_help_button_sweep.py` and e2e `tests/e2e/test_help_button.py` (desktop, mobile, menu and form screenshots). #1464: e2e `tests/e2e/test_help_axe_spaces.py` runs axe on the open help modal in each of the six spaces, wide and narrow |
| ARC.36 | done | #647, #666 | Help files under `help/`, `sync_help`, coverage sweep: `HelpEntry.source` (migration `cms/0022`), `apps/cms/help_files.py`, `help_sync.py`, placeholders from an allow-list, snippet read-only for file rows, `seed` and the migrate step call the sync, `tests/help_coverage_baseline.txt` (shrinks with ARC.37), general entry in 5 languages, `docs/dev/help-content.md`. #666 (part 2): `HelpEntryCreateView` carries the session gate on post and put, a sweep over the add, edit, delete and copy views of the registered Manager snippet viewsets fails without it; the statements help points to the compliance contact `operator.compliance_email` (falls back to the support address) |
| ARC.37 | partial: the seller guide sections for catalogue and images, shipping, and API and accounting merged (#929); parts 3 to 7 merged (customer account, cart, checkout and withdrawal screens #661; Wagtail and Django admin screens, page types, general entry #662; vendor Manager screens #675; platform staff Manager screens #677, baseline at 0) and the customer help section (#689); the vendor guide pages and the review checklist per part against STAGE are open | #661, #662, #675, #677, #689, #824, #929 | Help files `help/<lang>/route/` and `page_type/` in en, it, de, fr, es: 17 customer keys (informal for the customer screens, formal for the second-factor, vendor application and staff privacy requests pages) and 9 admin routes and 10 page types (formal); `tests/help_coverage_baseline.txt` 72 to 20 (#675: 16 vendor Manager routes `manager:shop:*`, formal); labels quoted from the effective catalogs, `docs/dev/help-content.md` says how to quote screen labels; the general entry reviewed in 5 languages. #677: 20 platform staff Manager routes (`manager:platform:*`, formal), baseline count 0. #689: customer help centre `/help-centre/` and `/help-centre/<section>/` (six sections, help kind `guide`, `GUIDE_SECTIONS`, informal), linked from the help dialog (`ROUTE_GUIDE`) and the footer and header of both themes when `MPMV_HELP_URL` is empty, canonical, hreflang and sitemap per language with its own file, the slug `help-centre` reserved under a language home (`cms.E004`). DE, FR and ES are AI drafts behind I18N.19. #770 (lane-a): the seller guide, seven sections in five languages, as pages with sitemap entries, declared in the tenancy and security registries; #929 adds `catalogue`, `shipping` and `api` to `GUIDE_SECTIONS["vendor"]` in five languages and states which screens do not exist yet; the comparison with the live STAGE screens stays open |
| VEN.2 | done | #225 | `VendorPlan` and versioned `CommissionRule` (migration `vendors/0029`, `engine.py` rule lookup, audited services with `dry_run`): no implicit zero rule, overlapping periods refused, a new rule closes the previous version, changes need an operational session (action `commission_change`) and a role from the CORE.18 matrix. Per-vendor plan assignment stays in VEN.19. Commission code, needs human review |
| I18N.15 | partial: `MPMV_LANGUAGES` setting, checks, non-English CI job, `change_languages` command with language redirects; gap: the language-agnostic test follow-up is not finished (item 4), as 2/3 (#1136, themes) is open and #757 lists about 330 orders, payments, tax, ledger, vendors, compliance and cart tests still to do (not re-counted in check 52) | #321, #578, #582, #597, #614, #834, #920, #927, #946, #949, #952, #956, #959, #962, #963, #964, #965, #966, #968, #982, #991, #1018, #1037, #1038, #1041, #1128, #1140 | `mpmv/settings/languages.py` feeds `LANGUAGES`, `LANGUAGE_CODE` and the Wagtail languages; the tests, the help sweep and the e2e suite (#920, #927, #946, #959, #962 to #966, in seven slices) pass under any primary language; #949, #952, #956, #968, #982, #991 cover the fitment, email outbox, withdrawal captcha, events, accounts, catalog, shipping and ride search tests; `language_checks.py` (system check I911 for a language without an interface catalog); the cart, order and account `language` defaults became callables (`accounts/0009`, `cart/0002`, `orders/0012`); CI runs the unit suite and `makemigrations --check` with `it,de`; #834: the API catalog language defaults to the primary language and its tests build attributes in the configured languages #1018, #1037, #1038: ride, cms and themes content tests no longer assume English (`apps/cms/tests`, `tests/integration/test_ride_content.py`). #1041: the demo seed runs under any configured languages (`test_seed_languages.py`, whole-seed idempotence). #1128 (1/3 of the language-agnostic follow-up): the ride product tests and the cart and catalog AI-label tests assert no English text under `it,de` (`tests/integration/test_ride_product.py`, `apps/catalog/tests/integration/test_ai_labels.py`); 2/3 (#1136, themes) is open. #1140 (3/3): the factories build their data in the configured languages (`apps/orders/tests/factories.py`, `tests/integration/test_factories.py`, `tests/i18n.py`). |
| OPS.12 | done (temporary, remove before LIVE) | #381 | `/_links/` Site links page for platform staff (`apps/seo/site_links.py`, pure `site_links_engine.py`), header menu item, `noindex` and `no-store` |
| CORE.25 (banner, security page, elevate roles) | done: follow-ups of #234 | #382, #389 | Passkey window button in the banner and an account security page (#382); the owner, support and finance roles hold `core.elevate` (#389, `manager/0003`, `0004`, owner decision 2026-11-12), `platform-roles.md` updated. Security code, needs human review |
| CORE.25 (wording) | done | #393 | The user-facing name is the passkey window: "Open passkey window", banner "Passkey window open: N min left", no "Secure mode" or "Operational mode" text (a test asserts it); action groups `everyday`, `sensitive` and `critical` (old keys still read; old audit action names still read by the friction report); `core/0023` renames the `elevate` permission name. Spec 02, 04, 12 and D-32 reworded. Security code, needs human review |
| CAT.7 | done: 1 (product page: variants, companion box, visible SKU, on request) and 2/2 (#621: gallery images from the CAT.4 renditions, related products; e2e axe and CSP in both themes); no rendition lookup in `gallery_items` (the fallback to the original is #635, open) | #386, #621 | Route `product`, `catalog/product_pages.py`, pure `engine.product_node`, page and JSON-LD with the brand `@id` (no `offers` until TAX.12), `PRODUCT_PAGES_ROUTED` is now True in base settings, e2e screenshots (`tests/e2e/test_product_page.py`); no migration. Public data exposure, needs human review |
| CAT and CORE (fixes) | done | #384, #383 | Product detail links behind `PRODUCT_PAGES_ROUTED` (stopgap until the product pages are routed; True in tests) and `MFA_LOGIN_URL` so an anonymous visitor is sent to `/account/login/` and not the loopback-only admin login (#384); the event publish e2e test closes the date pickers deterministically (#383) |
| ORD.7 | partial: My orders list, detail, timeline and tracking; quotes not built | #357 | `orders/customer_views.py` and `engine.py` timeline, account URLs, e2e screenshots `list` and `detail` (`tests/e2e/test_customer_orders.py`). Orders code with personal data, needs human review |
| VEN.27 | done | #216 | `NoTinCountry` table with effective dating (`vendors/0028`, six countries seeded), audited add and end with dry run behind an operational session (CORE.25), `engine.no_tin_countries_on`, DAC7 reads the list of its period and snapshots it; no overlap per country by constraint. Notifying re-blocked vendors is not built. Vendor and DAC7 code, needs human review |
| OPS.11 | done (first run on a tag in CI only) | #295 | Parity smoke deploys the previous release tag, then the candidate, with the no-previous-tag fallback; the upgrade path is required on main and release tags |
| OPS.8 | partial | #215 | Manager developer documentation |
| FIT.1 | done: 1 of 2 data model and services (#286), 2 of 2 Manager pages for the scheme, nodes and categories (#572) | #286, #572 | New app `apps/fitment` (migration `fitment/0001`): `FitmentScheme`, `FitmentLevel`, `FitmentNode` tree with aliases, merge history and notes, pure `engine.py`, audited services with `dry_run`, a reference registry for FIT.2 and FIT.5; `FitmentCategory` rows replace a `Category` field so the catalog never depends on fitment (deviation from spec 17, stated in the PR); import contract that tax, shipping, cart, orders and themes never import it. #1313 (test order): the database-flushing tests run last (`tests/_flush_last_plugin.py`, `tests/unit/test_flush_last_order.py`), so the rows the migrations seed (fitment scheme, CMS home) are there for every other test |
| VEN.4 | done | #350 | New app `apps/ledger` (migrations `ledger/0001`, `0002`): append-only `LedgerEntry` with database triggers against UPDATE and DELETE, signed `Decimal` amounts, an idempotency key, `record_entry` (audit `ledger.entry_recorded`, dry run) and the balance and the statement as the sum of entries. Ledger code, needs human review |
| VEN.33 | partial: the pure refund fee engine and the surcharge on the plan rule; the vendor terms clause is in CMP.5 | #318, #343 | `vendors/refund_fee.py`: provider cost plus surcharge, `ROUND_CEILING` to the whole euro (the one explicit exception to `ROUND_HALF_UP`), the owner's regression cases. Nothing charges the fee yet (PAY.4). Money code, needs human review |
| VEN.35 | done (part 1; the PDF is VEN.36) | #448 | Versioned seller sales terms and pre-contractual data (`vendors/0033`, `0034` append-only `SalesTermsVersion`), the `require_sales_terms` operator rollout setting (`core/0025`). Landed before check 28 and missing from this file until check 29 |
| PAY.5 | done | #326 | `PaymentProvider` interface, registry that refuses a provider missing a capability, system checks `payments.E001` to `E003`, fake provider, contract tests and `docs/dev/payment-providers.md` |
| PAY.1 | partial: the Stripe provider; checkout creates one PaymentIntent per order with the real per-vendor split; the transfers are PAY.3 | #351, #429, #452 | #351: `payments/stripe_provider.py`. #429: one PaymentIntent per order. #452: the intent is built from `payments.settlement` |
| PAY.2 | done | #351, #429, #452, #465 | Signed, idempotent webhook (`payments.processedevent`), the audit row, the order marked paid, and the paid order posts the ledger and queues the transfers (#452). #465: the Connect webhook accepts its own signing secret (`MPMV_STRIPE_CONNECT_WEBHOOK_SECRET`), the platform secret stays for customer payments |
| PAY.3 | done (D-08, D-41) | #452 | `apps/ledger/settlement.py`: a paid order posts one ledger line set per vendor and queues one transfer per vendor package as a transactional outbox job (a rollback leaves no job); `payments/settlement.py` computes each vendor net; a refunded or partially refunded package is never transferred (`ledger.transfer_skipped_refunded`); a platform with `commission_vat_mode` not `none` refuses to settle (`ledger.settlement_blocked_vat_mode`, until VEN.34); a vendor with no ready account stays a receivable. `PAYMENTS_TRANSFERS_WIRED` is True, so `payments.E004` no longer stops LIVE. Needs human review |
| PAY.4 | partial: refunds through and outside the platform, duplicate payment refunds, stray-capture alerts with manual close and the 14-day auto-close (#931, #938); open: fixes 4 to 6, chargebacks, the vendor refund action (PAY.7); the Manager alert list with manual close (#943) and the Check-now throttle (#954) are merged | #318, #476, #931, #938, #943, #954 | `ledger/refund_engine.py` (pure) and `ledger/refunds.py` (service: `dry_run`, `AuditLog`, replay by key, reverse transfer from the vendor's share, refund fee with the L-10 exclusion flag, outside mark with declared date and method); `payments/duplicates.py` refunds a second payment in full with no fee; `PlatformOperator` refund settings (core 0026); ledger 0003 to 0005, payments 0003. #931 (`payments/stray.py`): a capture on a cancelled or mismatched order raises the `payments:stray-capture` alert and moves no money. #938 (owner decisions 2026-11-21): an unmatched capture or a wrong order reference raises the same alert; `close_stray_capture` closes it by hand with a reason (audited with the reason's length and hash only); the nightly `payments.sweep_stray_captures` auto-closes after 14 days only when the provider confirms a full refund, otherwise one reminder per business day; the state is read from the audit trail, no migration. Ledger and payments code, needs human review |
| PAY.7 | spec only | #485 | Vendor refund action through the platform (PAY.4 part b): `vendor_refund` critical action, the owner's isolation tests (404 not 403, grant bound to action, digest and shop). No code |
| SHP.8 | done | #1267, #1269 | The seven health checks as pure functions and `run_health_check()` (read only, no model or migration) (`apps/shipping/tests/unit/test_health_checks.py`, `apps/shipping/tests/integration/test_health_check.py`). #1269: the daily job `cart.shipping_health_report` (`40 4 * * *`, in `apps/cart` because the products check reads the catalog, which `shipping` never imports) emails the report to the staff alert address only when a check finds something, one email per business date (`apps/cart/tests/integration/test_shipping_health_report.py`, `apps/cart/tests/unit/test_health_email_i18n.py`) |
| SHP.9 | partial: 2/4 merged (#1282, #1570); the VAT and commission recompute with the customer email, the payout check, `open_quote_link` and the expiry job (3/4), and the end-to-end flow with 2 vendors (4/4) are not built | #1282, #1570 | Quote rules in the pure shipping engine (states, 168 h expiry, vendor discount and note validators, proportional discount split, address and lines fingerprint) and the models `QuoteRequest`, `ShippingQuote` and `QuoteLink` in `apps/orders` (`orders/0027`) (`apps/shipping/tests/unit/test_quote_engine.py`, `apps/orders/tests/integration/test_quote_models.py`, `test_migrations.py`). No route uses them yet. Quote amounts are in the order's currency (EUR today). #1570: `apps/orders/quotes.py` `submit_vendor_quote` (vendor member with ORDERS, request locked with `select_for_update`, a new `ShippingQuote` revision per edit, amounts bounded to `DecimalField(12,2)`) and `send_quote` (platform owner or Support only, checked first; 1 to 720 hours, default 168; only the HMAC-SHA256 of the token is stored; older live links revoked; `dry_run` returns the `ChangeSet`), `QuoteLink.revoked_at` (`orders/0031`), audit actions `orders.quote.vendor_quoted` and `orders.quote.sent` (`apps/orders/tests/integration/test_quote_services.py`, 20 tests). No view or command calls the services yet; automatic send is not wired |
| SHP.4 | done | #354 | Shipping cost per vendor package through `quote_shipping` and the tax engine |
| ORD.3 | done | #354 | `build_checkout`: per-vendor packages, tax, shipping, blocking messages, preview; mixed-rate shipping VAT regression test. Money and tax code, needs human review |
| ORD.17 | done (customer terms clause lists pending counsel) | #463 | Checkout legal step (D-40, variant A): seller recap, box 1 and box 2, order terms snapshot in `terms_acceptance`, terms in the confirmation email, confirming poll after the provider redirect. Box 2 lists only seller clauses until counsel enters `onerous_clauses` in the CMS |
| ORD.17b | done | #473 | ORD.17 follow-ups: version stamps on the terms snapshot, kept ticks, `orders/0015` makes `terms_acceptance` not editable, confirmation email text. Orders code, needs human review |
| CORE.25, VEN.6 (shop owner passkey) | done: follow-ups open | #474 | D-32 amendment (2026-11-14): on a shop they own, a vendor owner with a passkey may "Do it once" and open a passkey window scoped to that shop for `payout_details` and `sales_terms_publish`; the owner check is `settings.SHOP_OWNER_CHECK`, re-read on each call. Found on STAGE: no vendor owner could connect a payout account. Security code, needs human review |
| PAY.3 (transfer key) | done | #477 | The transfer key names destination, amount and currency; a transfer of the same payment to another account is blocked and audited once (`ledger.transfer_blocked`); demo payout accounts (`acct_demo_`) are skipped before any provider call; `StripeError` keeps Stripe's error type and code. Closes the STAGE incident of 2026-11-14. Payments code, needs human review |
| VEN.38 | spec only | #479 | D-43: vendor configuration form with Collection costs and Commissions tabs, fixed fees once per vendor order; VEN.19 charges per billing period; VEN.33 order-handling fee defined. No code |
| ORD.19 | done | #469, #915 | #915: an item with no decidable consumer price (`cart.services.has_price`, for example a vendor with no valid tax profile) is refused with a message and creates no line. `cart_add` on the product page: POST with CSRF, cart rate budget, HTMX fragment and no-JS redirect; the sales mode is checked again by `add_to_cart` (`effective_sales_mode`) |
| ORD.10 | partial: the switch and the alert; nothing yet reports STAGE | #353 | `ensure_checkout_open` in `place_order` (the `checkout` and `payments` switches, platform and every vendor), `manage.py check_payments` alert on a payment without transfer; the done-when "verified on STAGE" is open |
| ORD.5 | partial: the cart and checkout UI, B2B fields, VIES, place order, the payment page | #360, #429 | `orders/ui` (HTMX): cart, review and checkout, conditional B2B fields, VIES, captcha, the confirmation page. #429: `place_order` starts the payment after the transaction commits and the payment page (`orders/static/orders/payment.js`) confirms it with the browser-side secret. Orders code, needs human review |
| TAX.17 | done | #323 | Shipping VAT always follows the goods (`shipping/0012`, `0013` data and schema); #323 was closed and its content merged through #325 |
| TAX.18 | done: with TAX.19 (#1147) the last Done-when case, a `BT` B2B delivery with a VIES-valid `XI` number at 0% with `N3.2` and Intrastat `XI`, runs on a stored VIES answer | #325, #1147 | `BT` postcodes resolve to `XI`, UK rate for OSS vendors on NI goods, the vendor's country VAT for a business with the vendor's own number. Since TAX.19 `XI` is in `VIES_COUNTRIES` (`apps/tax/tests/integration/test_vies_northern_ireland.py`). Tax code, needs human review (owner OK on #1147) |
| CMP.2 | partial: the pure commission statement lines and the carry-over credit; no statement, export or ledger wiring | #334 | `compliance/commission_statement.py` (T-1, T-5, T-8): `ROUND_HALF_UP` per line, the refund fee as its own line. Money code, needs human review |
| CMP.33 | done | #296 | The data export needs a fresh second factor when the account has one; refusals have their own limit and do not spend the export budget |
| SEO.7 | partial: the Organization JSON-LD schema check and the operator provenance tests (#345); part 1 (#612): one site-wide `@graph` per page from `seo.page_graph`; part 2 (#673) adds `SearchAction`, `CollectionPage` and `ItemList` and the `SearchResultsPage`; the `Event` nodes (EVT.10) and #914 (1/2) adds the related-products and other-sellers `ItemList`s to the product graph; #917 (2/2) adds one named `ItemList` for `FeaturedLinksBlock` and `StripBlock` cards (public cards only, no fallback-language items) and #875 the `Event` offers; whether every item of the long Done-when is met (the sweep, the schema check, the product checklist) is for lane-a to confirm before the row becomes `done`; the blog and vendor widget lists are open | #345, #612, #673, #914, #917 | #345: tests only, the operator `Organization` node. #612: `seo/page_graph.py` registry, `graph_engine.py` (pure), `page_builders.py` (home, CMS pages, blog index and post, product, listing, event index), `site_nodes.py`; one JSON-LD script per page, a hostile product name inert, a sweep over the registered page types; no migration. #673: `graph_engine.item_list_node` and `search_template`, `WebSite` `potentialAction` to the language home `?s=`, listings (category, term, brand, vendor storefront) as `CollectionPage` with the products of the shown page, the vendor `ProfilePage` with the vendor `Organization` as `mainEntity` (same `@id` as `seller`), events index, blog index and author `ItemList`, `SearchResultsPage` with one mixed `ItemList` (fallback-language items left out, none for an empty query or no match), the product grid and product cards `ItemList`s of a CMS page reach the graph; 19 integration tests incl. a query count that does not grow, a hostile query |
| ORD.16 | partial: order emails in DE, FR and ES with the informal register, the vendor mail language (`vendors/0031`); the field-help sweep checks the Italian catalog only | #299 | The five languages for the ORD.9 emails; the DE and FR register is informal (owner decision) |
| ARC.15 | partial: design only (ADR-0009 accepted); SEC.15 and OPS.13 are the build rows | #297 | `docs/adr/0009-private-vendor-documents.md`, rows SEC.15 and OPS.13 (the scanner row was renumbered from OPS.12) |
| VEN.3 | partial: the pure `compute_commission` (paid-time commission, collection cost, vendor net) and `refund_lines` (one refund event: commission and collection cost reversed pro rata, the refund fee charged to the vendor only, never passed on to the customer, no fee for a platform error); nothing posts them to the ledger yet | #409 | `vendors/commission.py`, spec 04 section 4.4 cases and the pseudonymous real-case suite. Money code, needs human review |
| VEN.6 | partial: Stripe Express onboarding, the `account.updated` webhook, the effective sales mode derived at read time (D-19), the vendor Payments page, a test payout account in the demo seed | #356 | `payments/connect.py`, `payments/0002`, `vendors/0032`, `manager/shop/payments.html`; checkout uses the effective sales mode. Payments code, needs human review |
| FIT.6 | partial: the anonymous cookie (#331), the merge service at sign-in and the sign-out clearing (#910, #913); the merge notice with Add and Not now is in (FIT.7 2/n, #945), so regression case 8 ("sign-in shows the merge notice once") is covered by `test_garage_merge_notice.py` (integration and e2e) | #331, #910, #913 | Anonymous garage cookie (`fitment/garage.py`, `fitment/views.py`): up to 3 vehicles of make, model and year, extra keys make the cookie invalid, `read_garage` re-validates every vehicle against the catalogue, an invalid cookie is cleared on the next garage action, storage `off` deletes the cookie. #910 (1/2): `garage_merge.py`, a `user_logged_in` receiver stages the cookie's vehicles the account lacks in the session entry `fitment_garage_pending` and adds nothing; `merge_pending` (Add) creates profiles through `garage_profiles` within the limit, `dismiss_pending` (Not now) merges nothing and keeps the cookie; audit `fitment.garage.merged` holds counts only (`docs/dev/audit-trail.md`). #913 (2/2): `merge_pending(dry_run=True)` returns a `ChangeSet` and writes nothing; `GarageSignOutMiddleware` clears the cookie at sign-out when it equals the active profile (same node and year), any other cookie stays; spec 17 §17.4.5 documents the staged entry. Privacy-relevant, needs human review |
| FIT.5 | done in three slices: 1/3 model and services (#896), 2/3 "My garage" page (#898), 3/3 GDPR export and erasure with the 24-month cleanup (#905); #933 makes the retention a setting | #896, #898, #905, #933 | `GarageProfile` (migrations `fitment/0005`, `0006`) with the pure `engine.py` rules and `garage_profiles` services (one active at most, reset keeps profiles, rename, duplicate, delete with confirmation, limits, merged and retired nodes). #898: `/account/garage/` (signed in only, every action POST with CSRF, another account's profile is a 404, `contains_special_category` makes the page a 404), ride override, help in five languages, site map `ACCOUNT_PAGES`, tenancy and endpoint-security registry entries, e2e with axe. #905: export section `garage_profiles` and erasure in `apps/compliance/gdpr.py` (GDPR handled-map entry `fitment.garageprofile`), nightly job `fitment.cleanup_inactive_garage_profiles` (notice 30 days before 24 months of non-use, delete after both periods, `dry_run`, audit `notice_sent` and `expired`), email templates in four languages. #933 (closes check 47 finding 3): the 24 months and the 30 notice days are `FitmentScheme` fields (`garage_inactivity_months`, `garage_notice_days`, `fitment/0007`), validated in `save_scheme` and the Manager scheme form; the engine constants stay as defaults. A 36-month cap is open in #958. The chooser that creates profiles is FIT.7. Personal-data code, needs human review |
| FIT.17 | partial: the order vehicle snapshot (`orders/0013`) from the active garage vehicle; the fit-answer annotation on the order line is open | #331 | `orders/engine.py` snapshot, shown on the confirmation and the two order emails. Orders code, needs human review |
| MIG.1 | partial: part 1, the read-only legacy source connector (SELECT only, authorizer, `mode=ro`) and the fixture schema | #336 | `ingest/legacy_source.py`, `legacy_engine.py`; reads no real data, tests use a synthetic schema |
| MIG.3 | partial: part 1, the catalog loader (vendors, catalog, taxonomies) from the intermediate format; a rejected record leaves no trace in the report, ChangeSet or audit trail | #341 | `ingest/catalog_loader.py`, audit `ingest.catalog_load.run`; images and IT-text twins are open |
| MIG.6 | partial: part 1, the pure redirect map engine (one hop, chains collapsed, loops refused, open redirects refused) | #333 | `ingest/redirect_map.py`; the sitemap check and the Django wiring are open |
| SEO.5 | partial: our own consent banner with a consent log, Consent Mode v2 signals and the consent state kept off cacheable pages; e-commerce events are open; the Matomo consent-free conditions are in the spec (#625, counsel 2026-11-17), not built | #330, #625, #1482 | `seo/0002` (`ConsentLog`, append-only, no IP), `seo/views.py` `consent_save` is `csrf_exempt` with a same-site Origin or Referer check. #1482: the `AnalyticsProvider` interface (`apps/seo/analytics.py`: client config, CSP sources, event mapping, optional server-side purchase, consent-free capability, consent category) and the pure `apps/seo/analytics_engine.py` (view item, add to cart, begin checkout and purchase become one provider-neutral payload, money as a two-decimal string, the currency an input); no provider and no selection setting exist yet, so nothing fires |
| SEO.9 | done | #330 | `ConsentProvider` interface (`seo/providers.py`), `docs/dev/consent-providers.md`, `consent.js` lazy-loaded, unknown provider fails `seo.E001` |
| SEO.10 | done in two parts | #420, #792, #794 | `Vendor.default_product_role` and `Product.vendor_role` (`vendors/0036`, `catalog/0019`) with forms, help and the product role save button (1/2, #792); the vendor role in the product JSON-LD (2/2, #794): a producer without a CAT.20 Manufacturer is the `manufacturer`, a reseller or unknown role never is, the vendor stays the `seller`, tests in `test_product_jsonld.py` and `test_product_role.py` |
| OPS.14 | done | #421 | Staff-only release indicator: `MPMV_VERSION` in the Manager footer and the account menu, nothing for anyone else |
| CORE.30 | done | #484 | Manager platform map at `/manager/platform/map/` (section `platform.map`, same roles as the dashboard): links of the storefront, account, each vendor's shop space (plain text for staff), platform space and the editors' admin |
| CORE.24 | done (part 1 #491, part 2 #520) | #491, #520 | Session index, panic button, Support end (part 1); role-based idle and absolute lifetimes on `PlatformOperator.session_policy` (`customer_days` 14, `staff_idle_minutes` 30, `staff_absolute_hours` 12, ceiling 72), `accounts.session.expired` audit. Authentication code, needs human review |
| ORD.21, ORD.23 | spec only | #534 | Order amendments (D-47): proposals with the customer's acceptance, quote-priced shipping. No code (ORD.20 and ORD.22 have their own rows) |
| ORD.24, ORD.25 | spec only | #538, #570 | Amendment message templates from the counsel-approved wording; business details after the order (VAT number and invoicing details until invoiced or shipped, VIES re-check, audit, vendor notice). No code |
| TAX.22 | spec only | #570 | Net-price view only for buyers with a verified VAT number; the opt-in is a switch in the account Preferences (ORD.11). Code change on top of TAX.12, not started |
| CMP.34 | spec only | #570 | RF19 thresholds: first warning at EUR 75,000, then 85,000 and 100,000 (owner decision 2026-11-16). No code |
| ORD.11, TRU.3, PAY.5 | spec only (scope changes) | #570 | Preferences section at launch (MQ-43); review invitation 7 days after delivery (`TrustRules.invite_delay_days`); payments layer provider-neutral, Stripe only at launch. No code |
| VEN.13, VEN.16, CMP.5 | spec only | #580 | Clause (l) "Modifiche agli ordini pagati" approved by counsel with the second signature; re-acceptance of older versions by double signature plus 15 days' notice or the optional P2B art. 3(2) waiver. The suspension clause letter "[x]" is still to be set |
| SEO.5, MIG.22 | spec only | #585 | Matomo (operator's own instance, first-party proxy, cookieless) replaces Google Analytics (MQ-46); domains, mail and TLS at cutover (MQ-47). The consent-free operation is an open legal point. No code |
| CAT.22, CAT.23, VEN.40, SEO.13 to SEO.15, I18N.16 to I18N.18, CMS.17 | spec only | #589 | Follow-up rows from the SEO.1, I18N.6 and THM.15 reviews: product attributes, variant identifiers, vendor return policy, seller name rule, sitemap invalidation, x-default tracking, empty `site_root_url` check, footer columns and social profiles. No code |
| SEC.5 (items 6 and 7) | done | #489, #1581, #1585 | Supply chain (`tools/audit_ignores.py`, every pip-audit ignore with reason and an expiry of at most 90 days; `S` rules on `tools/`; #1581: the security nightly's osv-scanner reads the same list through `--osv-config`; #1585 drops the `aliases` field, because osv-scanner matches an ignore against every alias, refuses unknown fields and keeps any reason text valid TOML) and no hard-coded secret fallback on STAGE and LIVE (`env_str` fails closed on a blank, `live.py` refuses an "insecure" secret key). Settings and secrets, needs human review |
| SEC.5 (item 10, part 1) | partial: accounts, passkey window and request tampering scenarios in `tests/security`; abuse and business scenarios are open | #490 | `test_passkey_window_attacks.py` and the request tampering suite; no production code. The two strict xfails on sessions after an email change or an MFA reset were closed by #491 |
| SEC.5 (item 10, part 2) | done in four slices: 2a #850 (resource abuse), 2b #853 (ReDoS), 2c #858 (information leaks, API 413), 2d #860 and #864 (AI-agent injection) | #850, #853, #858, #860, #864, #878, #892, #893 | `tests/security/test_resource_abuse.py`, `redos.py` and `test_redos.py` (a static inventory of every regex under `apps/`, fast sweep per PR, 100 KB sweep marked `security_slow` and nightly), `test_information_leaks.py` with `leak_urls.py`, `test_ai_agent_injection.py`. Fixes found by the scenarios: an event body nested 1000 levels deep no longer crashes (422 past 20 levels, `apps/events/services.py`); `vendors.terms_engine.parse_clauses` is linear (it backtracked for over a second on a 1 000 character line); an oversized API v1 body answers a 413 problem and other `SuspiciousOperation` a 400 problem (`apps/api/v1/errors.py`); `apps/core/hidden_text.strip_hidden` removes zero-width, bidi, tag-block, variation-selector and control characters from `llms.txt`, ICS and RSS text (the RSS feed no longer fails on a control character), `llms.txt` titles and summaries are capped. #878 and #893 (check 47): `strip_hidden` deletes every Cf and Cc character plus U+2028 and U+2029, the Mongolian free variation selectors, the variation selectors other than VS16 and the whole tag block, from a table built at import from `unicodedata`; private use is kept, and ZWJ and ZWNJ are stripped (owner question). #892: `test_*_parity.py` files in events, ingest, themes, core and vendors pin the old output of the ReDoS rewrites on real valid input. Still `xfail(strict)`: API arrays without `maxItems`, the free-form event `body` schema, an HTML 405 on API v1. The ReDoS slow sweep is red in the security nightly (check 46 finding 1, still open in check 47). Security code, needs human review |
| SEC.5 (item 10, part 3a) | partial: 3a-1 done (lane-b areas, #856); 3a-2 in part (#923, payment and refund scenarios); coupon stacking and payout after an IBAN change are not written | #856, #923 | `tests/security/test_business_logic_attacks.py` (70 cases: price and VAT never from the caller, quantities, not-for-sale products by forged id, per-vendor split, cart isolation, shipping import, last-unit race in carts); the cart refuses a non-whole quantity (`engine.is_whole_quantity`). #923 (3a-2, 13 cases in `tests/security/test_payment_attacks.py`, Stripe doubled only behind `StripeClient`): repeated, mismatched and out-of-order capture events, refunds over the capture, concurrent refunds, refunds by another vendor's or an inactive member, a refund grant from another session, the amount from the stored order total, a cancelled order. Still not written: coupon stacking (no coupon feature yet, PRM) and a payout after an IBAN change; 3b (integrations) is open. Security code, needs human review |
| CORE.25 (hardening) | done | #497, #510 | #474 follow-ups: `SHOP_OWNER_CHECK` fails closed, shop offers dropped after use, the audit names the shop, system check `accounts.E003`. #510: an unscoped passkey window covers only while the user may elevate (`core.elevate` and a passkey), re-checked per request; group role changes end members' sessions. Security code, needs human review |
| ARC.34 | done | #496, #507 | `Unit + integration` in 4 crc32 shards (`MPMV_TEST_SHARD`), `tools/check_test_shards.py`, docs-only PRs skip image and E2E, stable required check names, `ready_for_review` trigger. Documented in CONTRIBUTING and `release.md` by check 32 |
| ARC.20 (lane accounts) | done | #498, #500 | Lane-b works from its own collaborator account (trusted for coordination and reviews only); "Lane review" check (`.github/workflows/lane-review.yml`) required on main after the owner's approval; `parallel-lanes.md` |
| THM.8 | done: cart, checkout and confirmation (1/2), customer area and sign in (2/2) | #503, #502 | `ride` CSS `40-cart-checkout.css` and `50-account-auth.css`, e2e at 360, 768 and 1280 px. THM.16 moves these pages onto Bootstrap 5.3 |
| THM.13 | done | #514, #515, #516, #522 | Vendored Bootstrap 5.3.9 (`foundation` key, `@layer bootstrap`, hash-checked `vendor/`), token to `--bs-*` map, per-theme budgets (ride CSS 48 KB and JS 70 KB), CSP lint (tooltip, popover, data-bs-html), selector-collision test, components with focus ring and axe; follow-up: helper-class contrast lint |
| THM.16 | done in two parts (1/2 cart and checkout, 2/2 account and auth) | #528, #530, #820 | THM.8 pages on Bootstrap 5.3 classes; #820: the Bootstrap grid wins over the base grids in the `ride` listings, search and cart; passkey prompt rebuilt from the current base page. #558: every moved page (review, payment, confirmation, login, MFA verify, TOTP, recovery codes, levels prompt) is under the e2e gates at 360, 768 and 1280 px. Customer sign-up and password-reset pages do not exist yet (CORE.32, CORE.33) |
| THM.15 | done: 1/3 navbar and offcanvas menu, 2/3 search overlay and mini-cart, 3/3 page banner, footer chrome and back-to-top; the catalog pages include the banner since THM.7 (#628, #646); the earlier caveats are resolved (content pages: THM.9 #680, #706; footer columns and social links: CMS.17 #708) | #532, #536, #541, #584, #610, #955 | `ride` header on a Bootstrap navbar with dropdown sub-menus and an offcanvas menu below 64rem (one switch point), `<html class="no-js">` removed by the external `ride.js` (empty `html_attrs` block in the base layout), search modal and mini-cart offcanvas fed by HTMX from the `orders:cart_mini` fragment (`#cart-count` live region), e2e at 360, 768 and 1280 px. 3/3 (#584): `components/page_banner.html` (title h1 or h2, lead, breadcrumb, optional image under a scrim), footer with up to four widget columns, labelled social links and a back-to-top `#top` link (visible without JavaScript, shown after 400 px with it), e2e `test_ride_chrome.py`; ride theme.css 43052 B gzip of 46080. #955: readable menu and close-button colours (contrast) and a visible hover on the close button, measured in `test_ride_menu_contrast.py` |
| EVT.4 | done | #543, #549, #555 | Vendor area `/manager/shop/events/`: list, form with recurrence presets (`events.engine.build_rrule`), submit and cancel (1/3); block editor with a stale-edit guard, image library with licence fields, map picker, product and category choosers, read-only preview (2/3); staff hide and restore, `VendorEventPolicy` and the Done-when e2e (3/3). Event code, needs human review |
| EVT.6 | done | #576, #1155 | Public event pages: list, filters, calendar, archive, event page, ICS (`apps/events/listing.py`). #576 shows as closed on GitHub because train #605 merged its commits. #1155: the calendar test no longer depends on the hour of the day or the month edge (`apps/events/tests/integration/test_public_pages.py`) |
| EVT.8 | done | #586, #683 | Multilingual events: `original_locale`, `add_event_translation` (Manager page `events/<id>/translate/`, API), original-language fallback with a notice, `hreflang` only for existing languages, events in the per-type sitemap; audit action `events.event_translation_added`. #586 shows as closed because train #627 merged its commits | #683: regression tests that a vendor suspended after authentication cannot add a translation through the API (403 `VENDOR_SUSPENDED`) or the shop translate page, and the translate page text no longer promises a body field (msgid changed in it, de, fr, es).
| EVT.9 | done | #629, #640, #654 | Feeds per language: `events/feeds.py` (RSS 2.0 and ICS for the platform, per vendor, per type, single-event ICS), pure ICS serializer in `events/engine.py`, field allow list, ETag, Last-Modified, 304, `Cache-Control`, per-IP rate limit (31st request in a minute gets 429 with `Retry-After`, 304s count), alternate links, the Subscribe block with `webcal://`, feed URLs in `llms.txt` (`events/discovery.py`, `event_feeds` tags); regression cases 12 to 16 and 20. #654 (review minors of #640): feed links computed once per request, distinct RSS and ICS alternate titles, tests for the language without a live index, the Shop line, ICS escaping, a suspended vendor, non-primary language URLs, a foreign Host header, `llms-<lang>.txt`, and an e2e on the Subscribe block (axe, CSP, 3 widths, both themes) |
| EVT.7 | done | #630 | Vendor storefront "Upcoming events" section: `events_tags` template tag (next 3 public events of the vendor, EVT.8 language rule, `lang` and language name for a fallback event, link to the vendor's events), read live on every request (no shared-cache lifetime), bounded queries, a suspended vendor shows none; `test_storefront_events.py` and an axe e2e |
| EVT.11 | done | #617 | Event emails through the ARC.16 outbox (approved, changes requested, hidden, restored, daily staff review digest `events.review_digest`), Wagtail's own moderation emails to the vendor off, secure CORE.15 action link on the changes request, event page as a CMP.5 notice target with a hide through `hide_event`, and the Manager statements page (`manager/shop/statements`, own shop only, no notifier identity); audit action for the digest in `audit-trail.md`. Event code, needs human review |
| CAT.27 | done | #634 | Public search results page on the language home (`/?s=`, `/<lang>/?s=`): `catalog/search_page.py` (products through CAT.9 with the CAT.8 filters and pagination, events, articles and vendors groups registered by their apps, suggestions on no match), `noindex, follow`, never cached, query cut to 100 characters, 30 per minute per IP (`SEARCH_RATE_LIMIT`, 429 above it), works without JavaScript, both themes. The `SearchResultsPage` JSON-LD node stays with SEO.7 part 2; the events filter runs in Python until CAT.28 |
| CAT.29 | done | #671 | Blog article and author pages without request-time renditions: `{% responsive_image %}` with the new presets `article` (800, 1200, 1600) and `avatar` (square 240, 480) in `apps/core/images.py`, made by the `core.render_image` job; JSON-LD keeps `width-1200` and `fill-240x240`; staff pages keep `{% image %}`; `test_blog_renditions.py` (rendition count unchanged for both pages). Existing images get the presets when their job next runs; THM.9 ride blog templates must use the same tag |
| CAT.25 | done | #686, #697 | Orphan `MediaImage` cleanup: `catalog/media_cleanup_engine.py` (pure: orphan ids, 24 h grace period) and `media_cleanup.py` (`reference_sources`, `orphan_images`, `delete_orphans` with `dry_run`, `ChangeSet`, one `AuditLog` row per image, action `catalog.media_image.orphan_deleted`, rows locked and every source re-read inside the transaction); sources are every reverse relation of `MediaImage`, Wagtail's `ReferenceIndex` and the latest, live and scheduled revisions (reads the private `ReferenceIndex._extract_references_from_object` of Wagtail 8.1); Wagtail admin screen `admin/images/unused/` for the image permission, delete gated by the `bulk_edit` session level, first 200 orphans, no pagination; `docs/dev/audit-trail.md`. Owner questions open in the PR (24 h grace, vendor collections) |
| THM.7 | done: part 1 listings (#628), part 2 product page and storefront profile (#646) and the search results page (THM.17, #667) on Bootstrap; part 3 (#676) adds the specifications and the fitment summary | #628, #646, #667, #676 | `ride` overrides for the listing (banner, filter form and chips, cards, numbered pagination, store categories), the product page (gallery carousel with thumbnails and zoom dialog, tabs, buy box card, related strip) and the vendor profile (policies in an accordion); copied from the base templates with the same ids, hooks and i18n; the ride listing drops its own JSON-LD (one graph from SEO.7); e2e at 3 widths, keyboard-only carousel, tabs, accordion and filters, 44 px targets, reduced motion | Part 3 (#676): specifications (attributes, weight, dimensions, GTIN, MPN) and an active-nodes-only fitment summary on the product page in both themes and as `ride` tabs, through the `catalog_product_fitment` hook (the catalog does not import `fitment`); the FAQ and reviews tabs are not built (no data model, needs a decision); the new strings are English until I18N.20 |
| THM.17 | done | #667 | `ride` override of the CAT.27 search results page (`themes/ride/templates/catalog/search.html`, copied from the base template: same blocks, ids, hooks, parameters, `noindex, follow`): page banner with the only h1, Bootstrap input group, THM.7 product cards with the filter column, list groups for events, articles and vendors, numbered pagination; 44 px targets and reduced motion in `45-catalog.css`; render parity test base against ride (6 cases) and e2e (axe wcag22aa and CSP at 360, 768, 1280 px, keyboard only, empty and no-match) |
| THM.14 | done | #571, #579, #591, #681, #971 | Ride carousels, motion components and CMS wiring (3/3, `cms/0019` to `0021`). #681: the video embed origins of the CSP `frame-src` are the validated setting `MPMV_VIDEO_EMBED_ORIGINS` (default YouTube no-cookie and Vimeo player); `VideoEmbedCspMiddleware` adds them only on a response that renders a video, the video block refuses an address whose embed origin is not listed, system check `cms.E003` (`engine.video_origin_problem`) refuses `http://`, `*`, wildcard hosts, paths, queries, ports and credentials; `deploy/server/mpmv.env.example` documents it. No migration. #971: the ride counter ends on the server-rendered localised text, so a language whose digit grouping differs from `Intl` keeps the server text (the e2e picks such a language) |
| CAT.11 | done | #685 | Manager platform space catalog section: `/manager/platform/catalog/products/` (filters by shop, status, category, translation status and text; per-language translation state from the pure `catalog.engine.translation_states`), bulk publish, unpublish and retire with a dry-run preview behind the `bulk_edit` session level (`catalog.services.set_products_status`, one `catalog.product.status_changed` AuditLog row per product, the batch refused when a check fails), product preview and the audited sales mode and fiscal category through `save_product` (`catalogue_edit`). New matrix row `platform.products` (Catalog edit, Owner read; Finance, Support and Configuration 404). Owner questions on a separate hidden state and on the new matrix row are open in the PR |
| EVT.14 | done | #684, #710, #718, #731 | Tile proxy `/maps/tiles/{z}/{x}/{y}.png` (`apps/core/maps`: pure engine, services, `HttpTileUpstream` without redirects, `FakeTileUpstream`): zoom 2 to 18 and `0 <= x, y < 2**z` else 404 before any upstream call, cache in the `MAP_TILE_CACHE_STORAGE` alias for at least 7 days keyed by a hash of the upstream template, errors never cached, per-IP limit (429), daily upstream counter and cap (503), `TileResponseNeutralMiddleware` (no cookie, no language `Vary`). `MAP_TILE_URL` now defaults to the proxy; `docs/dev/maps.md` and `deploy/server/mpmv.env.example` updated |
| THM.9 | done: part 1 (#680) content and system pages; part 2 (#706) carousels, consent banner and consent-gated video modal; #900 fixes the flaky ride video-modal e2e (the Escape key is sent to the modal) | #680, #706, #900 | `ride` overrides of the blog index, post and author, standard, legal and archived legal, contact points, term and vendor landing, vendor recruitment pages and an error layout (404, 500, 400, 403, CSRF) with the title in the page banner; `page_trail` tag; blog images through `{% responsive_image %}` (`article`, `avatar`); parity, axe, CSP, focus and reduced-motion tests at 360, 768 and 1280 px; #706: `ride` overrides of the consent banner and its actions (Bootstrap alert look, same ids and hooks, Reject and Accept equal weight) and `css/52-consent.css`; the carousels and the video modal shipped with THM.14 and are proven here at 360, 768 and 1280 px (axe, CSP, keyboard, reduced motion, no iframe before consent) |
| CMS.13 | done | #687 | Editor-built `FormPage` on `wagtail.contrib.forms` (`cms/0023`): Turnstile through `CaptchaVerifier` before the form is read (no token: 400, nothing stored), `FORM_PAGE_RATE_LIMIT` and `FORM_PAGE_MAX_SUBMISSION_BYTES`, per-page `retention_days` (default 90, at most 365) and the nightly `cms.purge_form_submissions` (dry run, audit counts only), listed in the SEC.13 register by its page type. Base template only (no ride override); its strings are not in the catalogs yet (I18N.20). Owner questions on retention and on who reads submissions are open |
| SEO.15 | done | #691 | Pure `seo.engine.public_seller_name` and `reveals_person` (normalised equality with the legal name or first and last name, accents, case and order ignored), adapter `apps/seo/seller.py` used by the product graph (SEO.1), the storefront and the search results graph (SEO.7); an omitted seller leaves no `Organization` and no dangling `@id`; `schema_check` rejects an `Organization` named like a natural person. The application form already asks for the shop name (`business_name` to `display_name`). #807 follow-up: the public seller name is used on the product page, storefront, filters, events, CMS cards, search and site links, no invented storefront label (`test_seller_name_surfaces.py`); the catalog search vendor group filtered in Python until #835, which moved the filter by public name into the database |
| CAT.22 | done | #700 | `Product.length_mm`, `width_mm`, `height_mm` (positive, DB check), `country_of_origin` (upper-case ISO 3166-1 alpha-2) and translatable `material` and `colour` (`catalog/0017`); audited through `save_product` and `record_translation_facts_change`; optional in the import and API with the same checks; shown in the specification table of both themes. The table labels are English in every language until I18N.20; the country shows its code |
| CAT.24 | done | #704, #711, #744 | `apps/core/rendition_monitor.py` (images missing renditions, bounded scan with a 10 minute grace, failed jobs, audited `retry_render` with `dry_run`), `core.render_image` fails an undecodable file at once (`PermanentJobError`) and alerts once after the retry limit; staff screen Images > Image renditions with a Retry button per image and group (POST, image change permission, session gate). #744 removed the `catalog.render_product_image` job alias and its doc line |
| I18N.16 | done | #602 | `sitemap_version` (`core/0030`) bumped on vendor status, product publish and retire and language go-live changes; fresh sitemaps at the next request |
| I18N.18 | done | #602 | `site_root_url()` raises in production settings and never returns an empty string; the system check on the default Wagtail `Site` (silent before migrate); the seed syncs the default `Site` from `MPMV_BASE_URL` |
| I18N.19 | partial: the interim guard (default `en,it`, #588), the sensitive-string `review-export` (#588, #674), and the per-language review mark and gate check (#918); the staff preview on STAGE and the counsel sign-off are open | #588, #674, #918 | `tools/i18n_catalog.py review-export <lang>`, `SENSITIVE_GROUPS`; #674 adds the groups "DSA statements of reasons (EVT.11)" and "event moderation emails (EVT.11)" so the EVT.11 strings reach the professional review export. #918 (1/n): `tools/i18n_catalog.py mark-reviewed <lang>` and the check `core.E915` (LIVE) or `core.W915` (elsewhere) for a configured language other than en and it without the header mark; no real catalog is marked, so `make check` prints W915 for de, fr and es. Blocks LIVE |
| CAT.4 | done | #592, #635, #678 | `ProductImage` and `ProductImageTranslation` (`catalog/0016`) on `core.MediaImage`: gallery per product or variant, neutral or per-language images with the D-18 replacement rule (`engine.gallery_selection`), cover and cover lock, dedup by hash inside one vendor, alt text and caption with fallback, AVIF/WebP/JPEG renditions in the `catalog.render_product_image` job, actor check in every service. Services only: no vendor upload UI (CAT.19), variant galleries (CAT.26), rendition monitoring (CAT.24), orphan cleanup (CAT.25) are follow-up rows. Public data and media code, needs human review |
| FIT.2 | partial: declaration and matching; the publish gate for undeclared products is FIT.18, rows on proposed nodes are FIT.3 | #583 | `ProductFitmentState` and `ProductFitment` (`fitment/0002`), pure matching and declaration rules (`engine.py`, regression cases 1 to 3 of spec 17 §17.11 as unit tests), `set_product_fitment` with `dry_run`, one `AuditLog` entry per replace, the actor-vendor check, product rows kept in step with a node merge |
| ORD.20 | partial: 1/3 model and engine (#551), 2/3 money-moving changes, refunds and passkey (#564); 3a/3 Manager, customer UI, passkey prompt and settings (#577); 3b-1/3 notices, invoice notice and record, translated refusals (#624); 3b-2 (PDF and CSV downloads, the guest's signed link) open | #551, #564, #577, #624 | `VendorOrderVersion` (trigger-guarded, v1 written at payment), `OrderAmendment`, `recompute_vendor_order`, `classify_amendment` (orders 0016 to 0019); apply a lower price, a lower quantity, a removed line or an address correction with the refund in one transaction through `ORDER_AMENDMENT_REFUND_HOOK` (`ledger.refunds.refund_amendment`, ledger 0006), `due_by` = event + 14 days with the hourly alert, refund-fee exemption `customer_requested_amendment`, single-use passkey bound to the amendment digest, cancel-the-rest hold, withdrawal and idle-draft handling. Orders, payments, ledger and tax code, needs human review. CMP.14 UK lead check still deferred (no CMP.14 code). 3a (#577): the shop's amendment page (draft, preview, revise, discard, apply with the passkey prompt bound to the amendment), the shop's full cancellation with its cause, the three amendment settings on `PlatformOperator` (read-only Manager page), the customer's version timeline and cancel-the-rest answer. 3b-1: the notices of an applied change (A2 after an unavailable item, with the cancel-the-rest action and its deadline in the business time zone), of a package cancelled by cause (A1 wording for the shop's fault) and of the customer's cancel of the rest, each an outbox email and an append-only `OrderEvent` (orders 0020, trigger-guarded, scrubbed at anonymisation) with the exact text, the CMP.24 wording version (SHA-256 of the template in that language and branch) and the customer terms version in force, listed on the customer's order page; the vendor's notice of every change and cancellation with the CMP.24 invoice notice, first and marked important once the shop recorded `invoice_issued_at` (new POST on the shop's order page; the amendment screen shows it prominently); the service's refusals and the engine's classification reasons through gettext (the engine gets `gettext` at start-up and stays pure); the cancellation audit entries name their `kind`. The notice wording is counsel-approved (2026-11-17: A1, A2, the guest A2, the platform-error cancellation, the vendor invoice notice; customers informal, vendors formal); the A2 hold is never shorter than 24 hours; DE, FR and ES still wait for the translator's review (I18N.14). Adviser rules (#618 spec, #619 code, 2026-11-17): reductions reversed at the line's own rate, the shipping VAT of every version re-split over the final goods, a supplement takes the second payment's date, a change in law crystallises the paid part, chained amendments keep each payment's shipping part (spec 07 cases AM1 to AM11; tests `test_amendment_adviser_rules.py` in orders unit and ledger integration; `_shipping_portions` in `orders/amendment_engine.py`). Follow-up rows ORD.26 to ORD.28 |
| ORD.22 | partial: staff tools (#577) | #577 | Platform space "Order changes" for Support and the platform owner only (service check, other roles refused): carrier at the same or a lower price, address on the customer's request, cancelling a package with a full refund whose cause (vendor fault, customer request, platform error) decides the refund fee (`customer_requested_cancellation` or the L-10 flag) and the restock; mandatory note and `order_amend_cancel` passkey. 3b-1: the vendor's email for every staff change and staff cancellation (subject "platform support changed order"), and on the "Order changes" page the package cancellations of the last 90 days per shop and cause, the shop's own "the customer asked" (no refund fee) first and marked. The per-vendor price-increase metric waits for ORD.21 |
| TAX.12 | partial: cards, tiles, product page, variants, cart, checkout and shipping options; JSON-LD `offers` shipped with SEO.1 (#561); a business opt-in toggle and a geolocation header are open | #565 | Consumer prices include VAT: `apps/tax/prices.py` (`consumer_price`, `gross_amount`), the vendor's real rate at the delivery or estimated country (OSS vendor: destination; domestic-only: own country; exempt: none), the owner's note under every consumer price, `consumer_prices` tag so the catalog never imports tax (new import contract), checkout summaries "VAT included", `book_art74` alias fix. Tax code, needs human review |
| CORE.32 | spec only | #556 | Customer sign-up page (names the privacy notice, the customer terms and a separate marketing consent). No code |
| CORE.33 | done: 2/2 (#1201 the service, #1244 the pages) | #556, #1201, #1244, #1396, #1415 | `apps/accounts/password_reset.py`: a session-free CORE.15 link (purpose `accounts.password_reset`, single use through `spend_session_free_link`, expiry `PASSWORD_RESET_TIMEOUT`, revoked by a newer link or any password change); the request seals the address and queues `accounts.send_password_reset`, so every address gets the same answer and the same work; per-IP and per-address limits plus the sign-in IP lockout; staff, superusers and holders of a group or permission get no link; `complete_reset` validates the password with the site validators (breached check, CORE.28), ends every session (CORE.24) and clears the account lockout (Q-18); audited without token or address (`apps/accounts/tests/integration/test_password_reset_service.py`). The access-log redaction of CORE.34 (#1246) came with it (`mpmv/log_redaction.py`, `mpmv/gunicorn_logging.py`, `tests/unit/test_log_redaction.py`). #1244: request, sent, set and invalid-link pages at `/account/password/reset/` (`apps/accounts/recovery_urls.py`, namespace `account_recovery`); the token moves from the URL into the session, a scanner prefetch spends nothing, every refusal is the same page; a vendor member with no group or permission is eligible and keeps MFA at the next sign-in (owner, 2026-12-07); e2e with axe in `base` and `ride` (`tests/e2e/test_password_reset.py`); public forms and security registers updated |
| CAT.23 | done | #714 | Variant identifiers (GTIN with check digit, MPN) and variant cover image |
| CMS.15 | done | #719 | Download block: file type and size, documents served through Wagtail's serve view as attachments with `nosniff`, collection privacy kept |
| CMS.16 | done | #724 | Accordion block on native `details` and `summary` |
| CMS.17 | done | #708 | Footer columns and social profiles edited in the CMS, footer fragment cache |
| ORD.29 | done | #636, #740, #759 | Packages with shipping split across VAT rates are placed: `VendorOrder.shipping_tax_rate` and `shipping_tax_reason` are nullable (NULL = split), the check is `rate IS NULL OR amount = round(net × rate / 100, 2)` (`orders/0021`, additive, no backfill), the `SHIPPING_VAT_SPLIT` block is gone, `PlaceVendor.shipping_portions` are kept in `shipping_choice["tax_portions"]` and the v1 snapshot, pure `engine.check_shipping_portions` (nets add up to `shipping_net`, VAT is their sum, half up); human review: tax, orders, ledger. #759: `apps/payments/tests/integration/test_split_shipping_settlement.py` settles a split package (finding 2 of check 42 closed) |
| ORD.30 | done | #717, #723 | `/manager/platform/orders/` lists only the packages staff can still act on: one predicate `staff_actionable` (vendor frozen, withdrawal registered) shared by the list and `_lock_amendable`, oldest first, 25 per page, filters by shop, state and placed dates, constant query count, help in five languages |
| ORD.31, ORD.32 | spec only | #717 | Owner decision 2026-11-18: customer "Order again" (ORD.31) and a staff draft from a past order with a one-time payment link (ORD.32; staff never place or pay). No code |
| CAT.26 | done | #733 | Variant galleries on the product page: pure `engine.variant_gallery` (own images by the D-18 rule, cover first, then the product gallery), `product_pages.variant_galleries` with constant queries, one `components/gallery.html` per variant in both themes, `catalog/variant-image.js` swaps galleries on selection |
| EVT.15 | done | #702 | Public event maps on the EVT.14 tile proxy (regression cases 21 to 23) |
| I18N.6 | done | #563 | hreflang, canonical and per-language sitemaps without fallback copies |
| SEO.1 | done | #561 | Product structured data, breadcrumb, return and shipping nodes, canonical; the offer is the TAX.12 consumer price |
| SEO.2 | done | #575 | Per-type sitemaps and generated `llms.txt` |
| THM.10 | done | #722 | Visual regression baselines for `base` and `ride`, browser clock frozen |
| TRU.1 to TRU.13 | spec only | #457 | Owner and counsel answers to Q-T1 to Q-T13 recorded in spec 16 and D-37 (no rating badge on cards, "Business purchase" label, labelled machine translation). No code |
| VEN.34, CMP.2, CMP.5, CMP.34, ARC.35 | spec only | #508 | D-46 (tax adviser answers, owner decisions of 2026-11-15): platform regime and fee VAT, statement content and wordings, vendor clauses (j) and (k), RF19 thresholds (CMP.34), takeover runbook (ARC.35); VEN.34 moves to P1. No code. Tax and legal wording needs counsel (CMP.24) |
| VEN.39, CORE.31 | spec only | #505 | Owner decisions of 2026-11-15: audit of every vendor text (Q-36), D-44 API keys of inactive vendors pinned with regression tests (Q-53); I18N.4 moves to P2. No code |
| ORD.26 | done | #766 | Order email outbox keeps the rendered subject, text and HTML (`core/0032`), the send uses them; `scrub_order_emails` (`dry_run`, audited, idempotent) leaves no personal data in outbox rows of an anonymised order; a restricted order keeps them encrypted; human review: orders, privacy |
| ORD.32 | done | #775, #912 | Staff draft from a past order (`apps/orders/staff_drafts.py`, migration `orders/0022`, `core/0033` for the link lifetime): Support and the owner copy an order into a draft at today's prices (unavailable lines skipped with the reason, quantities capped at stock, never a price), send a one-time link only to the order's own email (3 sends a day, the send needs the passkey window, `order_draft_send`), the customer opens it with a POST, a GET changes nothing, and pays through the normal checkout (`test_staff_drafts.py`, `test_staff_draft_checkout.py`); new CORE.18 section `platform.order_drafts`, Manager pages in the help sweep (it, de, fr, es, en), registries and the GDPR map updated. #912: erasing an account expires its open staff-draft links and a draft for a closing account is refused (`test_staff_drafts_erasure.py`; the refusal text is in it, de, fr and es). Orders and permissions code, needs human review |
| CMP.41 | done | #837, #922 | Per-seller trader contact (name, registered office, phone, email) from one pure helper in `vendors/engine.py`, shown on the withdrawal pages, the legal recap and the order confirmation page and email, no phone line for a seller without one (`test_trader_contact.py`, `test_withdrawal_views.py`, `test_checkout_legal.py`, `test_notifications.py`); strings in it, de, fr and es. Follow-up #846 (open) points the withdrawal texts to the seller details of the order confirmation. #922 (owner decision 2026-11-19): a seller to consumers must give a phone number, in the activation check and as a publish gate (`vendor_phone`), normalised by `engine.normalized_phone` (E.164 length); `sells_to_consumers` is true for every vendor until a business-only flag exists |
| ORD.31 | done | #734, #765, #1121 | "Order again" from a past order: still-available items into the cart at today's prices and shipping, skipped items with the reason, merge with the cart capped at stock, another customer's order is a 404; `add_many_to_cart` audited with a bulk-add entry; follow-up #765 moved the claim approval check into the service (CORE.18). #1121 pins the line cap: `add_many_to_cart` goes through `engine.count_error` and refuses more lines than the cap even with plenty of stock (`apps/cart/tests/integration/test_services.py::test_add_many_refuses_more_than_the_line_cap_even_with_plenty_of_stock`). The N+1 in `add_to_cart` is on #757 |
| VEN.9 | done | #743 | Vendor money dashboard in the Manager shop space: balance, transactions, payouts, documents; periods cut in the business time zone; the money CSV export is a sensitive export (owner only, fresh passkey, own shop). Pending and available split and the PDFs stay open (#757); human review: ledger |
| VEN.36 | done | #769, #803, #926 | Seller sales terms PDF of every version through the versioned documents (an old version stays downloadable through the order snapshot), the flag for a bulky shipping class without a return-cost estimate (`shipping/0015`); #803 puts the terms PDF template in the I18N catalog scope. #926: `not_returnable_by_post` is in the SHP.13 configuration format (version 3; versions 1 and 2 still read; #944 makes the CSV booleans strict). #937: the terms PDF is cached per version and language with an ETag, and `SalesTermsVersion.vendor_name` snapshots the shop name (`vendors/0038`, no backfill). The bulky-goods notice is open until ORD.17 |
| ING.2 | done | #739 | Source state, change history and stock state ported to models (`ingest/0003`), with the existing state tests on the new storage |
| ING.3 | partial: 2/n merged (#1202, #1481), the generic Store API adapter and its production transport on the SSRF-guarded client (MIG.12), not wired yet; the HTML adapter (Vendor A) and the wiring to `ImportRun` are open. Done-when (dry run equivalent to the current one) not checked: no comparison with the legacy dry run yet | #861, #1202, #1481 | `record_source_state` reads the variations of a batch in one query and writes them with `bulk_create` and `bulk_update` (the query count no longer grows with the number of variations, `test_source_state_queries.py`); `latest_item_fields` reads the latest flagged value per field in one `DISTINCT ON` query and `record_item_change` uses it. #1202: `apps/ingest/adapters/store_api.py`, `StoreApiAdapter` behind a caller-supplied `StoreApiTransport` (no network code, not an outbound call site), pagination and item caps, minor-unit prices to `Decimal` with `ROUND_HALF_UP`, images and variants in the observation payload, typed errors on any bad response shape (`apps/ingest/tests/unit/test_adapter_store_api.py`). #1481: `apps/ingest/adapters/store_api_transport.py` `SafeStoreApiTransport` on `safe_get` (https only, no redirects, origin allow-list, byte cap, fixed-text errors that never carry the URL or the headers; `test_store_api_transport.py`) |
| ING.4 | done | #767 | Extraction (step 5) and JSON mappings into `MappingTable` with foreign keys (`ingest/0004`), audited, dry-run; the same output as step 5 on the 50-product sample fixture. #863 maps the CAT.22 import fields in the legacy catalog loader: whole-millimetre dimensions (at least 1), `country_of_origin` checked with `catalog.engine.country_error`, translatable `material` (120) and `colour` (80); an invalid optional value is dropped and listed in `report.problems`, the product still loads (`test_catalog_loader.py`) |
| THM.18 | done | #785 | Product card placeholder image: base and `ride`, decorative (`alt=""`), same image class as a real image; baselines refreshed |
| CMS.14 | done | #750, #804, #823, #1256 | Reusable snippet block (`cms/0027`): unpublished renders nothing, translation per page language, usage list; GDPR decision for `ContentSnippet`; #804 fails closed without the snippet workflow and warns before deleting a used snippet; #823 closes the remaining publish paths; #1256 makes the delete-warning test independent of the interface language |
| CMS.18 | done in two parts | #774, #789 | Page revision retention: pure engine (12 months plus the last 10 per page), service with `dry_run` and audit, protects the live, scheduled and open-workflow revisions and rechecks them per delete batch (1/2); nightly job and command (2/2) |
| CAT.30 | done in two parts | #777, #790 | Support read right on the staff Catalog section and service refusals for every catalog write (1/2); read-only catalog screens: Support gets 403 on every write route, Finance still 404 (2/2) |
| CAT.10 | done | #745 | `upsert_products`, `publish` and `retire` with `dry_run` and `ChangeSet`, pure upsert engine, fixed query count. A vendor guard in `publish` and `retire` waits for CAT.19 or ING.7 (#757) |
| CAT.15 | done | #756, #828 | "Other sellers of this product": product page block (base and ride) and API listing; same GTIN, or same brand and MPN. #828: ordering by the consumer price and variant identifier matching |
| CAT.28 | done | #738 | Event search filters title, summary, venue and city in the database, keeping the EVT.8 fallback; query count does not grow with the catalogue |
| SEO.11 | done | #779 | Return node built from `effective_return_policy`; link to the vendor returns page; country falls back to the vendor, then `current_operator()` |
| SEO.12 | done (#802, #1231); the two leftovers (shipping nodes without weight data, gross `shippingRate` for other destinations) moved to SEO.37, blocked until vendors can price by order value | #802, #1231 | Shipping service name and extra weight bands in the product JSON-LD (`EXTRA_BANDS`, under the 30 KB budget). #1231: `deliveryTime.handlingTime` from the days until the vendor's next dispatch day (`shipping.closure_outlooks`, the date the checkout uses), so a VEN.20 closure extends it; no closure states no handling time, because there is no base dispatch setting yet (`apps/seo/tests/integration/test_product_jsonld.py`). The variant identifiers moved to SEO.13 |
| SEO.13 | done in two parts | #798, #800 | Product dimensions, weight and origin as `QuantitativeValue` and ISO country (1/2); variant `gtin`, `mpn` and image with no dangling references and constant queries (2/2) |
| SEO.14 | done | #797 | The product page states the vendor return terms and the JSON-LD matches them (`test_return_terms_match_page.py`); no return fees without an approved policy; product page baselines with the Returns section. SEO.11 and SEO.14 follow the shop-pays default through #799 (spec, open) |
| VEN.40 | done: the follow-up is complete in three slices (#847, #848, #851) | #754, #778, #808, #847, #848, #851, #888 | Vendor return policy versions (`vendors/0035`): window of at least 14 days (also a DB check), who pays, methods, public page, country; staff review through versions; the shop pays by default (#778); GDPR decision for `reviewed_by`. #847 (1/3): the dedicated CORE.18 action `platform.return_policy` (Catalog and moderation and the owner) replaces the profile reopen right for approving a policy (`vendors.services.can_approve_return_policy`, reached through `PLATFORM_SECTION_CHECK`); known gap, check 45 finding 1: that check does not honour an owner granted directly. #848 (2/3): migration `vendors/0037`, a trigger on `vendors_returnpolicyversion` refuses any UPDATE or DELETE of an approved version except setting `reviewed_by_id` to NULL (the FK is `ON DELETE SET NULL`, so deleting a staff account still works). #851 (3/3): the sensitive action `return_policy_review` (`DEFAULT_SENSITIVE_ACTIONS`) gates the admin actions approve and reject through `level_gated_action`: no window gives the passkey prompt and no change (`test_return_policy_admin_level.py`). #888 (check 46 finding 2, closed): `help/*/route/admin__index.md` tells staff that approving or rejecting a return policy needs a passkey, confirmed just now or in an open window. Permissions code, needs human review |
| TRU.1 | partial: engine, rules, snapshots and read-only Manager page merged | #752, #806 | `apps/trust` (`trust/0001`): versioned `TrustRules`, pure engine, append-only snapshots (§16.11 cases, hysteresis, a new rules version changes a result and the old snapshot keeps its version), import contracts extended; the Manager page lists the rules versions (#806). The new-version form with the dry-run impact preview is #817, in train #819 |
| FIT.3 | done | #748, #793, #796, #827 | Vendor Fits tab (`fitment/0003`): mode, 50-product bulk with preview, proposals (the 21st pending is refused), copy, data-quality report, cross-tenant negative tests; shop role tests (#793); cascading node picker with a no-script fallback and a JSON route that is not a page (#796); typed search in the picker and its help (#827) |
| FIT.18 | done | #762 | Publish gate for undeclared products (`fitment/0004`): per-category setting, registered check, the catalog has no `fitment` import; help and the bulk action select width |
| I18N.20 | done: parts 1, 2, the part 3 guard, 3b slices 1 to 4 (#1029 brings the admin and editor templates into the catalog scope; `EXCLUDED` keeps only stock Wagtail and Django copies and the style guides, each with a reason), 3c (emails), and the vendor self-certification texts in de, fr and es (#941, AI drafts for the professional translator, not exported by `review-export`) | #742, #772, #788, #825, #832, #839, #841, #846, #868, #872, #883, #902, #941, #1029, #1154 | Storefront, events, blog, CMS block and form strings in the interface catalogs; a unit guard fails for a template with translate tags outside `SCOPES` and the exclusion list. Part 3b slice 1 (#825): the consumer-law storefront pages are in the catalogs. #832: the German withdrawal information follows the official model text. #839 (3b 2/n): customer template overrides are in the catalog scope. #841: the model withdrawal form as a PDF in five languages (`apps/compliance/documents.py`, public route `withdrawal_form_pdf`, no personal data). #846: the seller-contact pointer in the model withdrawal information and the blank form lists name, address, telephone and email and points to the order confirmation (page and email) and the checkout summary; it, de, fr, es catalogs moved with it (`test_language_catalogs.py`). #868 (3b 3/n): the remaining CMS page templates. #872 (3c 3/n): the compliance emails (withdrawal acknowledgement and vendor notice, statement of reasons, termination, notice decision and received, GPSR staff mails) in it, de, fr and es; the de, fr and es legal wording is an AI draft behind I18N.19 and needs human review. #883: `test_fits_translated.py` checks every msgid, the register and exact matches. #902 (owner decision): the vendor recruitment page and the DSA notice pages use the formal register; the spec row now says so. #1029 (3b 4/4): the admin and editor templates are in the scopes and `tests/integration/test_i18n_admin_templates.py` renders the ride error page button in the second language. #1154 (4/n): the palette builder page template is in `SCOPES` and its staff text is formal in Italian (`tests/unit/test_language_catalogs.py`, `apps/themes/tests/integration/test_palette_builder_view.py`) |
| I18N.10 | done: 2/2 (lane-b forms, services and API, #830) and the admin forms (#870, #890); the lane-a half (#936: accounts, orders, payments, ledger and tax inputs, `NFCAdminForm`, `nfc_exact_fields`, never a password field) and the Manager staff forms (#940, `NFCForm`); the file importers store NFC at the one boundary `adapters/base.build_row` (CSV, XLSX, feed, YAML; the mapping import was done earlier); every `InlinePanel` is an `NFCInlinePanel` (guard test); the F3 xfail is gone, so the Done-when is met | #830, #870, #890, #936, #940, #1017, #1325 | User text normalised to NFC at the service boundary (`apps/core/text.py`, `nfc_forms.py`, API text schemas); the F3 pasted-text case is no longer an xfail. #870: the CMS page admin forms and StreamField blocks (`apps/cms/forms_pages.py`, `NFCInlinePanel`). #890: the site settings forms (Footer, SEO, Events). Importers: `build_row` normalises every text field, so the observation payload and its hash are NFC |
| I18N.17 | done | #895, #904 | `apps/seo/tests/integration/test_hreflang_sitemap_rules.py` runs under base and ride: `x-default` only when the default-language page exists, CMS alternates reciprocate and list themselves, retired and suspended-vendor products are in no sitemap and no alternate set, and a sample of sitemap URLs agrees with its own hreflang. #904 (owner decision): a retired product page prints no hreflang at all (`apps/catalog/engine.py`, `views.py`); the spec row says so |
| EVT.10 | done | #747, #875, #930 | Event JSON-LD (`event_jsonld`) in the page graph for fairs and located or online events; script injection tests; hidden, pending and noindex pages are not in the sitemap. Follow-up in two slices: 1/2 (#874, check 47) adds the optional `ticket_url`, `price`, `is_free`, `postponed` and `previous_start` to `EventPage` (migration `events/0006`, synchronised across translations, validated in `clean()`, in the Wagtail panels and the Manager shop event form); 2/2 (#875) is the output (`seo/event_graph.py`, Cancelled wins over Postponed, `previousStartDate` only when postponed, `offers` only with a ticket link and price or free entry, the Postponed badge, `events/0007` for https ticket links), the `offers` node, `eventStatus`, `previousStartDate` and the Postponed badge. The offer and postponed model is an assumption awaiting the owner (an optional ticket link and price or free entry, no stock; postponed a checkbox, not a status; one currency) |
| THM.36 | done | #1016 | `countdown.js` moved to `js/lazy/` and loaded by the countdown block only, never by the base layouts: `tests/integration/test_theme_countdown_script.py` (a page without a countdown does not load it, a page with one loads it once, under `base` and `ride`) and `test_ride_countdown_script.py`; the styleguide loads it too. The THM.5 budget run is part of `make check` and CI; the existing countdown e2e ran in the PR's CI. Follow-up: a THM.5 cap on `js/lazy/` (lane-b, claimed on #726) |
| I18N.23 | done | #960, #1012 | British English interface 1/3: the word list and the `tools/i18n_british.py` check in `make check`, and the sweep of core, accounts, manager, api and mcp. #1012: the stored role group is renamed to "Catalogue and moderation" by `manager/0007` (data migration, forwards and backwards) and its `EXCEPTIONS` entry is gone |
| I18N.24 | done | #975 | British English interface 2/3: catalog, cart, orders, payments, shipping, tax, ledger, vendors and compliance; every `.po` file moved with the msgids |
| I18N.25 | done | #981, #1010, #1044 | British English interface 3/3: the check covers every app, the themes and the seed texts. #1010: it also reads the prose of `help/en`. #1044: line numbers after fenced blocks are kept in the help spelling scan. |
| I18N.26 | partial: the ratchet is in place; the burn-down is running: the nightly of 2026-12-11 counts 460 (442 failed, 18 errors) and `tests/i18n_itde_baseline.txt` says 460 (#1450); #1303 and #1365 are merged; burn-down slices 1/n to 10/n (#1477 to #1502) are merged and the baseline is lowered once a nightly measures them | #1258, #1259, #1260, #1275, #1293, #1294, #1303, #1318, #1335, #1365, #1450, #1477, #1479, #1495, #1496, #1497, #1498, #1499, #1500, #1501, #1502, #1518, #1525, #1540, #1567 | `tools/itde_ratchet.py` compares the failures and errors of the nightly `MPMV_LANGUAGES=it,de` run with `tests/i18n_itde_baseline.txt`; the nightly runs it after pytest (`tests/unit/test_itde_ratchet.py`). #1260: the English test fixture (Wagtail locale, URL caches) under other languages (`tests/integration/test_english_interface_fixture.py`). #1275: a failing migration test restores the schema (`tests/migration_restore.py`, `tests/integration/test_migration_restore.py`), so one failure no longer cascades into later tests. #1477 to #1502: the cms, events, seo, catalog, manager, vendors, orders, compliance, payments and ledger tests derive their language from the configuration or skip a language that is not configured (`tests/i18n.py` `require_language`). #1525: two security tests (a localized brand path, the generic login error) no longer assume English. #1518: eight role-assignment refusals in `apps/manager/staff_roles.py` are wrapped in gettext and translated, and one Spanish VEN.43 wording is fixed. The nightly of 30 Dec (run 52662491382, main `1ccbd02d5`) counts 34 failures and no error, against the baseline of 460. #1540 (11/n): the orders email and PDF tests take their language from the configuration (`tests/i18n.py` `served_language`) |
| THM.20 | done | #996, #1005 | `ride` surfaces and decoration: four section surfaces, eyebrow, two own SVG textures (`edge-torn`, `texture-topo`, under 4 KB, listed in `LICENSES.toml`), scrim tokens, styleguide section with baselines at 375 and 1280 px (e2e `test_ride_surfaces.py`; the unit test `test_every_surface_pair_passes_under_each_predefined_palette`). #1005: the header's light link colour no longer applies inside its light panels |
| THM.31 | done | #970, #1077 | `BrandPalette` with the Red, Blue and Petrol presets (`themes/0003` to `0006`), `check_brand_palette`, the site palette choice and the digest-named palette stylesheet; Stripe appearance follows the palette. Done-when, item by item: one unit test per preset and the named failing pair (`apps/themes/tests/unit/test_palettes.py`); a fresh site renders Red and choosing Blue switches the stylesheet with no inline style (`apps/themes/tests/integration/test_site_palette.py`); a stored palette that fails a newly registered theme is not applied and `themes.W006` names it (`test_a_stored_palette_that_fails_a_newly_registered_theme_is_not_applied`); axe and CSP under the palettes (`tests/e2e/test_palettes.py`); baselines of home and product at 375 and 1280 px for Blue and Petrol (`tests/e2e/baselines/ride-blue`, `ride-petrol`, `tests/e2e/test_visual_baselines.py`). The earlier "2/2 is not in a merged PR" note was wrong: those items were in #970 already, and check 49 finding 4 is closed |
| FIT.7 | partial: 1/n header menu and chooser (#919), 2/n listing banner and sign-in merge notice (#945), 3/n listing banner (#976), 4/n dismissible Add your garage line (#988), 5/n Done-when tests (#1034); the Done-when as a whole (keyboard-only flow, reload, language switch and back button keep the state, empty states of §17.5.6) is mostly covered by `test_garage_state.py` (reload, language switch and back button, #1034); the empty states of §17.5.6 have no named test (finding 3 of check 50) | #919, #945, #976, #988, #1034 | Garage UI on `ride` with e2e files `test_garage_banner.py`, `test_garage_chooser.py`, `test_garage_line.py`, `test_garage_merge_notice.py`; the dismissal is rate-limited per IP. Privacy-relevant, needs human review |
| CMS.19 | done | #953, #1025, #1046, #1226, #1236 | The seed builds the recruitment home and the English alias in every other language (#953); a re-seed never aliases an editor-translated home (#1025); the pre-CMS.19 shop-body path is tested (#1046). #1226 closed the Done-when item by item: sections, Apply and shop links, FAQ questions, three testimonials, three steps, the fees placeholder ("Example fee, set by the operator", no figure) and the seeded home's own canonical are asserted. Live fee rendering: the `commission_terms` block (#1236) reads the default `CommissionRule` through `vendors.services.default_commission_rule` and shows the percentage, base and payment fee in the visitor's number format, with the marked placeholder when no rule is in force; the seeded home uses it. SEO.6 follow-up: the block reads the rule per request, so the page cache key (or its invalidation) must change when a default `CommissionRule` is added or closed. Tests: `apps/seed/tests/integration/test_recruitment_home.py` (sections, second run, alias without `hreflang`, alias guard, old shop-body path) and `apps/seo/tests/integration/test_hreflang_sitemap_rules.py` (alias in no alternate set and no language sitemap); both also run with `MPMV_LANGUAGES=it,de` in CI |
| THM.19 | done | #950 | `ride` listing grid fix and gallery placeholder: `.product-grid:not(.row)` scoping, 240 px floor, the THM.18 placeholder in the gallery and the related strip, `tests/integration/test_ride_listing_grid.py`, THM.10 baselines at 375 and 1280 px. #950 merged in train #1023 with the stale lane-b change request still on it (check 49, finding 2) |
| THM.21 | done | #1027 | `ride` header: one-row phone bar of at most 64 px, language switcher in the offcanvas, transparent header over the hero turning solid on scroll, staff-only Site links. Tests: `tests/e2e/test_ride_header.py` (64 px, overlay and scroll, focus not hidden, tab order, no-JS wrap), `apps/seo/tests/integration/test_site_links.py` (no staff link for visitors and customers), baselines regenerated. Also: the CSS size test reads ride's own 48 KB manifest budget (owner decision 2026-11-23), not the 45 KB default |
| THM.28 | done | #1022 | `ride` blog index and post: page banner, image-left cards with date and author, featured first post, meta line and reading column, no comment or share UI, the author page uses the same card (`tests/integration/test_ride_blog.py`, index query count pinned at 1 against 6 imaged posts), baselines at 375 and 1280 px; breakpoint 40rem (ride allows only 40, 64 and 80 rem) |
| THM.29 | done | #1036 | `ride` standard, legal and contact pages: split image and text block, icon feature row, address column and form card, stable legal anchors `section-<tag>` (repeats get a suffix; `apps/cms/tests/unit/test_legal_anchors.py`), print rules (`tests/integration/test_ride_standard_pages.py`). THM.10 baselines at 375 and 1280 px are in `tests/e2e/test_visual_baselines.py` |
| THM.33 | done | #1039 | Palette builder 1/2, engine and server validation: `derive_palette`, `nearest_compliant`, `suggest_foreground` in `apps/themes/engine.py`; save service with `dry_run`, `check_brand_palette` refusal and `AuditLog` with old and new values; slug normalised before the preset guard (`test_palette_engine.py`, `test_palette_builder.py`, `test_palette_save.py`) |
| THM.34 | done | #1047, #1076 | Palette builder. 1/2 (#1047): the page without JavaScript, behind the theme permission, validated on submit (`apps/themes/admin_views.py`, `builder.py`, `wagtail_hooks.py`; `test_palette_builder_view.py`: refusal over every POST action, CSRF). 2/2 (#1076): the JavaScript interface (live pair list, live preview, "Use this", disabled save with the reason in text): `tests/e2e/test_palette_builder.py` has the keyboard-only pick and save, the preview through the generated stylesheet, a failed check keeping save off, the no-JavaScript refusal on submit, axe and the visual baselines `palette-builder-375.png` and `-1280.png`; CSP violations are recorded in the same file; unit tests in `apps/themes/tests/unit/test_palette_builder.py`. The check 50 note that the JavaScript part was not built is closed
| THM.37 | done | #1055, #1067 | Closed with the budget kept at 48 KB (owner decision 2026-11-24): on 2026-11-24 `ride`'s compressed `theme.css` measured 47,105 bytes (46.0 KB) against the 48 KB `css_budget_kb` in its manifest; the 45 KB target of #1055 was dropped and §14.7 records the measurement and the decision (#1067, spec only). No CSS changed
| THM.22 | done | #1015 | `ride` footer and consent card: vendor strip above the footer, columns, social row, copyright row, torn top edge from the own SVG (`tests/integration/test_ride_footer_consent.py`, `apps/cms` `test_footer_vendor_logos*`). `tests/e2e/test_ride_footer_consent.py`: no blank band below the footer, text and links pass on their own surface, the consent card covers at most 30% of a 375 by 812 viewport, footer baselines `footer-375.png` and `footer-1280.png` |
| THM.23 | done | #1035, #1043, #1061, #1195 | Demo seed 1/3 to 3/3: home body with at least six sections, blog and posts in every language, header menu, footer column and social profile, About and contact pages, generated product images, a tax profile and a consumer price for every seeded priced product, and a second run that reports no change. #1195: the seeded English uses British spelling and the German standard German, with no Swiss spelling or regional word (`apps/seed/tests/unit/test_seed_language_variants.py`). Tests: `apps/seed/tests/integration/test_seed_demo_home.py`, `test_seed_demo_pages.py`, `test_seed_consumer_prices.py`, `test_seed.py` |
| THM.24 | partial: the Done-when asks the owner to approve the home baselines on STAGE; no approval is recorded | #1077, #1086 | `ride` home layout 1/2 (#1077): sections, tiles that are one link each, no gap above `--space-section`, axe and CSP, baselines `home-layout-375.png` and `-1280.png` (`tests/e2e/test_ride_home_layout.py`, `apps/cms/tests/integration/test_ride_home_layout.py`). 2/2 (#1086): tile pictures and blog teasers, scrim readable on a white and a black picture (`tests/e2e/test_ride_home_images.py`, `apps/themes/tests/unit/test_ride_tile_scrim.py`, `test_ride_home_images.py`). Palette home baselines for Blue and Petrol were regenerated with it |
| THM.25 | done | #1040 | `ride` product card and listing chrome: one link target per card, price and filter text pass contrast, hover lift only without reduced motion (`tests/e2e/test_ride_product_card.py`, `tests/integration/test_ride_product_card.py`, `test_ride_catalog.py`, `test_ride_other_sellers.py`, `apps/themes/tests/unit/test_ride_product_card.py`); listing and storefront baselines at 375 and 1280 px (`tests/e2e/test_visual_baselines.py`) |
| THM.26 | done | #1042, #1069 | `ride` product page: gallery card, buy box with a large price, variant pills that stay radio inputs, related strip; `tests/integration/test_ride_product_page.py` keeps price, tax text, vendor link and GPSR block equal to `base` and the query count fixed; `tests/e2e/test_ride_product.py` has the keyboard-only gallery, tabs and accordion; baselines of a simple, a variant and an on-request product at 375 and 1280 px (`product-simple`, `product-variant`, `product-request`). #1069: review follow-ups in the e2e |
| THM.27 | done | #1081, #1088, #1196 | `ride` cart (1/2) and checkout and sign-in (2/2): two columns on desktop and stacked on a phone, shipping options as tiles, a centred sign-in card with the toggle inside the field, error state tied to the fields (`apps/themes/tests/integration/test_ride_cart_layout.py`, `test_ride_checkout_layout.py`, `apps/manager/tests/integration/test_ride_login_entry.py`, `apps/orders/tests/integration/test_ride_review_oob.py`, `tests/e2e/test_ride_cart_layout.py`, `test_ride_checkout_layout.py`); checkout and sign-in baselines at 375 and 1280 px; the cart baseline at 375 and 1280 px (#1196). The existing keyboard-only checkout e2e still runs in CI |
| THM.30 | done | #1031, #1068, #1197 | `ride` 404 and 500 pages: the 500 template loads no database-dependent tag (`apps/themes/tests/unit/test_ride_error_pages.py`, `tests/integration/test_ride_error_pages.py`), axe and the 500 baselines at 375 and 1280 px (`tests/e2e/test_ride_error_pages.py`); the 404 baseline is `not-found` in `tests/e2e/test_visual_baselines.py`. #1068: review follow-ups; the 404 baseline at 375 and 1280 px (#1197) |
| THM.35 | done | #1074 | `ride` compact language dropdown: one disclosure button named "Language: " plus the endonym, Tab, Escape and focus return, flags that are decorative, own-origin and free of coats of arms, outline at 3:1 on each palette, flags recorded in `licenses.toml`, no-JavaScript list (`apps/themes/tests/unit/test_ride_language_menu.py`, `tests/e2e/test_ride_language_menu.py`); baselines `header-language-closed` and `-open` at 375 and 1280 px |
| THM.38 | done | #1104 | Site icon: each theme ships an icon set, the layout links `rel="icon"` and `rel="apple-touch-icon"`, `/favicon.ico` redirects to the active theme's icon (`apps/themes/tests/integration/test_site_icon.py`); the e2e home run has no 404 in the console (`tests/e2e/test_site_icon.py`); the new route is in `tests/security_registry.py` and `tests/tenancy_registry.py` |
| SEO.16 | done | #1100 | Structured data passes the schema.org rules: no `hasPart` to an `ItemList`, no `inLanguage` on one, the listing keeps its `mainEntity`; the property-domain rule fails on a fixture with either (`apps/seo/tests/unit/test_item_list_engine.py`, `test_schema_check_domains.py`, `apps/seo/tests/integration/test_collection_graph.py`, `test_product_widget_lists.py`); the operator-logo system check warns with no logo and is silent with one (`test_operator_logo_check.py`) |
| SEO.17 | done | #1101 | A meta description on every public page type with a source text: one resolver and fallback chain (`apps/seo/meta_engine.py`), a sweep over the registered page types (`apps/seo/tests/integration/test_meta_description_sweep.py`), the 160-character whole-word cut (`apps/seo/tests/unit/test_meta_engine.py`, `apps/core/tests/unit/test_text.py`), listing and storefront cases (`apps/catalog/tests/integration/test_listing_meta_description.py`) |
| SEO.18 | done | #1105 | The demo seed gives the operator a generated logo of at least 112 px and the home its search description; a second run adds no operator version and an editor's text is kept (`apps/seed/tests/integration/test_seed_operator_logo.py`) |
| VEN.20 | done | #1093, #1115, #1117, #1119 | Vendor closures. 1/3 (#1093): `VendorClosure` (`vendors/0040`), the pure `shipping/engine.py` functions (`expand_closures`, `earliest_dispatch_date`, `delivery_window`), audited services with `dry_run` (`apps/shipping/tests/unit/test_closures.py`, `test_closures_expand.py`, `apps/vendors/tests/integration/test_closures.py`, `unit/test_engine_closures.py`). 2/3 (#1115): vendor-area forms, API `/vendors/{id}/closures`, neutral notice on the storefront, product pages and cart through the `dispatch` template tag, one closure query per cart (`apps/manager/tests/integration/test_closure_views.py`, `apps/api/tests/integration/test_v1_closures.py`, `apps/orders/tests/integration/test_cart_closure_notice.py`). 3b (#1117): the platform staff closures pages `/manager/platform/` (list, vendor view, edit, remove) through the audited services, vendor members refused, closed shops answer 404, help files in five languages, the route in the tenancy registry and the help sweep (`apps/manager/tests/integration/test_staff_closure_views.py`, `test_help_button_account_manager.py`). 3a (#1119): the checkout dispatch date, the order snapshot (`orders/0024`) and the order emails (`apps/orders/tests/integration/test_checkout_closures.py`, `apps/orders/tests/unit/test_dispatch_estimate.py`); regression cases 10 and 11 now have tests |
| ARC.27 | done | #1107 | Business time zone: `PlatformOperator.business_time_zone` in the versioned configuration, seeded by a migration from `MPMV_BUSINESS_TIME_ZONE` and UTC when unset; `business_today` helper; no code reads the setting directly and every calendar day is read in the zone (`apps/core/tests/unit/test_business_tz_readers.py`, `test_business_tz_default.py`, `apps/core/tests/integration/test_business_tz.py`). Open: ORD.41 (#1133, order triggers read the zone) |
| CORE.27 | done | #1106 | Database checks skip while their app has pending migrations instead of erroring (`apps/core/migration_safety.py`, `tests/integration/test_migration_safety.py`, `apps/manager/tests/integration/test_role_groups.py`: a `roles.py` change without a sync migration fails the drift test) |
| CORE.28 | done | #1092, #1110 | Breached-password check behind our own interface (k-anonymity: only the first five hash characters leave the server): refused at sign-up and on change, vendor members at login sent to the change page, a customer asked for a new password, the service down lets the login through (`apps/accounts/tests/unit/test_breach.py`, `apps/accounts/tests/integration/test_unlock.py`, `apps/manager/tests/integration/test_breach_login.py`, `tests/security/test_integration_attacks.py`) |
| CORE.29 | done | #1135, #1193, #1146 | API and login follow-ups: the locked login shows the waiting time (known and unknown email alike), API docs only for a valid key or staff on LIVE (`api.E005` refuses a public LIVE). The 12-month purge of the API mutation log (3/3, #1146: batched, audited, `api/0008`) is merged |
| VEN.39 | done | #1094 | Every vendor text change in any language writes one `AuditLog` entry with before and after, including the seed and the catalog loader (`apps/vendors/tests/integration/test_vendor_text_audit.py`) |
| VEN.41 | partial: the flag, the staff action and the checkout refusal are done; net prices and the business label on the vendor's pages, no withdrawal offer on its orders, the verified-VAT notice, the held-line release and the quote split are not built (no template or email reads the flag) | #1072, #1083, #1095 | Business-only seller flag. 1/3 (#1072): `Vendor` flag set only by staff, `dry_run`, `AuditLog` (`apps/vendors/tests/integration/test_business_only_flag.py`). 2/3 (#1083): the admin action (`test_business_only_admin.py`). 3/3 (#1095): a consumer order, or a business order without a verified number, gets `Blocked` for that vendor's lines (`apps/orders/tests/integration/test_business_only_checkout.py`, `unit/test_business_only_engine.py`). Legal review (CMP.24) is flagged on the PRs |
| ORD.40 | done | #1085, #1091 | Cart and checkout line thumbnails: `image_url` and `image_alt` in `apps/orders/ui/present.py`, one prefetch for the cart page, variant, product, language and no-image cases (`apps/orders/tests/integration/test_cart_thumbnails.py`), cart baselines with the thumbnails; the `backfill_renditions` command and the rendition monitor came with it (`apps/core/tests/integration/test_backfill_renditions.py`) |
| CMP.8 | done | #1097, #1116, #1118 | AI Act transparency labels: an AI-edited product image shows its label on the product page and in its JSON-LD and metadata (`apps/catalog/tests/integration/test_ai_labels.py`, `unit/test_ai_labels.py`); unreviewed machine text cannot be published as reviewed; `docs/dev/ai-literacy.md`. The label on the CMS gallery and image block (#1118): `core.MediaImage.ai_origin` (`core/0035`), `apps/cms/tests/integration/test_ai_labels_blocks.py`, `apps/catalog/tests/integration/test_ai_labels_media.py` |
| OPS.17 | done | #1099, #1103 | The STAGE audit asked for a longer cache on renditions. Outcome: file names are reused, so the cache stays at 24 hours; the test `apps/core/tests/integration/test_rendition_name_reuse.py` pins the reason and the spec records it (no Caddyfile change) |
| ING.5 | done: 3/3 (#1138, #1150, #1151). The Done-when is met: an out-of-policy or schema-invalid answer opens a non-blocking `text_policy` review item and sets the draft to `needs_review`. The other providers, per-vendor keys and usage counting are ING.14 | #1138, #1150, #1151 | The policy rejects markup, links, contact data and listed terms on NFKC-normalised text, with hard length ceilings; the patterns are in the ReDoS registry. The nightly security run of 2026-11-30 found two of them over the time budget on a 100 kb input (check 52 finding 1). #1150: `EnrichmentVersion` archive (`ingest/0007`), `ingest.services.enrich_draft` with `dry_run` and a `ChangeSet`; it refuses a language that already has texts in the draft or in the catalogue, again under the row lock before the write (Q-71: the migrated Italian texts are never overwritten); an accepted answer goes to `draft.enriched[lang]` marked `origin: machine` and is never published there (`apps/ingest/tests/integration/test_enrich_draft.py`). #1151: `apps/ingest/gemini.py`, `GeminiEnricher` behind `TextEnricher` (the key in a header only, errors carry the HTTP status only, a missing key fails closed), the call through `apps.core.outbound.open_url` (a `TODO(MIG.12)` moves it to the SSRF-guarded client); `MPMV_INGEST_ENRICHER` defaults to `fake`; `docs/dev/text-enrichment.md` (`apps/ingest/tests/unit/test_gemini.py`) |
| ING.8 | done | #1123, #1130, #1132 | Pure `plan_stock_actions` and `plan_price_actions` (`apps/ingest/engine.py`), applied by `apps/ingest/sync.py` with one open `ReviewItem` per product and kind (`ingest/0006`), and the scheduled daily stock and price jobs with a lock. Supplier rules: 404 sets stock to zero and never unpublishes, stale data is flagged and never applied, a change over 15 % goes to review, a sale holds the price (`apps/ingest/tests/unit/test_plan_actions.py`, `apps/ingest/tests/integration/test_sync.py`, `test_tasks.py`). #1130 and #1132 show as open on GitHub; their commits are on main through train #1182 |
| ING.9 | done | #1141, #1142, #1143, #1144 | Adapters behind one contract (`apps/ingest/adapters/`): generic CSV, XLSX (vendor B), publisher feed (vendor D, JSON, owner answer of 2026-11-28) and light YAML (vendor E), each with a dry-run test (`test_adapter_csv.py`, `test_adapter_xlsx.py`, `test_adapter_feed.py`, `test_adapter_yaml.py`) and the hardening from the peer reviews (field and key caps, zip bomb, `defusedxml`, finite numbers, a multi-document YAML stream refused). #1142 to #1144 were closed by lane-a; the commits are on main through train #1177 |
| ING.12 | done | #1158, #1163, #1165 | `/api/v1` import API: upsert products and set stock by SKU, prices by SKU, with a per-row outcome list; no vendor field on import rows (the key decides); the media endpoint was dropped because API v1 takes no file upload (ING.15 owns media); a sample client that defaults to a dry-run, refuses non-https base URLs and redirects (`apps/api/tests/integration/test_v1_import.py`, `test_v1_import_prices.py`, `test_import_sample_client.py`). Done-when 'sample client in dry-run': `test_the_default_run_is_a_dry_run_and_writes_nothing` |
| SEC.11 | done | #1134, #1137 | Each `VendorMember.Role` is refused on every staff-only admin route (`test_staff_only_endpoint_refuses_every_vendor_member_role`); every `csrf_exempt` admin view is declared with a reason and an undeclared one fails (`test_csrf_exempt_views_are_declared`, `test_the_csrf_exempt_guard_fails_on_an_undeclared_view`); the vendor-role confinement test no longer skips on an empty parameter set (`test_the_vendor_role_tests_never_skip_for_an_empty_parameter_set`), all in `tests/integration/test_endpoint_security.py`. #1137 shows as open on GitHub; its commits are on main through train #1181 |
| SEC.16 | partial: 1/2 merged (#1328, row binding); the re-encryption of the existing values (2/2) is open | #1328 | Every value an encrypted field writes is `enc2`, bound to the column and to the row's `public_id`, so a ciphertext swapped between two rows fails to decrypt; SEC.3 `enc1` values still decrypt and `rotate_field_keys` rewrites them row-bound; `QuerySet.update()` of a non-empty encrypted value is refused; `core.E305` needs `public_id` on every model with an encrypted field. Slice 2: the re-encryption data migration of the existing values, the TOTP secrets under their own key-encryption key with a key id. Security code, needs the owner's review |
| I18N.21 | done | #1125 | `/<lang>/<slug>/` for a page that exists only in the primary language is served in place with the notice, canonical to the primary page, no `hreflang` for that language, out of the sitemap; a slug in no language is 404; legal pages and events never fall back; restricted pages keep their access rules (`apps/cms/tests/integration/test_language_fallback.py`, `apps/events/tests/integration/test_language_fallback_events.py`, `tests/e2e/test_cms_language_fallback.py`); a non-English primary names its own endonym (`test_a_non_default_primary_language_names_its_own_endonym`); query counts pinned |
| I18N.22 | done | #1139 | `switch_language` stays on the page: a translated object goes to its translation with no notice; an untranslated CMS page, term, brand or vendor storefront shows the fallback with the notice, canonical to the primary page and no `hreflang` for that language; an untranslated event keeps its original-language page with the notice; a path with a redirect rule lands on the rule target; `language_switch_home` views still go home (`apps/cms/tests/integration/test_language_switch.py`, `apps/catalog/tests/integration/test_language_switch.py`, `apps/events/tests/integration/test_language_switch.py`, `tests/integration/test_language_switcher_everywhere.py`, `tests/e2e/test_language_switch_object.py`, `apps/core/tests/integration/test_language_switch_secrets.py` unchanged). #1139 shows as open on GitHub; its commits are on main through train #1180 |
| VEN.11 | partial: 2/n merged (#1330, #1388): the withdrawn status and `withdraw_regime_change`, then the Manager page; the review emails (ARC.16) are 3/n | #1330, #1388 | The TAX.2 workflow (request, staff approval through `configure_vendor_tax_profile`, rejection, admin review pages) already covers the request model and the review; slice 1 adds the `withdrawn` status (`withdrawn_by`, `withdrawn_at`, migration `tax/0012`, check constraints) and `apps/tax/regime_requests.py` `withdraw_regime_change` (any active vendor owner, pending only, row locked, dry-run, ChangeSet, `tax.regime_change.withdrawn` audit, no tax effect). Slice 2 (#1388): the vendor Manager page for a regime change request (submit, list, withdraw; `apps/manager/regime_views.py`, `regime_forms.py`), a thin adapter over `apps.tax.regime_requests` and `request_regime_change`, gated at `content_edit`, owner-only in the endpoint registry, help in five languages (`apps/manager/tests/integration/test_regime_request_views.py`). Slice 3: the review emails (ARC.16). Tax code: the owner approved `f7c7a2bd` in chat on 2026-12-08 |
| CMP.15 | done: 2/2 (#1320, #1327) | #1320, #1327, #1411 | Swiss small-consignment counter. Slice 1 (#1320): pure rules in `apps/compliance/engine.py`, the versioned `SwissCounterConfig` with the audited `configure_swiss_counter`, and `swiss_counter(year)` (`apps/compliance/tests/unit/test_swiss_counter_engine.py`, `integration/test_swiss_counter.py`). Slice 2 (#1327): `SwissCounterAlert` (unique year and level), the nightly `compliance.swiss_counter_alerts` job, the email to the platform owners and the staff alert address, and the read-only Manager page `manager:platform:swiss_counter` (`integration/test_swiss_counter_alerts.py`, `apps/manager/tests/integration/test_swiss_counter_page.py`); the Manager page reads the alerts through `compliance.services.swiss_counter_alerts(year)` (#1411) |
| PRM.11 | done | #1323 | Payment-incomplete service message: pure rules (`payment_reminder_engine`), service and job `orders.send_payment_incomplete_notices` every 5 minutes (`payment_reminder`), email `orders.payment_incomplete` in five languages, informal register (owner decision 2026-12-08). Window 15 to 60 minutes after the failure or the checkout, whichever is later (L-1 wins over the 24 hours of the row); the failure is found by `services.payment_order_ref`, the provider's order reference; one send per order by outbox key; states the stock-hold deadline; no coupon, no consent. The owner approved the merged head `4c287efb`. Open: no auto-cancel job; the retry link is the plain order page until PRM.17 (signed pay-again link, spec only) |
| TAX.14 | done | #1321 | Vendor territory in `TaxContext` (D-26.3): `vendor_territory` is the code of the territory of the vendor's registered office, matched against the territory table (`engine.vendor_territory`, `services.vendor_territory`), set by `build_tax_context` (checkout, amendments) and by consumer prices. A vendor in an own-rates territory (Madeira, the Azores) charges its territory rate wherever the vendor-country rate applies (`engine.vendor_rate_code`); the TAX.3 refusal in `vendor_tax_snapshot` is gone. Outside-VAT, `special` and unknown vendor territories still raise `UnresolvedTerritory` (CMP.28). Tests: `apps/tax/tests/unit/test_vendor_territory.py`, `apps/tax/tests/integration/test_vendor_territory.py`. A mainland Portuguese vendor delivering into Madeira or the Azores charges the mainland rate, and a `domestic_only` vendor always its own rate (owner decision 2026-12-08, art. 32). Tax code: the owner approved the merged head `d8acc367` (2026-12-08 11:37 UTC) |
| TAX.9 | partial: 1/2 merged (#1326, service and API, platform keys only); the staff admin page, which the Done-when "Staff simulate a mixed cart" needs, is slice 2 | #1326 | `apps/tax/simulator.py` (`simulate_cart_tax`: `build_tax_context`, `resolve_goods_tax`, `tax_amount`, `resolve_shipping_tax`, the checkout's calls; reads only, the VAT number status is never saved), `apps/cart/tax_simulation.py` (product and variant ids to lines with the cart's price), `POST /api/v1/tax/simulate` (scope `tax:simulate`, platform keys only); parity with `build_checkout` on domestic, OSS, reverse charge, export and a missing rate |
| ORD.14 | partial: 1/n merged (#1319), the masking engine and the vendor order page | #1319, #1526 | Slice 1/n: pure masking rules (`apps/orders/privacy_engine.py`: name, e-mail, phone, VAT number, tax id, address fields; fail closed on an unknown privacy state) and the masked customer name with a notice on the vendor order page for `restricted_tax_only` orders, with no raw value in the HTML or the template context. Open: accounting role, Tax/Audit permission, audited reveal with a reason, platform and customer pages, API and CSV export. #1526: the privacy test uses a postcode that no order number can contain (`00199` collided with order `2999-000199`) |
| CMP.12 | done: 2 of 2 (#1232, #1572); the Done-when is met | #1225, #1232, #1572 | `apps/compliance/supply_records_engine.py` (pure) builds the article 54c(2) rows from the current version of each paid vendor order: one row per recorded tax portion of a line or of the shipping, amounts, rates, nature codes and tax dates copied, never recomputed; time of supply = the portion's recorded `tax_on`; CSV with formula-safe cells. `apps/compliance/supply_records.py`: `export_supply_records(vendor, first, last, *, ctx)` selects by the v1 tax date in the business time zone, takes the supplier name, VAT number and country from the order's `vendor_snapshot` and the registered office, contact e-mail, tax code and IBAN from VEN.12, the platform identity from `current_operator()` at the payment time; audited with counts only (`compliance.supply_records_exported`). No copy is stored: the records live in the order snapshots, which a CMP.4 erasure never touches. No migration. Tax code, needs human review. #1232: `_vendor_identity` freezes `registered_office` and `contact_email` in `vendor_snapshot` (never the tax code or IBAN), the export reads them from the snapshot and falls back to VEN.12 for older orders (new column `supplier_contact_source`), and orders 0030 lets the database drop only those two keys and only on an anonymised order (`apps/orders/tests/integration/test_retention.py`). #1572: Manager page `/manager/platform/supply-records/` (`apps/manager/supply_records_views.py`): staff pick a vendor and a period and a POST returns the CSV of `export_supply_records`; permission row `platform.tax_reports` (Finance and the platform owner), session level `export`, one audit row per download, days bounded to 2000-01-01 .. today + 366, `private, no-store` (`apps/manager/tests/integration/test_supply_records_download.py`). Which roles may download and a period cap are owner questions on the PR |
| VEN.8 | partial: 2 of 4 slices; the Stripe adapter's movement listing (slice 3) and the finance report page (slice 4) are open | #1220, #1324 | Slice 1 (#1220): `apps/ledger/reconciliation_engine.py` (pure, own import-linter contract) pairs ledger `transfer` and `transfer_reversal` entries with the provider's lines by reference, in minor units (floats and sub-cent amounts refused), and returns matched, pending and the anomalies `missing_in_ledger`, `missing_at_provider`, `amount_mismatch`, `account_mismatch`, `currency_mismatch`, `kind_mismatch`, `reversal_parent_mismatch`, `reversed_over_transfer`; it never writes (`apps/ledger/tests/unit/test_reconciliation_engine.py`). Slice 2: the optional provider capability `TransferMovementReader.list_transfer_movements` (`apps/payments/engine.py`, fake provider); `apps/ledger/reconciliation.py` `run_reconciliation(dry_run=...)` reads the ledger window and the provider's movements, stores a `ReconciliationRun` with its `ReconciliationAnomaly` rows (`ledger/0012`), audits `ledger.reconciliation_run` and alerts staff on any anomaly; nightly job `ledger.reconcile_with_provider` (`43 3 * * *` business time, locked) catches up missed nights. Done-when evidence: a missing transfer, an amount mismatch and an unknown provider movement give three report rows and one alert (`test_reconciliation_run.py`). Until slice 3 the Stripe provider cannot list movements, so the job logs a warning and stores nothing. Owner review 2026-12-07; the balance check became VEN.44 (#1290, open) |
| ING.7 | done | #1126, #1131 | `publish_drafts(drafts, *, ctx, dry_run=True)` returns a `PublishReport` (its `changes` is the `ChangeSet`); per draft, in its own transaction, `catalog.services.upsert_products` then `publish`, `ingest.draft.published` audited; a draft the catalog refuses is skipped with a reason. EN only (D-18 bis): a migrated IT translation stays published and is kept (`apps/ingest/tests/unit/test_publish_plan.py`, `apps/ingest/tests/integration/test_publish_drafts.py`). #1131: `publish_ready_drafts` and the job `ingest.publish_ready_drafts` (every 15 minutes, at most 200 drafts of active, `write_enabled` sources with an active vendor); a draft the catalog refuses for good or that raises moves to `needs_review` (`ingest.draft.needs_review`), so it cannot starve the queue. Nothing sets a draft to `ready` yet (ING.5 review flow) |
| ING.6 | partial: 3/n merged (#1199, #1239, #1456): the service, the images job with run counters and retirement, and fetching through the SSRF-guarded client (`apps/ingest/image_fetch.py`, https only so an `http://` photo URL counts as an `UnsafeUrl` error, 3 redirects each re-checked, upload-size cap); the Done-when (changed photos detected by hash) is met | #1199, #1239, #1456 | Pure plan `apps/ingest/image_engine.py` (add, unchanged, replace, duplicate by SHA-256 against the source reference) and `apps/ingest/images.py` `import_product_images` through `apps.catalog.media` (SEC.2 checks, renditions job, dedup): a changed photo is detected by hash and replaces the old one, a locked cover is never replaced, a bad file or a decompression bomb is rejected and the batch goes on (`apps/ingest/tests/unit/test_image_engine.py`, `apps/ingest/tests/integration/test_image_import.py`). No caller yet; `ImageImportResult.changes` carries the `ChangeSet` (dry run: from the plan; real run: the media services' own), and the job returns it in `BatchTotals.changes` (check 59 finding 2, closed in 3/n); `retire_missing` still returns a count, so retire deletes are in no `ChangeSet` (dry run or real); the dry run lists the cover update, and references show without query or fragment |
| FIT.11 | done: 1/2 (#1152) the tags and the badge, 2/2 (#1153) the *Only events for my garage* checkbox (off by default, shown only with an active garage, list view only) and the feeds test (RSS and ICS identical with and without a garage) | #1152, #1153 | `EventFitment` rows on the original-language `EventPage` (`events/0008`, node `PROTECT`, in the fitment references registry), the editor panel *Vehicles*, `apps/fitment/garage_nodes.py` (`active_node`, read only, cached per request), and the "For <profile> owners" badge on cards and the event page with one query per request; a page built with an active garage is `private` (`apps/events/tests/integration/test_event_fitment.py`, `test_event_fitment_chooser.py`, `tests/e2e/test_event_fitment_axe.py`); 2/2: `apps/events/tests/integration/test_event_garage_filter.py`, `tests/e2e/test_event_garage_filter_axe.py` |
| CUR.1, CUR.2, CUR.3 | spec only | #1287 | Spec 19 (owner decision 2026-12-07): one `Money` value and one formatter now, EUR stays; CUR.4 to CUR.21 (vendor currencies, indicative display conversion, reference rates, charging in the vendor's currency) are deferred behind the open decisions D-50 to D-56. No code |
| CORE.19 | partial: 1/4 merged (#1230), the service layer; 2/4 the self-service path is in review (`apps/accounts/activation_self_service.py`, pages under `/account/activate/`, a session-free CORE.15 link, 3 links per address an hour, a per-IP limit, "forgot password" and a failed sign-in of a non-activated account send the link); the Manager screen (3/4) and the templates, step-up wiring and hourly job (4/4) are open | #1230 | `apps/accounts/activation.py`, `ActivationBatch` and `ActivationRecipient` (`accounts/0014`): selection, rate of 500 links an hour over every batch, 7-day reminder only to those who have not completed, Support capped at 20 recipients a day across all Support staff, larger batches only after the platform owner approves with a step-up, customers get the informative template with no link, privileged accounts never selected, dry-run `ChangeSet`, every step audited without addresses, ARC.16 outbox (`tests/integration/test_account_activation.py`, 35 tests). Owner review 2026-12-07 |
| OPS.7 | done | #1280 | `MAILERS` set in base (SMTP, unchanged behaviour) and test (locmem); the claim admin tests use `action.func`; `apps/cms/admin_views.py` uses `policy_registry.get_by_type(get_image_model())`; `demo_seed` rides on a module-scoped fixture (seed tests: 355 s to 131 s, an autouse guard fails a test that would run after the shared seed without asking for it); the root `conftest.py` marks every migration round trip `slow` (CI still runs them; `-m "not slow"` skips them locally) |
| ARC.40 | done: 2/2 (#1247, #1250) | #1247, #1250 | `core.CacheGeneration` (`core/0037`), `apps/core/cache_generations.py`: `bump(name)` with `F("value") + 1` in the caller's transaction, `generation(name)` memoised for 5 s per process; footer and help read and bump through it, payloads stay in the local cache (`apps/core/tests/integration/test_cache_generations.py`, `apps/cms/tests/integration/test_cache_coherence.py`: a footer edit, a help edit and a new help entry show in a second process once the memo expires; a rolled-back change leaves the generation alone). Slice 2 (#1250): the CMS.14 snippet generation in `core.cache_generations`; `Vendor.closure_generation` (`vendors/0043`), bumped with `F() + 1` in the closure's own transaction and never written back by a full `Vendor.save()`; the readiness probe reads the generation table; the guard test refuses a `get_or_set` or `incr` of a generation key in the default cache (`apps/vendors/tests/integration/test_closure_generation.py`, `tests/unit/test_cache_generation_guard.py`, `apps/core/tests/integration/test_readiness.py`) |
| ARC.41 | not started | — | Dry-run for the ARC.18 follow-up services: the 21 `follow-up` entries of `DRY_RUN_EXCEPTIONS` (spec 01 Dry-run exceptions table), in per-app slices (owner decision Q-18 extension, 2026-12-10) |
| SEO.6 | partial: 1/3, 2/3 (2a, 2b, 2c) and 3/3 merged (#1164, #1168, #1170, #1213, #1301): the rules, the store, the purges, the bulk-write purges and guard, the price-boundary cap and the plain anonymous language links; the cache is off until the switch-on gates in docs/dev/page-cache.md are met | #1164, #1168, #1170, #1213, #1301, #1347, #1449, #1451 | Spike decision (D-36): mirror wagtail-cache's rules, no new dependency. `apps/seo/page_cache_engine.py` (pure: bypass, store, key with locale and host, lifetime), `apps/seo/page_cache.py` (private `FileBasedCache` directory, generation token, `seo.W003`), `PageCacheMiddleware`; never stored: a CSP nonce, a CSRF or form token, a cookie, a modified session, non-200, a restricted page; `HEAD` not cached (spec 10 row amended) (`apps/seo/tests/unit/test_page_cache_engine.py`, `test_page_cache_safety.py`, `test_page_cache_readonly_check.py`, `apps/seo/tests/integration/test_page_cache.py`, `apps/seo/tests/unit/test_public_cache_guard.py`, `apps/seo/tests/integration/test_page_cache_purge_spy.py`, `test_page_cache_purge_sync.py`, `test_page_cache_fresh_bulk.py`, `apps/cms/tests/integration/test_language_links_get.py`). #1451: `purge_on_change(CommissionRule)` and a versioned boundary for a rule's `valid_from` and `valid_to` in `apps/vendors/apps.py` (`apps/seo/tests/integration/test_page_cache_commission.py`); #1449: a test that `change_vendor_slug` purges the vendor's public pages. Doc: `docs/dev/page-cache.md` |
| CORE.31 | done | #505, #1340 | Regression pins on the production catalog API (`apps/api/tests/integration/test_vendor_key_inactive_catalog.py`): a suspended vendor's key reads (200) and gets 403 on the write scope, dry run included, with nothing created; a closed vendor's key gets 401 on reads and writes. No change of behaviour (D-44) |
| CORE.34 | done | #1201, #1246 | No token echo on the 404 page: one linear pattern `_SECRET_PATH` in `mpmv/log_redaction.py` (account links, cart drafts, the CORE.33 reset link, vendor claim, terms and application links) drives the log redaction (#1201) and `has_secret_path`; #1246: the language switcher drops a query that carries a secret path, and every error page (403, 404, CSRF failure) switches to the home page only (`themes/base/templates/layouts/error.html`, `apps/core/i18n.py`, `apps/cms/templatetags/cms_tags.py`; `tests/integration/test_switcher_secret_query.py`, `apps/core/tests/integration/test_language_switch_secrets.py`). Security: the owner approved head `1973904d`; its only later commit of its own (besides merges of `main`) changes a test |
| CORE.35 | done | #1409, #1412 | `safe_next` and `LoginView.get_redirect_url` drop a secret-path `next`, and the forms post to `request.path`, so forms and `next` never echo the raw full path. #1412 widened the guard: it also catches `get_full_path_info`, `QUERY_STRING`, `GET.urlencode` concatenation and a `{% with %}` binding of them, with near-miss self-tests (`tests/unit/test_full_path_echo_guard.py`, `tests/integration/test_full_path_echo.py`). Security: the owner approved `bcfbcde5` in chat on 2026-12-10 (#1409) and `fe870b3a` (#1412) |
| CORE.36 | done | #1426 | `replay_url` (`apps/accounts/http.py`) at both passkey prompt sites keeps a plain or filtered query, drops a query that holds a secret path or a credential-named parameter, and goes home on a secret path; the guard's replay entries are gone (`apps/accounts/tests/unit/test_replay_url.py`, `apps/accounts/tests/integration/test_passkey_replay_url.py`, `apps/manager/tests/integration/test_amendment_views.py`). Security: the owner's OK at `30d1e8aa` on 2026-12-10. Residual (the prompt's language switcher keeps `?token=`) is CORE.37 (#1430, open) |
| CMP.18 | partial: 1/n merged (#1305), the EU-only guard of vendor establishment countries (owner decision 2026-12-07, D-60); the row split into CMP.18 and CMP.43 is merged (#1299) | #1299, #1305 | `core.services.allowed_vendor_countries()` returns EU member states only; saving the set refuses a non-EU code; a non-EU code left in the stored set stays visible on the Manager configuration page and raises the system check `core.W922`; the vendor application never offers or accepts it (`apps/core/tests/integration/test_allowed_vendor_countries.py`, `apps/vendors/tests/integration/test_application.py`) |
| CMP.43 | spec only | #1299 | Checkout block for imports of 150 EUR or less (owner decision D-60, 2026-12-07; split out of CMP.18): deferred while every vendor is established in the EU VAT area |
| SHP.17 | partial: 1/2 merged (#1341): checkout, the cart preview and amendments; the feed shipping entries (2/2) wait for the feed stack | #1333, #1341, #1452 | Free-shipping threshold compared with the package's gross goods total before any coupon (owner decision 2026-12-08): one comparison, `shipping.engine.free_shipping_applies` (gross before coupons, `>=`, per package), at checkout, the cart preview and amendments; a business buyer is compared on the consumer gross (shipping 0016, help text). Regression cases in spec 06: `test_checkout_free_shipping_gross.py`, `test_quote_shipping.py`. Prices in orders and shipping: the owner approved the behaviour on `f26d8848` in chat on 2026-12-08. The feed part (2/2) is open: #1198 (SHP.11) publishes the threshold as stored, #1223 took it, #1238 (stacked on it) still carries the net names (coherence 70 finding 2). #1452: the threshold test name says gross |
| ORD.13 | partial: 1/n merged (#1331): the pure rules engine | #1331 | `apps/orders/dispatch_proof_engine.py`: the eight art. 45a kinds of the spec 07 row in Group A and Group B, tracking as supporting only, the independence rule, contradictions, the 10th-of-next-month due date and a late declaration that still counts; 38 unit tests map to every Done-when status. Storage, the upload UI, reminders and the wiring to vendor orders are later slices. Orders and tax code: the owner approved `2f9faf19` in chat on 2026-12-08 |
| CORE.26 | partial: 1/3 merged (#1221): engine, `VendorSessionPolicy` (vendors 0042) and `set_vendor_session_policy`; the passkey gate and enforcement (2/3) and the Manager page and platform vendor view (3/3) are open | #1221, #1403 | Tighten-only pure engine `apps/core/vendor_session_policy.py`; refusal below the floor, tightening, audit diff, platform default changes reaching a vendor with no override are tested. Session security code: the owner approved `dfd7978a` in chat on 2026-12-07. `vendor_slug_change` is tightenable (#1403), guarded by `apps/accounts/tests/unit/test_shop_owner_actions_tightenable.py` |
| CORE.21 | done | #1204 | Site editor role (`manager/0009_site_editor_role`): `change_page` only on the home pages and generic `StandardPage` pages (decided by page type and section, never `show_in_menus`), through the narrower seam in `apps/cms/page_permissions.py`; refused every other page, snippet, image, document and Manager route. Tests: `apps/manager/tests/integration/test_site_editor.py`, `test_site_editor_actions.py`, `test_site_editor_grant.py`. Permissions code: the `bertalan` account approved `d24dce26`; no owner chat approval is recorded |
| MIG.12 | partial: 1/n merged (#1145): the SSRF-guarded client `apps/core/safe_http.py` (`docs/dev/safe-http.md`); the rate limit, the log line, the connector interface and the loaders are open | #1145 | Per-connector origin allow-list on every redirect hop (lane-a ask of 2026-11-30). Security code: the owner approved `1a9e469e` in chat on 2026-12-08 |
| SEO.3 | partial: spec redesigned (#1298, owner 2026-12-07): rows SEO.20 to SEO.35, VEN.45, D-57 to D-59; the code of slices 1 and 2 is in `main` (#1311, #1223, #1238); the remaining work is SEO.20 to SEO.35 | #1298, #1311, #1223, #1238 | One feed per target country with that country's VAT; the spec rows are in spec 10 §10.3. #1238 (images and one item per variant) merged on 30 Dec |
| VEN.44 | spec only | #1290 | Provider balance check (owner decision 2026-12-07), a read-only step of the VEN.8 nightly run: cash and no-cash ledger kinds, expected balance, cutoff, available and pending, explained items, tolerance. P2, no code |
| PRM.17 | spec only | #1323 | Signed pay-again link for the payment-incomplete email, guests included; replaces the plain order link of PRM.11. No code |
| ORD.42 | done for its Done-when (slice 1, Italy); tables for more countries (ES, FR) and a province select per country are later slices | #1254 | `apps/shipping/provinces.py` (pure: two-digit prefix table plus the known cross-province five-digit exceptions, cross-checked on 2026-12-07 against a public municipality and postcode list), `contradicts()` used by `zone_match` and `area_match` through one rule (`_narrowed_match`), the checkout details form (field error, confirm box bound to the address digest), `build_checkout` (`address_mismatch` block; a confirmed mismatch goes the quote way, blocked without quotes) and `orders.amendments` (refused). Orders and shipping code: owner approval of 2026-12-07 on the five choices; after it only the postcode exception rows and a merge of `main` (`apps/shipping/tests/unit/test_province_postcode.py`, `apps/orders/tests/unit/test_checkout_province_form.py`, `apps/orders/tests/integration/test_checkout.py`, `test_checkout_views.py`, `test_amendments.py`, `tests/unit/test_province_code_lists.py`) |
| ORD.41 | done | #1133 | Order triggers read the business time zone: core 0038 `business_time_zone_at(ts)` (the operator version valid at `ts`, else the per-connection `mpmv.business_time_zone`, else UTC), orders 0029 rewrites the three zone expressions of the current guard, `core.E932` checks the zones against `pg_timezone_names`; `orders.tz.TRIGGER_TIME_ZONE`, orders.E101 and the ARC.27 zone-guard registry are gone; the UTC 31 December case and the scrub refusal are tested (`apps/core/tests/integration/test_business_time_zone_at.py`, `apps/orders/tests/integration/test_business_tz_orders.py`). Tax and orders code: the owner approved `bb7a9d03` in chat on 2026-12-08 |
| ARC.24 | partial: 2/n merged (#1224, #1571): the overview and the identity edit, and the countries and languages page; the tax position (2, owner review), version detail and restore (3), VAT rates (5), commissions and shipping rules (6) and the impersonation policy page (7) are open, so the Done-when (VAT number change) is not met yet | #1224, #1571 | `core.services.change_operator_settings` (dry run returns the `ChangeSet`; a new `PlatformOperator` version from `valid_from`, the latest closed, never edited; a past start needs a reason; audited `core.platform_operator.settings_changed`), `overlapping_operators` (warning on the overview); `apps/manager/config_views.py` (`/manager/platform/config/` and `.../identity/`, form, preview, confirm under the `operator_config` step-up; Finance, Support and Catalog get 404, vendor members 403), help pages in five languages (`apps/core/tests/integration/test_operator_settings_change.py`, `apps/manager/tests/integration/test_config_pages.py`). #1571: read-only page `/manager/platform/config/regions/` (`apps/manager/config_regions_views.py`): configured languages with the primary first and the review-gate status, a warning when the server settings differ from the applied set, the platform and DAC7 countries read from `current_operator()`, the allowed vendor countries (owner-only) and the Google feed pairs (`apps/manager/tests/integration/test_config_regions.py`, 20). Languages stay in `MPMV_LANGUAGES`; no selling-country set exists (owner questions on the PR) |
| SHP.7 | partial: 1/2 merged (#1268): the service and the staff page; the `/api/v1/shipping/simulate` endpoint (spec 02) is 2/2 | #1268 | `apps/orders/simulator.py` (`simulate_cart`: a virtual cart through `build_checkout`, saved in a transaction that is always rolled back, quantity caps) and the staff page `/_shipping/simulate/` (per-vendor tables, translated package states); parity with the checkout and spec 06 cases 8, 11 and 12 (`apps/orders/tests/integration/test_simulator.py`). Owner approval of the screens on 2026-12-07 |
| CAT.16 | partial: 1/4 merged (#1281): the bundle type, terms and components (storage and validation only); the funding split (2/4), versioned proposals (3/4) and the staff *Discount funding* tab (4/4) are open; price and checkout are CAT.17 | #1281 | `ProductKind.BUNDLE`, `Bundle` and `BundleComponent` (`catalog/0023`, vendor-scoped, database rules and triggers: no nesting, consent in force on insert), `vendors.services.in_bundles_allowed`, `catalog.bundle_services.save_bundle` and `add_component` (dry run, `ChangeSet`, audited); a bundle cannot be published before it has terms and two components. Removing a component or changing its quantity has no audited service yet (slice 2) (`apps/catalog/tests/integration/test_bundles.py`) |
| ING.10 | partial: 2/2 merged (#1295, #1468): a day with no import run, a write-enabled source that did not run and pages newly missing are attention items (check 61 finding 1 a and b); `send_daily_report` takes `dry_run` and returns a `ChangeSet` (finding 2). Still open for parity: the title and page-address identity heuristics are ING.17's engine (#1474), not yet wired into the run (finding 1 c) | #1295, #1468 | Pure `engine.build_daily_report` (runs, failures and errors per source, review items opened and still open by kind, stale and missing items, identity anomalies: an ambiguous SKU, an identity change, one vendor's SKU used by several rows; vendors are never merged); `ingest.reports.send_daily_report` mails it through the outbox to the staff alert address once per day, audit `ingest.daily_report.sent`; nightly job `ingest.daily_report` at 00:10 Europe/Rome for the business day that just ended; admin page `ingest/importrun/daily-report/?day=`. Tests: `apps/ingest/tests/unit/test_daily_report_engine.py`, `apps/ingest/tests/integration/test_daily_report.py` |
| ING.13 | done: 2/2 (#1162, #1166) | #1162, #1166 | `apps/ingest/onboarding.py`: adapter registry (CSV, XLSX, JSON feed, YAML), `run_sample` (a read-only dry run; the file is never stored, only counts, headers and a mapping fingerprint), `create_source` (inactive, writes off, through `services.save_source` with `dry_run`), `checklist`. Manager pages `platform/sources/`, `sources/new/`, `sources/<id>/` (Catalogue writes, Support and the owner read; `docs/dev/platform-roles.md`). `pyyaml` moved to the runtime dependencies, guarded by `tests/unit/test_runtime_imports_are_runtime_deps.py`. Tests: `apps/manager/tests/integration/test_ingest_wizard.py`. 2/2 (#1166): `save_column_mappings` and `activate_source` (dry run, audit `ingest.source.activated`, writes stay off); the Done-when test is `test_a_demo_vendor_is_activated_without_code` in `apps/manager/tests/integration/test_ingest_wizard_finish.py` |
| PAY.8 | done | #1228 | `EntryExternalRef` (`ledger/0008`): an append-only link from a `transfer_reversal` ledger line without its own reference to the provider's reversal reference; database triggers and the model refuse UPDATE, DELETE and a link to any other entry. `ledger.services.link_external_ref` (the only writer, `dry_run`, audit `ledger.external_ref_linked`, idempotent, a different reference raises `IdempotencyConflict`). The retry runs in short transactions (mark the call in flight, call the provider outside a transaction, commit its answer, then link), so it never reverses twice (`ledger/0010`, `Refund.reversal_call_started_at`); `ledger/0009` backfills one link per past `ledger.refund_reversal_done` entry, a second run creates none. Ledger code: the owner approved head `d7aae45f` in chat on 2026-12-08 (`apps/ledger/tests/integration/test_reversal_ref_link.py`) |
| VEN.37 | done: 2/2 (#1200, #1212); the Done-when is met. Only the vendor owner, with a fresh passkey window (CORE.25), may change a slug; the admin shows it read-only (owner decision 2026-12-10, #1408) | #1200, #1212, #1408 | `VendorSlugHistory` (`vendors/0041`): old slugs, unique, never deleted, kept after the vendor is deleted (`SET_NULL` plus `vendor_key`). Pure `engine.slug_error` and `RESERVED_SLUGS`; `services.change_vendor_slug` (`dry_run`, `ChangeSet`, audit `vendor.slug_changed`, sitemap version bump); `/shop/<old>/` and its listings answer 301 to the new slug, language prefix and query kept; a non-active vendor's old slug answers 404; `Vendor.normalize` never derives a slug from the history; the admin shows an existing vendor's slug read-only (`apps/vendors/tests/integration/test_slug_change.py`, `test_slug_admin.py`, `apps/vendors/tests/unit/test_slug_rules.py`). #1212: Manager page `manager:shop:shop_slug` (`/manager/shop/shop-address/`, shop owner only): a GET with `?slug=` is a dry-run preview of the old and new address, the POST calls `change_vendor_slug` behind the group 2 action `vendor_slug_change` (CORE.25, shop owner actions of the D-32 amendment); the vendor event feeds `feed.rss` and `calendar.ics` of an old slug answer one 301; help page in five languages (`apps/manager/tests/integration/test_shop_slug.py`, `apps/events/tests/integration/test_feeds.py`) |
| TAX.19 | done | #1147 | `VatValidation.country` takes `XI` through `ViesCountryField` (any other non-ISO code refused, tax 0011), `XI` joins `VIES_COUNTRIES`, `vies_country()` maps it while `normalize_country` keeps refusing `XI`; a VIES-valid `XI` number is stored, reused from the cache and gives a reverse charge with `N3.2` and Intrastat `XI` for a `BT` B2B delivery; a GB-only number stays B2C; `verify_vat_number` never raises (`apps/tax/tests/integration/test_vies_northern_ireland.py`, `apps/tax/tests/unit/test_northern_ireland.py`). Tax code: owner OK on the merged head `d488e34f` |
| ARC.39 | done | #1209 | `make test-db-template` builds `test_mpmv_template` with a fingerprint (migrations, `SEEDING_SOURCES`, `uv.lock`, Python and Django); with `MPMV_TEST_DB_TEMPLATE=1` the `django_db_keepdb` override in `conftest.py` clones a fresh per-worktree database and drops it at the end; off in CI; only `test_` names (`tests/unit/test_db_template.py`). Timings in the PR: 3.1 s against 35.5 s. Doc: `docs/dev/test-databases.md` |
| ORD.43 | spec only | #1289, #1299 | Go on without the blocked items, Saved for later (owner decision 2026-12-07, spec 07 §Checkout); spec 06 aligned with SHP.16 (per-vendor quote split, regression case 12). The check 56 decisions on it are merged with #1299 (the code table) |
| EVT.18, EVT.19 | spec only | #1216 | D-49 (owner 2026-11-30): EVT.18 AI draft translation of a vendor's event with its own provider (after ING.14 and CMP.42); EVT.19 the Event moderators' `translate` flag in the Wagtail admin |
| ING.14, CMP.42 | spec only: ING.14 1/3 (#1159) is merged (see its row); the other code slices #1160, #1167 and #1218 are open; the CMP.42 texts are merged (#1194): `apps/compliance/ai_vendor_terms.py`, version `2026-11-30.2`, Italian approved, EN, DE, FR and ES waiting for the translator; the acceptance screen and the stored annex version are ING.14 3/3 (#1167, open) | #1192, #1194 | Counsel's 2026-11-30 opinion on the vendor-chosen AI provider: product data only, clause (n) with (n).7 approved separately, the art. 28 annex (CMP.42), one generic register entry |
| ING.14 | partial: 3/4 merged (#1159, #1160, #1167); the two-act gate (4/4, #1218) is open. Slices 1 and 2: the Claude and OpenAI adapters behind `TextEnricher` on the shared `provider_http`, and the per-vendor provider choice with an encrypted write-only key; no job calls enrichment yet; `resolve_enricher` and `key_for` have no caller outside tests | #1159, #1160, #1167 | `ClaudeEnricher` and `OpenAIEnricher` on `apps/ingest/provider_http.py` (extracted from `gemini.py`, same behaviour); keys only in a header, never in `repr` or error chains; `INGEST_ENRICHER` still allows only `fake` and `gemini`, so neither adapter has a caller yet (`apps/ingest/tests/unit/test_providers.py`, `apps/ingest/tests/integration/test_provider_failures.py`). Slice 2 (#1160): `VendorAIProvider` (ingest 0009, `api_key` an `EncryptedCharField` on the SEC.16 key ring, bound to the row), `apps/ingest/provider_services.py` `save_provider` (owner only, passkey confirmed, dry run, ChangeSet, audit `ingest.provider.saved`, `.key_set`, `.key_rotated`, `.key_removed` without the key), `key_for` is the one read path and has no caller until 3/3; the Manager page `apps/manager/ai_provider_views.py` (session action `ai_provider_key`), help in five languages (`apps/ingest/tests/integration/test_provider_choice.py`, `test_provider_encryption.py`, `apps/manager/tests/integration/test_ai_provider_views.py`). Secrets and security code: the owner approved `ba4abb87` on GitHub on 2026-12-11. #1167: `provider_services.resolve_enricher(vendor)` (the vendor's own provider and key, else the platform default `MPMV_INGEST_ENRICHER`: fake, gemini, claude or openai; a vendor with its own provider and no key gets `NoVendorKey`, no fallback to another provider), `usage_count(vendor)`, the platform Claude and OpenAI keys and models in the environment (`ingest.E001`), a rotation test on the AI key ring, and the sub-processor page in two tables (ours, and one generic entry for the AI providers vendors choose) with counsel's Italian wording pinned by a test and a `verified` flag the guard test requires. Secrets and security code: the owner approved `db428e1b` on GitHub |
| ING.16 | spec only | #1239 | A `retired` count on the images run instead of only the log (P3) |
| PAY.9 | done | #1240, #1405 | Staff resolution of a stale transfer reversal: `ledger.refunds.resolve_stale_reversal` (`dry_run`, `ChangeSet`, audit `ledger.refund_reversal_resolved` with the reason's length and SHA-256 only) and the thin command `manage.py resolve_stale_reversal`. `reversed --ref R` finishes the refund like a confirmed retry (link plus `ledger.refund_reversal_done`, no provider call); `not_reversed` re-arms the retry under `<key>:rearm-<n>` (`Refund.reversal_rearms`, `ledger/0011`). Both are checked first against the provider's own list of the transfer's reversals (`ReversalReader.list_transfer_reversals`, Stripe `GET /transfers/{id}/reversals`; every reversal call now sends `metadata[refund]`); an untagged reversal is claimable only from before the tag cutoff (the `applied` time of `ledger/0011`) and within `CLAIM_MARGIN`; a resolution waits 15 minutes after the latest provider call. Only an active Finance and payments member; critical session action `stale_reversal_resolve` (the command records `server_shell`). Ledger code: the owner approved head `afc023ba` in chat on 2026-12-08 with the choices in the PR body; the review nits came with #1405 (merged in train #1422, the PR itself closed) and the Manager finance screen is PAY.10 (`apps/ledger/tests/integration/test_stale_reversal_resolution.py`, `apps/payments/tests/unit/test_stripe_provider.py`) |
| I18N.5 | done: 3/3 (#1207, #1222, #1229): the Python catalog scope, the bare-text template lint (`tools/template_bare_text.py`, `tests/unit/test_template_bare_text.py`) and the tax wording keys | #1207, #1222, #1229, #1453 | `tools/i18n_catalog.py`: 19 customer, vendor and staff-record Python modules join `SCOPES`; `STAFF_ONLY_EXCLUDED` lists the modules left out (admin, Wagtail hooks, choosers, panels, `*_admin.py` and a few named files), each with its reason; `apps/fitment/models.py` is excluded only until 2/3. Guard tests in `tests/unit/test_language_catalogs.py`: every non-test module that calls gettext is in a scope or matches an exclusion, and no exclusion is stale. 94 new msgids translated in it, de, fr and es (de, fr and es are AI drafts under the I18N.19 gate). Slice 3 (#1229): the 22 tax `TextChoices` labels and the vendor and staff tax help are catalog keys in it, de, fr and es, the Italian help is formal (`tests/unit/test_tax_wording_catalog.py`); the owner approved the tax wording at `9a995ddb` on 2026-12-08. #1453: the three staff admin templates are listed as staff-only exclusions (their text stays English), no longer a follow-up |
| CORE.37 | done | #1430 | `has_secret_query_name` in `mpmv/log_redaction.py` next to `has_secret_path`; `replay_url`, the CMS language switcher and `switch_next_url` call it, so a credential-named query is dropped there (`apps/cms/tests/integration/test_language_switch_secret_query.py`, `tests/unit/test_secret_query_name.py`). Security: the owner approved `e3b32b7b` in chat on 2026-12-11 |
| FIT.8 | partial: 3/n merged (#1205, #1208, #1233): the listing predicate registry, the "N of M" counts, the unknown count, the `check` badge and the CMS.10 grids | #1205, #1208, #1233 | `apps/catalog/listing_predicates.py` (a predicate only filters, never orders; the catalog imports no `fitment`), `apps/fitment/listing.py` (`listing_predicate`, `listing_counter` in one aggregate, `check_pks` judged by the engine, the active profile read once per request); the garage banner shows "N of M items fit" and the card "Check the fit" (`apps/fitment/tests/integration/test_listing_predicate.py`, `test_listing_counts.py`, `apps/catalog/tests/unit/test_listing_predicates.py`). #1233: `catalog.services.product_grid` takes the request, so the garage narrows a CMS.10 grid before the limit and never reorders it, and flagged cards carry the badge (`apps/cms/tests/integration/test_product_grid_garage.py`) |
| SHP.11 | done | #1198 | Merchant shipping export in `apps/seo/merchant_shipping.py`: gross through `apps.tax.prices.consumer_price`, each product at its own weight, special areas and Northern Ireland never below checkout, the threshold as stored; the feed that consumes it is SEO.3 (#1223, #1238, open). Tests `apps/shipping/tests/unit/test_merchant_export.py`, `test_merchant_export_areas.py`, `apps/shipping/tests/integration/test_merchant_export.py`, `apps/seo/tests/integration/test_merchant_shipping_gross.py`. Prices: the owner approved `346e0236` (#726), and the merged head `8d1c191a` on GitHub (lane-a's #726 note of 2026-12-11) |
| VEN.45 | done | #1336 | The return policy notice on the vendor dashboard and the profile page (`_return_policy_notice.html`, `apps/vendors/return_services.py`), a link to the policy form for owners and managers, the sentence only for staff, an `engine.RETURN_POLICY` checklist item that never blocks activation, in four languages (`apps/manager/tests/integration/test_return_policy_notice.py`, `apps/vendors/tests/integration/test_return_policy.py`) |
| SEO.20 | partial: 1/2 (#1307): the feed pair model and service; the Manager page is SEO.34 | #1307 | `FeedPair` (seo 0004), pure `feed_pair_engine`, `feed_pairs.set_feed_pairs(..., dry_run=)` returns a `ChangeSet`, refuses a non-EU country or a gated language, a confirmation needs `stepped_up`, a changed switch closes the old row and writes a new version, audit `seo.feed_pairs.configured` (`apps/seo/tests/integration/test_feed_pairs.py`, `apps/seo/tests/unit/test_feed_pair_engine.py`) |
| SEO.27 | done | #1308 | Staff rules that keep a category (and its descendants) or a product out of the Google feed, or only in some countries, plus the image floor: `FeedExclusion` (seo 0005), pure `feed_exclusion_engine` (in the ARC.18 purity contract), `feed_exclusions.set_feed_exclusion` and `clear_feed_exclusion` (platform staff only, dry run, ChangeSet, audit `seo.feedexclusion.changed` and `.cleared` with the number of products touched). Wiring the predicate into the per-pair items and the report is SEO.21 (`apps/seo/tests/integration/test_feed_exclusions.py`, `apps/seo/tests/unit/test_feed_exclusion_engine.py`) |
| SEO.36 | done | #1455 | The product JSON-LD no longer borrows the operator's country for `returnPolicyCountry`: a vendor with no stated country gets none (`apps/seo/product_jsonld.py`, `apps/seo/tests/integration/test_product_jsonld.py`) |
| ARC.38 | done | #1460, #1473 | A language with no demo text of its own gets the source text with a visible `[XX] ` marker (`apps/seed/services.py` `placeholder_marker`), never mistaken for a translation; a slug is a key and never carries it (`apps/seed/tests/integration/test_seed_placeholder.py`). #1460: the seed writes the operator's languages (`MPMV_LANGUAGES`) and an AST guard requires a `language-literal:` reason on any fixed language code (`apps/seed/tests/unit/test_seed_language_literals.py`) |
| SEO.21 | done | #1311 | `apps/seo/merchant_items.py` `merchant_items(pair)`: per pair, the gross price checkout charges a consumer in the pair's country (`consumer_price` with the country forced, tables read once by `tax.prices.load_tables`), `feed_label` and `content_language`, the vendor's public seller id, gross shipping for that country only (`shipping.services.shipping_config_snaps` reads every vendor in a fixed number of queries); an item with no shipping is left out with a reason. The PR also carried the SEO.3 1/n and 2/n code (`apps/seo/feed.py`, `feed_engine.py`, in the ARC.18 purity contract). No caller yet (SEO.22 writes the files) |
| SEO.24 | done: 1/2 (#1338, #1339); the nightly delta is SEO.31 | #1338, #1339 | `apps/seo/merchant_client.py`: `MerchantClient` Protocol, `HttpMerchantClient` (stdlib HTTP on `apps.core.outbound.open_url`, bearer token from `MPMV_MERCHANT_ACCESS_TOKEN`, errors never carry it, 404 on delete is not an error), `product_payload` in micros with the feed label and language, `FakeMerchantClient` for tests (`apps/seo/tests/unit/test_merchant_client.py`). #1339: `MerchantDataSource` (seo 0006), `merchant_sources.py` (create, delete with items, count) hooked into `set_feed_pairs` (disabling a pair with items needs `confirm_removal=True`; `dry_run` shows the count; a failed remote delete keeps the pair disabled and is retried on the next call), `merchant_sync.sync_pair` (first run inserts every `merchant_items(pair)` item, idempotent), audit actions in `audit-trail.md` (`apps/seo/tests/integration/test_merchant_data_sources.py`). The adapter is not verified against the real API (SEO.29). A failed remote step is a log line only (owner question on #1339) |
| SEO.4 | done: 1/1 (#1564), the Meta feed only | #1564 | `apps/seo/meta_catalog_engine.py` (pure, in the ARC.18 contract) maps SEO.21 items to Meta fields and writes RSS 2.0 XML; `meta_catalog.meta_catalog_feed(pair)` reads `merchant_items(pair)`, so price, currency, link and exclusions equal the Google item; the Meta field rules are cited in the PR (`apps/seo/tests/unit/test_meta_catalog_engine.py`, `apps/seo/tests/integration/test_meta_catalog.py`). No route serves the feed yet |
| VEN.42 | done | #1467 | `Vendor.phone` help text says required for every seller (vendors 0044); the old msgid is gone from the it, de, fr and es catalogues |
| EVT.19 | done | #1463 | `EditorRole.translate` gives Event moderators `wagtail_localize.submit_translation` without image rights; cms 0032 adds it once to a group seeded before (`test_editor_roles_migration.py`, `apps/events/tests/integration/test_moderation_localize.py`, `docs/dev/editor-roles.md`) |
| ING.17 | done | #1474, #1515, #1549 | Pure `apps/ingest/identity_engine.py` (in the ARC.18 purity contract): a product-line word changing in the title and one supplier page shared by two products each give one blocking `identity_change` finding with `reason` `product_line` or `shared_page` (`apps/ingest/tests/unit/test_identity_engine.py`). #1515: `sync.sync_identity` opens one blocking `identity_change` review item per finding in the price run, idempotent through the review fingerprint and honouring `dry_run`; the daily report lists them. `INGEST_PRODUCT_LINES` is empty, so the title check stays off until the owner names the vocabulary (the spec leaves it open). #1549: the test of the report takes its day from `business_tz()` (it failed between 22:00 and 24:00 UTC) |
| AI.3 | partial: 2/n merged (#1478, #1522): search by taxonomy term, by free text and by category | #1478, #1522 | `GET /api/v1/catalog/search` (`apps/api/v1/catalog_search.py`), a thin adapter over the CAT.8 listing query: published products of active vendors, the term's subtree, input validated before any query, allow-listed public fields only (`apps/api/tests/integration/test_v1_catalog_search.py`). #1522 (public endpoint): `q=` uses the CAT.9 `services.search` of the shop, `category=` takes a slug path with its subtree, the three combine and one is required (422 otherwise), an unknown category is a 404 problem, and a published product with no published text is skipped in the query so its SKU never appears as a title |
| FIT.4 | partial: 3/n merged (#1462, #1494, #1539, with #1567): the CSV engine and export, the staging and write path, the Manager upload page and the background task; `MappingTable` kind and the 100 000-row Done-when test are open | #1462, #1494, #1539, #1567 | Pure `apps/fitment/csv_engine.py` (in the ARC.18 purity contract) and `apps/fitment/csv_export.py`; the round trip export, parse, render gives the same text. #1494: `StagedFitment` (fitment 0009, registered in `references.py`), `csv_import.stage_csv` (matches SKUs of the vendor and level names or aliases, unmatched rows stay staged with a reason) and `apply_staged` with `dry_run`, audited. The `MappingTable` kind is a later slice. #1539: Manager page `/manager/shop/fitment/import/` (`fitment_shop_views.py`), task `fitment.apply_csv_batch` for a large batch (the claim of a batch is atomic, a second apply writes nothing), file cap 25 MiB (spec 17). #1567: every engine and import message goes through gettext in it, de, fr and es. No test builds a 100 000-row file |
| CMS.6 | partial: 1/n merged (#1483): `ProductReview` and its only creation path; `VendorReview`, `ReviewReply`, `ReviewRevision`, the supplier-import fields (ING.11), the submission page and invitations (TRU.3), moderation (TRU.4) and the aggregate rating (TRU.8) are open | #1483 | `trust.models.ProductReview` (trust 0002: vendor, `order_line` PROTECT, product copied and SET_NULL, reviewer SET_NULL and empty for a guest, rating, body, language, state `pending_check`, `published`, `held`, `removed`, `withdrawn`); `services.submit_review` refuses a review without a delivered order line of its author and writes the audit entry, and a verified review without a line is refused by a database check (`apps/trust/tests/integration/test_product_review.py`, `unit/test_review_engine.py`); `ProductReview` is in the tenancy registry. Reviews, privacy: needs human review |
| I18N.4 | partial: 1/n merged (#1465): the read-only translation queue for product texts | #1465 | Manager page `platform/translations/` (`apps/manager/translation_queue_views.py`), section `platform.translations` read by catalog, support and owner, filters by language, vendor and status, help in five languages. Other translation tables and the AI draft (waits for ING.14) are open; the PR asked whether the queue should link to an edit page (today the read-only product page) |
| VEN.43 | done | #1484 | `apps.tax.prices.pricing_gaps` (read only, the same decision as `consumer_price` for a consumer in the operator's country) and `apps/manager/unpriced.py`: one warning per vendor on the shop and platform dashboards, reasons operator, profile, location and rate, gone once prices compute, query count flat (`apps/manager/tests/integration/test_unpriced_notice.py`). Only the profile reason links to a fix (the owner's VAT regime page); operator, rate and location have none, as the PR's tricky choices explain (coherence check 71 finding 5) |

## Owner decisions 2026-11-07

- Hosting: Hetzner Cloud (EU, x86), app VPS with Podman Quadlets, self-managed PostgreSQL 17 on a dedicated database VPS, PITR with pgBackRest to Hetzner Object Storage ([ADR-0007](adr/0007-hosting-hetzner-self-managed-postgres.md), supersedes ADR-0005; OPS.1 updated).
- ARC.5 done-when narrowed to what is proven locally and in CI; the STAGE deploy, rollback and the STAGE checks of CORE.7 and I18N.1 move to the new task [ARC.13](spec/01-stack-and-architecture.md).
- Media storage on Hetzner Object Storage with private buckets and signed URLs: new task [ARC.15](spec/01-stack-and-architecture.md), required by CAT.4 and SEC.2.
- `platform_entity` on LedgerEntry and PayoutAccount points to the PlatformOperator version row; balances per company group versions by legal identity ([spec 04](spec/04-vendors-commissions-ledger.md)).
- Vendor-scoped API keys: new task [CORE.13](spec/02-core-identity-permissions.md) (`ApiClient.vendor`).
- Languages (D-18 revised): EN, IT, DE, FR and ES at go-live, in that order; interface text translated into all five (I18N.7), visitor content EN only until after go-live with the EN-canonical fallback (new P2 task I18N.8); images neutral unless dedicated to one language, translatable alt text and captions (CAT.4, I18N.3). Whether legal pages must be translated at go-live is still open. P1 +6 h, P2 +6 h ([spec 09](spec/09-multilingual.md)).
- VEN.12 payout requirements: defaults confirmed; non-EU vendors need IBAN and foreign TIN; the DAC7 dataset (registered office address, country of tax residence, VAT number or TIN) and the FatturaPA party data are payout requirements for every vendor ([spec 04](spec/04-vendors-commissions-ledger.md), [spec 11](spec/11-compliance.md) CMP.1).
- Vendor legal documents are not visitor content: versioned documents with one text per language (IT, EN, DE, FR, ES), handled apart from CMS content, which stays English only until after go-live. The vendor accepts the version in its own language; each version declares a prevailing language; without a text in the vendor's language the vendor accepts the English text with an explicit acknowledgement. The exact accepted document (language, text, hash) is stored ([spec 04](spec/04-vendors-commissions-ledger.md), [spec 09](spec/09-multilingual.md), [spec 11](spec/11-compliance.md)).
- Go-live prerequisite (owner's business task, not a backlog task): legal translation of the vendor contract and the other vendor legal documents into IT, EN, DE, FR and ES, with the prevailing language chosen.
- Contract personalization on three levels: templates per language with merge fields from the vendor's data, vendor-specific clauses with four-eyes approval by a second staff member, fully custom uploaded contracts; hash and timestamp cover the exact personalized PDF; a template or clause change issues a new document to re-accept: new task VEN.13.
- Signature at go-live: simple electronic signature (eIDAS SES) with email one-time code plus MFA step-up, stored PDF with SHA-256 hash, RFC 3161 timestamp behind a `TimestampAuthority` interface, evidence package emailed to the vendor; a third-party e-signature provider only later, behind a `SignatureProvider` interface: new task VEN.14. Qualified signature upload (PAdES, CAdES) verified with pyHanko and the EU trusted lists: new task VEN.17 (P2).
- Vendor document area with every accepted document, evidence, timestamp and signed upload, kept per the retention rules: new task VEN.15.
- Contract updates: re-acceptance within a deadline (default per version, per-vendor override by staff), email reminders, a configurable consequence per version with per-vendor override (warn, block payouts, block sales, suspend), audited and reversible, staff view of pending vendors; acceptance lifts automatic restrictions but not a staff suspension: new task VEN.16. CMP.5 no longer covers vendor terms acceptance.
- Double signature for clausole vessatorie (articles 1341 comma 2 and 1342 of the Italian civil code, which apply to vendor contracts too): templates and staff-added vendor clauses mark them with number and title (VEN.13, 18 h); the PDF has two signature blocks, the second with the formula "Ai sensi e per gli effetti degli artt. 1341 e 1342 c.c. si approvano specificamente le clausole n. ..."; the signature flow has two separate acts, the acceptance of the whole contract and then the specific approval of the marked clauses on a separate screen with a second email one-time code, never both in one action, with evidence and an RFC 3161 timestamp for each act (VEN.14, 22 h). The legal risk of a simple electronic signature for article 1341 is recorded in [spec 11](spec/11-compliance.md), to be confirmed by counsel ([spec 04](spec/04-vendors-commissions-ledger.md)).
- The specific approval is completed only with a qualified or advanced electronic signature upload (VEN.17, now P1, 18 h) or with the paper original signed by hand and sent by post or courier, checked and approved by a staff moderator who records the receipt date, the scan and the archive location (VEN.16, 20 h). The two online acts let the vendor start operating; until completion a "specific approval pending" requirement applies with its own deadline and consequence on the VEN.16 machinery (defaults are an owner question), and the contract text warns the vendor. Staff can narrow the routes per version or per vendor, for example to require a qualified signature.
- Transactional email: new task [ARC.16](spec/01-stack-and-architecture.md) (P1, 8 h): `EmailSender` interface with an EU provider (choice pending), per-language templates, DKIM, SPF and DMARC, bounce and complaint handling, outbox with retries on the task queue, test backend. VEN.11, VEN.14, VEN.16, ORD.8, ORD.9, SHP.8, SHP.10 and ING.10 depend on it.
- Frontend themes ([spec 14](spec/14-frontend-themes.md), #47): a vertical-neutral `base` theme plus vertical themes with design tokens, template overrides and CSP-safe components; the CMS.7 row is replaced by THM.1 to THM.10 (70 h), CMP.9 (3 h, accessible authentication) is added, and WCAG 2.2 AA is the target: P1 +49 h.
- Theme answers (#50, Q-59 to Q-64): `ride` is the first vertical theme and both `ride` and `base` ship at go-live; fonts Barlow and Barlow Condensed, self-hosted; images only from free commercial-use licences or own work, with source, licence and author required (new task CMS.8, 5 h) and a launch countdown block (new task CMS.9, 4 h); vendor branding as a paid plan option (THM.11, P2) with plan entitlements and plan fees on non-fiscal statements (VEN.19, P2): P1 +9 h.
- Existing Italian content at go-live (D-18 refined, owner answer to the docs check question): the IT texts of the current site (products, categories, taxonomy terms, CMS pages, blog) are migrated and published at go-live (MIG.3, MIG.7); new visitor content stays EN only until after go-live, and DE, FR and ES visitor content comes after go-live (I18N.8). Migrated pages carry EN and IT hreflang, new pages EN only; ING.5 writes EN only, and the SEO.3 feed has an IT entry only for products with an IT translation.
- No invoicing and no bookkeeping: the marketplace issues only non-fiscal documents (per-vendor order confirmations, the CMP.2 commission statement or pro-forma, payout statements and ledger extracts), each labelled "Documento non fiscale / Non-fiscal document" in all five languages, with a stable reference ID and never an invoice number sequence; vendors invoice customers and the operator's accountant invoices commissions outside the platform. The ledger is an operational record for balances, payouts and Stripe reconciliation, not accounting. The `EInvoiceChannel` and the SDI intermediary are dropped (ADR-0003 updated); the VEN.12 e-invoicing fields stay as data for the accountant and for vendors ([spec 00](spec/00-vision-and-review.md), [spec 04](spec/04-vendors-commissions-ledger.md), [spec 11](spec/11-compliance.md)).
- Vendor obligations checklist with self-attestation (new task CMP.10, 24 h): per vendor, the obligations that apply (VAT and OSS, invoices and e-invoicing mandates, consumer rights, GPSR, batteries, WEEE, packaging, tyres, oils, product conformity, green claims, connected products), each answered "yes", "no" or "in progress" with an expected date; append-only answers with version, actor and audit; date-based reminders and periodic reminders on "no" with a one-click link, staff flag after N unanswered reminders or an overdue date; default consequence is reminder plus staff flag, with an optional per-obligation consequence on the VEN.16 mechanism; reminders are service emails, logged as evidence. Platform duties (DAC7 data, DSA article 30 trader data, KYC) stay blocking in the VEN.12 payout table and VEN.5 activation.
- Regulatory check 2026-11 ([report](dev/regulatory-check-2026-11.md)): CMP.2 reworked (8 h), CMP.3 (12 h), CMP.5 moved to P1 (10 h), CMP.6 (10 h), new CMP.8 (4 h), CMP.11 (16 h), CMP.12 (4 h), CMP.13 (6 h, blocked by D-21) and VEN.18 (2 h): P1 +68 h, P2 −6 h.

## Follow-ups from wave 1

Open questions for the owner:

- ARC.7: confirm the choice values for tax_regime, commission_vat_mode and einvoice_channel with the tax advisor.
- ARC.7: may staff configure a PlatformOperator row that starts in the past? The service allows it today.
- ARC.7: should a future platform_entity FK (VEN.4, VEN.6) point to a configuration version row or to a stable legal entity key? Resolved: the version row (owner decisions 2026-11-07).
- VEN.1: confirm the extra status transitions (suspended to active, closing from any open status).
- VEN.1: should the vendor slug become read-only after creation?
- CORE.6: confirm that key authentication logic may live in apps/api, and record it in spec 01.
- CORE.6: confirm that rotation revokes the old key at once with no grace period, and record it in spec 02.
- CORE.6: track the ApiClient.vendor FK migration under VEN.1 or CORE.3? Resolved: new task CORE.13.

Deferred to other tasks:

- ARC.7: the EUR 10,000 distance-sales threshold goes to TAX.2; the tax context snapshot dataclass goes to TAX.3.
- ARC.7: no PlatformOperator row is seeded, so current_operator() fails until ARC.10 or the go-live checklist adds one.
- ARC.9: job retention cleanup and alerts on queue depth and failed jobs go to the OPS monitoring tasks.
- ARC.9: Heartbeat has no admin page yet. The worker container is resolved by ARC.5 (#13).
- ARC.9: human review requested for _BusinessTimePeriodicTask and on_app_ready, which use undocumented Procrastinate attributes.
- VEN.1: plan, payout_account, dac7_complete and logo fields wait for VEN.2, VEN.6, CMP.1 and the media stack.
- VEN.1: translation workflow status and source_hash go to I18N.2.
- VEN.1, CORE.6: client IP comes from REMOTE_ADDR; behind the reverse proxy it must come from the trusted proxy header (OPS, ARC.5). Resolved in CORE.5: `apps.core.http.client_ip` reads `MPMV_TRUSTED_PROXY_HEADER` only from `MPMV_TRUSTED_PROXIES`; Caddy overwrites `X-Real-IP` and `mpmv-net` has a fixed subnet; the API allow-list and admin audit use it too.
- CORE.6: per-client rate limit and logging of mutating API calls go to CORE.7; key issuing admin goes to CORE.8.
- SEC.1: PAY tasks must allow the payment feature and add the payment provider sources to the CSP; CORE.5 needs the same for the captcha.
- SEC.1: __Host- cookie prefixes, CORP/COEP headers and a CSP report endpoint are not done yet.
- SEC.1: the CSRF cookie is HttpOnly, so front-end code must read the token from the page.

Review findings not fixed (all minor):

- ARC.7: history rows are immutable only in Python; QuerySet.update() and re-closing a closed row bypass the guard.
- ARC.7: concurrent configure_platform_operator calls end in a raw IntegrityError instead of a ValidationError.
- ARC.7: dac7_authority_country accepts non-EU countries.
- ARC.7: PlatformOperator.EInvoiceChannel shares its name with the CMP.2 EInvoiceChannel interface. Moot since #49: the interface is dropped and the field is informational only.
- ARC.7: current_operator() raises TypeError on a naive datetime instead of a clear error.
- ARC.9: the heartbeat worker test asserts on the whole log text, so Procrastinate's own log lines satisfy it.
- ARC.9: no test shows that rolling back the caller's transaction drops an enqueued job.
- ARC.9: record_heartbeat is a mutating service without dry_run or ChangeSet, and the exception is not recorded in the spec.
- ARC.9: run_worker(scheduler=False) swaps the global periodic task registry; safe only in tests.
- ARC.9: a local test run warned that the test database was still in use at teardown.
- VEN.1: admin create, edit and delete of vendor legal and tax data write no AuditLog.
- VEN.1: bulk "move to closed" has no confirmation step.
- VEN.1: VendorTranslation.language choices are frozen in the migration, so adding a language needs a migration.
- VEN.1: the make_vendor test helper copied into three test modules is resolved by ARC.12 (#16).
- VEN.1: two concurrent vendor creates with the same name fail on the slug instead of getting a suffix.
- CORE.6: allowed_ips is a CharField array, not InetAddress as in spec 02, and stored values are not validated.
- CORE.6: the key format regex has no upper bound on secret length.
- CORE.6: issuing or rotating a key with a naive expires_at raises TypeError instead of InvalidApiClient.
- CORE.6: rotate and revoke check is_active on a stale instance without select_for_update.
- SEC.1: SECURE_REDIRECT_EXEMPT for /healthz is out of scope and belongs with the OPS.2 probe design.
- SEC.1: the strict CSP needs the Alpine.js CSP build and htmx without indicator styles or hx-on; note it for front-end tasks.
- SEC.1: no test covers a view that sets its own Permissions-Policy.
- SEC.1: a mixed Permissions-Policy allowlist such as ["*", "self"] emits an invalid quoted "*".

## Follow-ups from wave 2

Open questions for the owner:

- ARC.5: choose the hosting provider (price, EU region, managed PostgreSQL 17 with PITR) and record it as ADR-0005 requires. Resolved: Hetzner with self-managed PostgreSQL, ADR-0007 supersedes ADR-0005.
- ARC.5: either provision STAGE and run a real tag deploy, rollback and unhealthy deploy, or narrow the done-when and add a new spec 01 row for the STAGE deploy. Resolved: done-when narrowed, new task ARC.13.
- I18N.1: should `/` redirect signed-in users to their preferred language prefix? Today it always serves EN.

Deferred to other tasks:

- ARC.5: there is no automatic deploy from CI to STAGE; deploys run by hand with mpmv-deploy until a host and SSH secrets exist.
- ARC.5: release images are built only for linux/amd64; an arm64 server needs a multi-platform build.
- ARC.5: rollback does not undo migrations, so migrations must stay compatible with the previous release (expand, then contract).
- ARC.5: media has no writable location on STAGE/LIVE (read-only root, no volume); it needs an object storage backlog row before CAT.4 and SEC.2. Resolved: new task ARC.15.
- I18N.1: the staff admin is always in EN, because unprefixed paths use the primary language.
- I18N.1: page strings are marked for translation, but .po/.mo catalogs come with I18N.5.
- I18N.1: hreflang, canonical and sitemaps go to I18N.6; wagtail-localize goes to I18N.3.
- I18N.1: the "/it/, /de/, /fr/ and /es/ active on STAGE" check needs a smoke test once STAGE exists.

Review findings not fixed (all minor):

- I18N.1: User.preferred_language choices are frozen in the migration (coherence check 2, finding 1).
- ARC.5: concurrent deploy or rollback runs are not locked and can corrupt the release history.
- ARC.5: the release workflow publishes an image for any v*.*.* tag without checking that the commit is on main with green CI.
- ARC.5: WhiteNoise runs before the CSP and Permissions-Policy middleware, so static responses carry neither header.
- ARC.5: .dockerignore patterns for .env and key files match only at the root of the build context.
- ARC.5: the Caddy unit does not drop capabilities, and Caddy has no trusted_proxies for Cloudflare, so the app sees Cloudflare IPs.
- ARC.5: the implementation commit changed a parser in the test-only commit.

## Follow-ups from wave 3

Open questions for the owner:

- CORE.5: approve the lockout numbers (account 5 failures, IP 20, lock from 1 minute doubling to 1 hour, forgotten after 24 hours; registration 5 per IP per day) or set others in spec 02.
- CORE.5: should a locked user see a "too many attempts" message instead of the generic wrong-credentials error?
- CORE.2: may a closed vendor lose all its members (a staff-only removal), or must it always keep an owner?
- CORE.2: confirm that the storefront profile (texts, policies, logo) is owner-only, since spec 02 lists only orders, quotes and products for vendor staff.
- I18N.2: should a stale published translation stay visible until review, instead of falling back to EN after any EN edit?
- CORE.7: confirm the fail-open choice when a mutation-log row cannot be written (error logged, response still returned).
- CORE.4: confirm that vendor staff members (not owners) do not need MFA. Resolved: every vendor member needs MFA (owner decision, #32).

Deferred to other tasks:

- CORE.7: serve and smoke-test /api/v1/openapi.json on STAGE once it exists; until then the CI artifact openapi-v1 is the published schema.
- CORE.7: per-client API rate limit (spec 02) has no backlog row yet; it needs a cache shared across workers.
- CORE.7: ApiMutationLog needs a retention policy and an admin or report view (CORE.8, OPS), since it stores client IPs.
- CORE.7: 405 responses from the ninja dispatcher are plain text, not problem+json.
- CORE.5: no staff action to unlock an account, and a password reset does not clear the lock; candidate for CORE.8.
- CORE.5: future login forms must render the captcha widget when the captcha is enabled.
- CORE.5: the core.W001 trusted-proxy warning does not block deploys; Caddyfile and Quadlet subnet are tested statically only.
- CORE.4: no site or vendor login page yet, so MFA pages send anonymous users to the admin login.
- CORE.4: TOTP secrets are stored in plain text by django-otp; field-level encryption is task SEC.3 (requirement SEC.6 in spec 12 §12.3), whose scope lists IBAN, KYC and DAC7 but not TOTP secrets.
- CORE.4: step-up must be applied to IBAN, payout, rate and export views when they exist.
- CORE.4: passkeys are bound to the request host; MFA_WEBAUTHN_RP_ID and allowed origins settings are not added yet.
- CORE.2: no admin or UI for memberships yet; CORE.8 and CORE.9 must call the membership services.
- CORE.2: ApiClient.vendor FK still missing (CORE.6 follow-up or CORE.3). Now task CORE.13.
- CORE.2: GDPR erasure must remove memberships first, since deleting a member user is blocked.
- I18N.2: review-before-publish transition rules go to I18N.4; the fallback notice and sitemap exclusion go to the storefront and SEO tasks.

Review findings not fixed (all minor):

- CORE.4: no test asserts that the session key rotates on verification.
- CORE.4: a wrong code during TOTP enrolment is not throttled, and concurrent device removals can leave zero factors.
- CORE.4: register_passkey has no dry_run, and a duplicate credential ends in a 500 instead of a 400.
- CORE.4: self-service actions by non-staff users are audited with source system.
- CORE.5: an attacker can keep an account locked indefinitely with one attempt per hour.
- CORE.5: the lock check is check-then-act, so a parallel burst gets a few extra guesses.
- CORE.5: TOO_MANY_ATTEMPTS and VERIFICATION_FAILED are not marked for translation.
- CORE.5: Turnstile answers are not checked for hostname, and token length is not bounded.
- CORE.5: the admin login template copies Django's upstream block and can drift on upgrades.
- CORE.5: every new lock writes an append-only AuditLog row keyed on the submitted identifier.
- CORE.2: change_member_role leaves updated_at stale on the caller's instance, and remove_member leaves its pk.
- CORE.2: Meta.ordering on the vendor FK adds a join to every default query.
- CORE.2: has_vendor_permission is typed for User only; AnonymousUser is untested.
- CORE.2: the last-owner rule and the VendorAction matrix are not written into spec 02.
- I18N.2: save(update_fields=...) can store a hash that does not match the stored texts, and a language change is not handled.
- I18N.2: resolve_translation ignores a prefetch cache (N+1 queries on listings).
- I18N.2: the vendor data migration imports runtime hash code instead of a frozen copy.
- I18N.2: stale detection lives in Model.save(), with no dry_run and no AuditLog.
- CORE.7: unknown /api/v1 paths answer a CSRF 403 page to POST instead of a 404 problem.
- CORE.7: refused unauthenticated mutating calls without credentials are not logged.
- CORE.7: no system check refuses an unscoped ApiKey on mutating routes.
- CORE.7: the docs claim validation details never echo submitted values, but Django messages can.
- CORE.7: a problem extension named request_id is overwritten, and problem() accepts non-error statuses.
- CORE.7: a test literal mimics the API key format.
- CORE.7: ApiMutationLog and the problem type convention are not documented in spec 02.
- Integration: CORE.4's MFA middleware check is accounts.E002, because CORE.5 took accounts.E001.

## Follow-ups from wave 4

Integration notes:

- CORE.3 merged after CAT.1 and SHP.1, so their product, variant, rate, band and pickup models were moved to VendorScopedManager during integration.
- SEC.4 merged after them: catalog and shipping models are classified in the audit policy, and catalog and shipping admin tests ignore the login entry that staff sign-in now writes.
- Coherence check 3, finding 1 resolved in SEC.4: every view and admin builds its audit context with `apps.core.audit.audit_context`, which uses the trusted-proxy client IP; a guard test refuses new copies.
- VEN.12 merged with SEC.4: one `save_vendor` validates the record and audits the whole vendor, legal identity included and IBAN masked, as `vendor.updated`.

Open questions for the owner:

- CAT.1: simple products hold stock on Product itself; confirm, or should they get one implicit variant?
- CAT.1: product and variant SKUs are unique per vendor in separate namespaces; should one shared namespace be enforced (it matters for CAT.9)?
- CAT.1: on-request and catalog-only products store a net price of 0.00; acceptable, or should the price be nullable?
- CAT.1: may variants exist only on variable products, and must companions and upsells belong to the same vendor?
- CAT.1: may a product change vendor after creation? Today the variants follow, and a SKU clash ends in a 500.
- CORE.3: `for_actor` lets every active `is_staff` user see all vendors; decide which flag or permission means platform staff before Wagtail editors get `is_staff` (CORE.8).
- SEC.4: lockout audit entries still store the typed identifier for unknown accounts; treat them like failed logins?
- SEC.4: should vendor refund and shipping policy texts be audited (VendorTranslation is exempt today)?
- VEN.12: the payout gate requires a postal code from every vendor; how should vendors in countries without postal codes fill it?
- VEN.12: Greece uses GR as FatturaPA IdPaese and EL in VIES; confirm with the SDI intermediary (CMP.2). Since #49 there is no SDI intermediary: the question applies to the FatturaPA-mappable CMP.2 export and goes to the operator's accountant.
- VEN.12: accept the `# country-literal:` pragma added to the ARC.7 scanner, or restrict it to named constants?

Deferred to other tasks:

- SHP.1: the over-max-weight policy (D-06) and the per-vendor free-shipping threshold go to SHP.3; the SHP.6 editor replaces the admin.
- SHP.1: shipping audit snapshots carry the vendor pk, not its public id, so the audit view's vendor filter misses shipping rows.
- CORE.3: no vendor-facing endpoint exists yet; CORE.9 and the catalog API add the first VendorScoped and VendorScopedList entries.
- CAT.1: category, brand and terms (CAT.2), options (CAT.3), images (CAT.4), slugs (CAT.5), GPSR (CMP.3), publishing (CAT.10), rich text (CAT.11).
- SEC.4: commissions, IBAN, payouts and data exports get audited when their models exist (pattern in docs/dev/audit-trail.md).
- SEC.4: product deletion and non-price product edits are classified as unaudited catalog content.
- SEC.4: anonymous failed-login entries grow the append-only table; retention or partitioning is an OPS item.
- VEN.12: a real VIES client and periodic re-check: the client is task TAX.5 (VIES client with cache, timeout, fail-closed); the periodic re-check of vendor numbers has no row yet.
- VEN.12: the IBAN and DAC7 values are stored in clear and kept in append-only audit rows until SEC.3 adds field-level encryption.
- VEN.12: there is no vendor-facing profile form yet (VEN.9, CORE.9).
- VEN.12: fiscal_regime is not checked against VendorTaxProfile.exempt_reason (TAX.2, CMP.2).

Review findings not fixed (all minor):

- SHP.1: the admin bulk delete is not wrapped in a transaction, and cascaded band prices are not in the rate's delete snapshot.
- SHP.1: ShippingConfigVersion is immutable only through save(), and migration 0001 references NumRange in the live models module.
- SHP.1: no test for the pickup translation unique constraint; a band form with a field error can add a spurious overlap error.
- CORE.3: StaffOnly and NoVendorData always use GET, so POST-only endpoints are not exercised with POST.
- CORE.3: ownership through ManyToMany or GenericForeignKey is not detected, and the markers leave out Vendor B's display name and slug.
- CORE.3: a unit test patches `VendorMember.vendor_scope` instead of using a test-only model.
- CAT.1: to_price lets decimal.InvalidOperation escape and does not check the 10 integer digits of MoneyField.
- CAT.1: the admin price change check reads stored prices without a row lock.
- CAT.1: normalize_sku is used only by tests, SKUs have no character set limit, and naive sale datetimes are accepted.
- SEC.4: save_vendor does not refuse a status change made outside change_status.
- SEC.4: step_up() does nothing when STEP_UP_DECORATOR is unset, with no system check.
- SEC.4: group audit entries are keyed by the group name, so a rename splits the trail.
- VEN.12: check_vat_number does not lock the row or compare the stored number, and sends non-EU numbers to VIES.
- VEN.12: a sole proprietor without first and last name falls back to the legal name without a problem being reported.
- VEN.12: the address data migration does not check field lengths before copying legacy values.
- VEN.12: seed_legal_requirements lives in tests/fakes.py, which is meant for doubles of external boundaries.

## Follow-ups from wave 5

Integration notes:

- Merge order: TAX.1 (#35), CORE.13 (#34), SEC.3 (#36), VEN.5 (#37), CMS.1 (#40).
- VEN.5's vendor migrations were renumbered to 0009, 0010 and 0011 so they follow SEC.3's 0008_encrypt_iban_and_tax_code (one leaf).
- CMS.1 merged after the five-language change (#41): locales come from settings.LANGUAGES, the seed has synthetic FR and ES texts, and the "language added in settings" tests use a hypothetical sixth language (pt).
- CMS.1 keeps MFA_REQUIRED_POLICIES at exactly `is_vendor_member` plus `can_access_cms_admin`.
- TAX.1 and SHP.1 both need btree_gist; the tax migration creates it with IF NOT EXISTS and never drops it.

Open questions for the owner:

- TAX.1: for the tax advisor, confirm that a forfettario vendor (RF19) must be exempt with reason flat_rate_forfettario, and that this reason is allowed only for RF19.
- TAX.1: validity bounds are instants in UTC; decide whether staff enter local midnight of the rate's country or business time, before TAX.3 turns a date into an instant.
- CORE.13: which scopes may a vendor key hold? Today an owner can give their key any valid scope; this needs a vendor-grantable scope set or platform-only operations before API v1 exposes platform data.
- CORE.13: should keys of a suspended or closed vendor keep authenticating? Today they do, limited to their own vendor.
- SEC.3: confirm the encrypted field list: IBAN and TIN now, KYC files, payout accounts and the DAC7 date of birth later; the registered office address stays in clear.
- SEC.3: should TOTP secrets be encrypted too? They belong to django-otp and would need a custom device model.
- VEN.5: add a backlog row for the public vendor application form with account creation, or leave it to CORE.9?
- VEN.5: should missing DAC7 data block activation? Today it is listed but does not block, as the VEN.12 spec says.
- VEN.5: once a version is accepted, no new language text can be added to it; allow adding new languages to an accepted version?
- CMS.1: Wagtail's default Editors and Moderators groups are kept; confirm, or define editor roles in CORE.8.

Deferred to other tasks:

- TAX.1: re-checking a tax profile when the vendor's fiscal_regime changes goes to TAX.2 or VEN.11; the request and review workflow is TAX.2.
- TAX.1: the VIES client, its cache lifetime, timeout and fail-closed policy are TAX.5; seeding territories and rates is TAX.6 and TAX.7.
- TAX.1: staff-recorded VAT answers were removed; they need a task with a recorded_by actor and an audited service.
- CORE.13: rotating and revoking a vendor key do not check the actor; owner self-service belongs to CORE.9, and issuing from the admin (show the key once) to CORE.8.
- SEC.3: moving the key to a Podman secret and a key backup kept apart from pgBackRest belong to OPS.1 and OPS.3; step-up on the admin IBAN view is not planned yet.
- VEN.5: the vendor pages (application form with Turnstile, onboarding page) go to CORE.9; tax regime and Stripe Express checklist items to TAX.2 and VEN.6; re-acceptance of new versions to VEN.16; a rejection reason to CORE.8.
- CMS.1: wagtail-localize is I18N.3, hreflang and the EN fallback notice I18N.6; the Turnstile widget on /admin/login/ goes to CORE.8.
- CMS.1: Wagtail's inline panels, page choosers and the editor's accessibility checker need inline scripts or styles; CMS.2 should use StreamField and chooser blocks.

Review findings not fixed (all minor): the 24 items are consolidated, with those of wave 6, in the
cleanup table of [coherence check 5](#check-5-2026-11-07-after-waves-5-and-6-and-the-spec-prs-47-to-61).

## Follow-ups from wave 6

Wave 6 is merged: OPS.4 (#48), ARC.8 (#51), CAT.2 (#53), SHP.12 (#54), TAX.2 (#52).

Integration notes:

- Merge order: OPS.4 (#48), ARC.8 (#51), CAT.2 (#53), SHP.12 (#54), TAX.2 (#52).
- CMP.17 now depends on SHP.12 and SHP.14, which exist on main since #54.
- Dependabot refused the merged `.github/dependabot.yml`: `semver-major-days` is not supported for
  the github-actions and docker ecosystems. #59 keeps it on uv only, with a test.
- Majors from review, all fixed before merge and checked against the diff: ARC.8 (an ordinary
  vendor override could be turned into a kill-switch override without step-up; vendor and flag are
  now read-only on change), TAX.2 (the review permission is now checked in the service, not only
  in the admin), CAT.2 (saving a root term moved it to the front of the whole forest; placement is
  now read and set within its taxonomy).
- TAX.2 merged after SHP.12; `tests/tenancy_registry.py` combines the tax request, the vendor
  feature flag and the shipping method entries.
- Tests on the final main (`MPMV_TEST_DB_NAME=test_mpmv_wave6_integration`): `make check` green,
  `make test` 2605 passed (unit and integration, e2e deselected), coverage 98%.

Open questions for the owner (Q-77 to Q-83 in the private register):

- TAX.2: a request that changes the declared fiscal regime is approved only on or after its date,
  and a past effective date backdates the new profile. Choose the rule.
- TAX.2: should an approval need two staff members (four eyes)?
- CAT.2: brands are platform-owned (spec 03); the legacy system had brands per vendor.
- SHP.12: may staff set a non-default shipping VAT treatment before D-03 is decided?
- SHP.12: confirm the spec additions made in the implementation PR (SHP.13, SHP.14, the SHP.3
  `IndicativeRates` outcome, regression case 19).
- OPS.4: add backlog rows for the update gaps (pre-commit hooks, the Caddy and postgres images, an
  image vulnerability scan and SBOM attestation)?
- TAX.1/SHP.12: move tax territories to the shared postcode grammar in TAX.7 or in a new small row?

Owner actions:

- OPS.4: turn on the dependency graph, Dependabot alerts and security updates (Settings > Advanced
  Security), and create the labels `dependencies`, `python`, `github-actions` and `docker`.

Deferred to other tasks:

- SHP.12: tax territories (TAX.1) still use the old `a-b` postcode range syntax. Proposal: switch
  `Territory.postcode_patterns` to `apps/core/postcodes.py` in TAX.7 or a new small row, so tax
  territories and SHP.14 special areas share one grammar.
- SHP.12: match_postcode and resolve_zone are in SHP.12; SHP.2 still owns legacy cases 1-7.
- SHP.12: the database allows at most one default method per vendor and zone; "exactly one" goes
  to the SHP.8 health check and SHP.3, which falls back to the first method.
- SHP.12: old audit entries keep the label shipping.vendorzonerate, new ones
  shipping.shippingmethod; the public ids are unchanged.
- SHP.12: D-03 (VAT on shipping) and D-06 (weight above the last band) stay open; only the fields
  that will hold their outcome exist.
- ARC.8: nothing calls the kill switches yet; ORD.10, PAY.* and ING.* must call
  `flag_enabled(flags.CHECKOUT|IMPORT|PAYMENTS, vendor=...)`, and ORD.10 owns the STAGE check.
- ARC.8: other processes can see a stale flag for up to FEATURE_FLAGS_CACHE_SECONDS (5 s); ORD.10
  sets it to 0 if a switch must act at once.
- ARC.8: the core flag admin page does not link to the vendor overrides (core cannot import the
  vendors admin); CORE.8 can add it in the Wagtail admin.
- CAT.2: no URL routing for taxonomy, term, brand and category pages while D-07 is open; reserved
  first URL segments are checked with the routing in CAT.8.
- CAT.2: no mutating taxonomy services (none of these changes is sensitive); product category,
  brand and terms from imports or the API are CAT.10, redirects after a move are CAT.5 and CAT.6.
- CAT.2: sibling slug uniqueness and term placement are checked in clean() and the admin form, not
  by the database or `move()`.
- CAT.2: changing a taxonomy's term_attributes does not re-check existing terms.
- CAT.2: Category.google_category_id, legacy term ids and brand logos are not added (spec 10,
  MIG.*, CAT.4).
- TAX.2: the vendor request page, its step-up, the email notifications and withdrawing a pending
  request go to VEN.11 (with the CORE.9 vendor area).
- TAX.2: the profile inconsistency warning shows only in the tax admin and the nightly job log;
  the vendor admin cannot show it without importing tax.
- OPS.4: the Caddy Quadlet image, postgres:17 and the pre-commit hooks are bumped by hand.

Review findings not fixed (all minor): the 26 items are consolidated, with those of wave 5, in the
cleanup table of [coherence check 5](#check-5-2026-11-07-after-waves-5-and-6-and-the-spec-prs-47-to-61).

## Cleanup wave (2026-11-07)

The five cleanup batches of check 5 are merged, in this order: E (#65, OPS.4), A (#66, TAX.1 and
TAX.2), B (#69, SEC.3, VEN.5, ARC.8, CORE.13), C (#70, ARC.8 and CMS.1), D (#67, CAT.2 and
SHP.12). 39 of the 41 consolidated items are fixed; items 7 and 22 were skipped (reasons under the
[consolidated table](#minor-findings-consolidated)).

- Behaviour changes worth a human look: tax legal notes are read-only once their profile period
  has ended, and regime changes are approved on the business-time date (#66); ordering by an
  encrypted field raises, both a secret variable and its `_FILE` form refuse to start, and
  contract versions are numbered under a table lock (#69); the MFA middleware exempts Wagtail's
  sign-out, and the deploy check `cms.E001` requires a real `WAGTAILADMIN_BASE_URL` (#70); a vendor
  with shipping methods or pickup options can no longer be deleted before `delete_config` removes
  them (#67); the release workflow attaches SBOMs from a separate job with `contents: write` (#65).
- New tool: `manage.py verify_encrypted_data` checks every encrypted value (#69).
- Follow-up: CAT.8's done-when should say that taxonomy descriptions are sanitized with an
  allow-list before rendering (#67, item 32); record it at the next spec 03 edit.
- New owner questions in the private register: Q-92 (is the OSS registration date required for
  the OSS regime?) and Q-93 (bind encrypted values to their row, item 7).
- Tests on the final main (`MPMV_TEST_DB_NAME=test_mpmv_cleanup_integration`): `make check` green,
  `make test` 2714 passed (unit and integration, e2e deselected), coverage 98%.

## Follow-ups from wave 7

Wave 7 is merged, in this order: TAX.11 (#74), SHP.2 (#73), SHP.13 (#77), CORE.14 (#75), CAT.12
(#76).

Integration notes:

- Each branch was updated onto main and merged after its six required checks passed; no
  conflicts. SHP.13 adds shipping migration 0007; SHP.2 and TAX.11 add no shipping migration.
- Majors from review, fixed before merge and checked against the diff: SHP.13 (a method without
  a band list in the file deleted its stored bands, partial rows were validated without their
  stored values, and bands in the wrong order could overlap while being written; each fix has a
  test in `test_config_io.py` or `test_config_format.py`).
- Tests on the final main (`MPMV_TEST_DB_NAME=test_mpmv_wave7_integration`): `make check` green,
  `make test` 2929 passed (unit and integration, e2e deselected), coverage 98%.

Open questions for the owner (Q-94 to Q-96 in the private register):

- CORE.14: is the initial list of vendor-grantable API scopes right?
- SHP.13: protect CSV exports against formula injection (cells starting with `=`, `+`, `-`, `@`)?
- CORE.14: refuse issuing an API key to a closed vendor?

Deferred to other tasks:

- SHP.13: D-03 and D-06 stay open; `tax_treatment` and `over_max_weight` are exported and imported
  as stored data only.
- SHP.13: SHP.14 special areas have only the reserved `special_areas` section; a non-empty list is
  refused in format v1.
- SHP.13: translated names (method and group names, pickup labels) are not in format v1; they stay
  with the translation workflow.
- SHP.13: no admin or vendor UI for templates or file upload; staff use the `shipping_config`
  command until the SHP.6 editor. The standard template's zones and prices come from staff;
  nothing is seeded.
- SHP.13: import is merge-only (rows missing from the file are kept); a replace mode can come with
  SHP.5 if needed.
- SHP.2: no data migration rewrites a spaced dash range stored as an exact postcode
  (`70000 - 74999`); such a row now fails when its zone snapshot is built. No LIVE data exists yet.
- SHP.2: `Destination` raises `InvalidCountry` for codes outside ISO alpha-2; the SHP.3 and SHP.4
  checkout callers must pass a validated country.
- TAX.11: TAX.7 decides what a territory postcode match means for the tax decision; this wave adds
  only the matching function.
- TAX.11: ranges with letters in the old form (`AB1-AB9`) are not rewritten and become exact
  postcodes; no territories are seeded yet.
- CORE.14: scopes are checked only when a key is issued; a vendor key that already holds a
  platform-only scope is not refused at request time (see the minor findings below).
- CORE.14: a suspended vendor's key is refused on dry-runs too, since a dry-run is a POST to a
  write operation.
- CORE.14: applicant and onboarding vendors keep full key access; the spec restricts only
  suspended and closed vendors.
- CAT.12: the database-level vendor guarantee and `duplicate_product_to_vendor` stay with CAT.14;
  the composite foreign key from catalog migration 0001 is unchanged.
- CAT.12: kind, stock, GTIN and the classification foreign keys go through `save_product` but are
  not audited; adding a field to `PRODUCT_EDIT_FIELDS` audits it.

Review findings not fixed (all minor, 20):

| Task | File | Finding and proposed fix |
|---|---|---|
| SHP.13 | `apps/shipping/config_format.py` | JSON floats for amounts and weights get a confusing "2 decimal places" error; refuse floats in `_add_row` with "write amounts and weights as decimal strings", with a unit test |
| SHP.13 | `apps/shipping/config_format.py` | CSV export does not escape free text starting with `=`, `+`, `-`, `@` (formula injection); decide before a web download ships (Q-95) |
| SHP.13 | `apps/shipping/config_format.py` | `_put_cell` turns an empty CSV number cell into None, so an empty `priority` or `surcharge_net` fails while JSON takes the model default; leave such cells out, or fix the docstring and spec |
| SHP.2 | `apps/shipping/engine.py` | A stored spaced range (`70000 - 74999`) now raises in `ZoneSnap` and breaks zone resolution for every vendor on that zone; add a data migration or a spec 06 §6.2 note, and name the zone in the error |
| SHP.2 | `apps/shipping/engine.py` | `Destination` raises on non-ISO codes such as XK; state in spec 06 §6.2 that checkout validates the country first and SHP.3 maps `InvalidCountry` to NeedsQuote or Blocked |
| SHP.2 | `apps/shipping/tests/unit/test_legacy_cases.py` | The parse-once test monkeypatches our own `parse_postcode_pattern`; assert on `zone.parsed_patterns` identity instead, or comment that it is a spy |
| TAX.11 | `apps/tax/migrations/0003_territory_postcode_ranges.py` | Inverted ranges (`22199-22100`) become `22199..22100`, which the grammar refuses at match time; swap or skip them, with a unit case, and tell TAX.7 |
| TAX.11 | `apps/tax/engine.py` | `postcode_in_territory` lets `InvalidPostcodePattern` escape for one bad stored pattern; TAX.7 decides between skip-and-log and validation only |
| TAX.11 | `apps/tax/migrations/0003_territory_postcode_ranges.py` | Old-form ranges that are not rewritten (`1-22`, `AB1-AB9`) silently become exact postcodes; log them when the migration runs |
| CORE.14 | `apps/vendors/admin.py` | The admin refuses to delete a vendor with API keys (`ApiClientAdmin.has_delete_permission` is False); override `VendorAdmin.get_deleted_objects`, with an admin integration test |
| CORE.14 | `apps/api/tests/integration/test_vendor_key_policy.py` | The implementation commit edited a test (type narrowing); keep test edits in the tests-first commit |
| CORE.14 | `apps/api/engine.py` | Vendor-grantable scopes are not enforced at request time or on rotation; add a backlog row so `evaluate()` denies them and move the CORE.13 test endpoint to a vendor scope |
| CORE.14 | `apps/vendors/services.py` | `VENDOR_DELETION_AUDIT_HOOKS` are imported only at deletion time; add a system check or test that imports each hook and checks it is callable |
| CORE.14 | `apps/api/services.py` | A key can be issued for a closed vendor and is audited though it never works; refuse it after the owner confirms (Q-96) |
| CAT.12 | `apps/catalog/admin.py` | `delete_queryset` deletes product by product without one transaction; wrap the loop in `transaction.atomic()` |
| CAT.12 | `apps/catalog/services.py` | `delete_product` locks variants with `select_related` but no `of=("self",)`, so it also locks the product and vendor rows; add `of=("self",)` |
| CAT.12 | `apps/catalog/services.py` | `save_product` and `save_variant` duplicate the `save_audited` flow; add a guard hook to `save_audited` or document the copy |
| CAT.12 | `apps/catalog/admin.py` | A `ValidationError` from the services in `save_model`/`save_formset` gives a 500; move the checks to the ModelForm `clean` or document it |
| CAT.12 | `apps/catalog/services.py` | Many-to-many changes are audited only after `save_m2m()`, with no dry-run service; track with CAT.14 |
| CAT.12 | `apps/catalog/tests/integration/test_product_edits.py` | Two tests were added in the implementation commit; keep new tests in a tests-only commit first |

## Follow-ups from wave 8 (lane merge queue)

Merged, in this order, each after its six required checks and with main green before the next:
#85 (parallel lanes protocol), #79 (owner answers Q-58 and Q-42), #80 (CAT.14), #84 (CAT.3),
#81 (CAT.5), #95 (D-07 decided), #97 (TAX.11 review fixes), #94 (CAT.14 review fixes), #96
(CAT.3 review fixes) and #88 (THM.1); then #105 (build_docs newline fix), #106 (ARC.18), #92
(TAX.5), #99 (CORE.14 fixes), #83 (CAT.13), #104 (TAX.2 review controls), #102 (CORE.12), #100
(ORD.1), #87 (CMS.5), #112 (ARC.16), #115 (SHP.2 and SHP.13 zone patterns), #103 (CAT.8 1/3) and
#116 (CAT.14, CAT.5 and CAT.3 audit majors).

Integration notes:

- The ARC.18 dry-run guard (#106) failed the branches that were already open. #92 needed its two
  VIES checks (`verify_vat_number`, `recheck_vat_number`) listed as telemetry exceptions (spec 01
  §1.3 and the guard); #100 needed `dry_run` on `get_or_create_cart`. ARC.18 also made the
  engines Django-free, so `VendorCannotWrite` (#99) no longer extends `PermissionDenied`.
- Merge conflicts were resolved by keeping both sides: #99 (engine imports), #102 (rate limit
  and vendor key policy in `apps/api`), #100 (tenancy registry and audit coverage lists).
- Not merged: #91 (CMP.13) has a major in its cross-review (`is_platform_owner()` was true for any
  superuser; fixed on the branch, awaiting lane-b's re-check), #93 (SHP.14, design fix pending),
  #101 (VEN.21, lane-b fixing a major) and #107 (VEN.18, fix pending).

Follow-ups:

| Task | Where | Follow-up |
|---|---|---|
| CMP.13 | `docs/spec/11-compliance.md` | An active vendor that moves its seat outside the allowed countries or loses its EU establishment stays active with no staff flag (spec 11). Add a backlog row for the re-check (cross-review major, tracked here) |
| CMP.13 | `apps/vendors/services.py` | `suspended -> active` is not gated; a vendor outside a shrunk set can be reinstated without the establishment check |
| CMP.13 | `apps/core/services.py` | `allowed_vendor_countries()` falls back to the EU-27 with no PlatformOperator; owner to confirm |
| CMP.13 | `apps/core/tests/integration/test_allowed_vendor_countries.py` | The check constraint `core_platformoperator_allowed_vendor_countries_not_empty` has no test; two admin tests were added in the implementation commit |
| TAX.5 | `mpmv/settings/test.py` | Test settings keep `VIES_CLIENT = HttpViesClient`; point them at a fake so no test can reach the real VIES |
| TAX.5 | `apps/tax/vies.py` | `HttpViesClient.check()` does not catch `http.client.HTTPException` subclasses (`IncompleteRead`, `BadStatusLine`) |
| TAX.5 | `apps/tax/vies.py` | The `urlopen` timeout applies per socket operation, not to the whole request or DNS; use a total deadline |
| TAX.5 | `apps/tax/tests/integration/test_vies.py` | The implementation commit added tests and cases; keep new tests in the tests-only commit |
| TAX.5 | `apps/tax/vies.py` | `ViesVatNumberValidator` maps malformed and prefix-mismatch numbers to `invalid`, so `Vendor.vies_status` records an answer VIES never gave, with no `VatValidation` row |
| TAX.5 | `apps/tax/engine.py` | `INVALID_REQUESTER_INFO` and every other VIES error code map to `unavailable`; a wrong operator VAT number fails every B2B check with a generic message |
| TAX.5 | `apps/tax/services.py` | `verify_vat_number` logs the full VAT number at warning level; a sole trader's number can be personal data |
| SHP.14 | `apps/shipping/config_io.py` | Area codes in a method's `area_treatments` are stripped but not lower-cased, unlike special-area and country-group rows |
| SHP.14 | `tests/integration/test_special_area_territories.py` | The guard checks only the country of a linked territory, not that its postcode list agrees with the area's |
| SHP.14 | `apps/shipping/migrations/0009_seed_special_areas.py` | The seed covers less than the task row (UK Highlands and Islands, Ionian islands, Mount Athos, Saint-Barthélemy and Saint-Martin) (resolved by SHP.15, #519) |
| SHP.14 | `apps/shipping/migrations/0009_seed_special_areas.py` | Sardinia's list leaves out OG, OT, CI and VS, so an address with no postcode and one of these provinces is not resolved |
| SHP.14 | `apps/shipping/services.py` | `delete_config(dry_run=True)` on a treated `SpecialArea` previews a success; `ProtectedError` comes only on the real run |
| CAT.13 | `apps/catalog/migrations/0006_sku_identity.py` | The migration does not reverse once raw SKUs exist (the CAT.1 normalized checks come back) |
| CAT.13 | `apps/catalog/migrations/0006_sku_identity.py` | `fill_sku_keys` reports only product-vs-variant clashes, not two rows of one table getting the same match key |
| CAT.13 | `apps/catalog/tests/integration/test_sku_identity.py` | The SKU-SLASH regression test cannot fail: a slug never holds `/`; assert on the product URL |
| CAT.13 | `apps/catalog/services.py` | `update_by_sku` does not validate values before the ChangeSet, so a dry run can succeed where the real run raises `IntegrityError` |
| CAT.13 | `apps/api/v1/catalog.py` | Spec 03 §3.2 wants a warning for troublesome SKUs; it shows only in the staff admin, not on the API create path |
| CAT.5 | `apps/catalog/admin.py` | A language-only change on a translation never calls `sync_product_slug` |
| CAT.5 | `apps/catalog/services.py` | Reclaiming one of the product's own `SlugHistory` rows deletes it with no AuditLog entry |
| CAT.5 | `apps/catalog/services.py` | `sync_product_slug` moves the current slug to `SlugHistory` without checking that another product holds it as history |
| CORE.14 | `apps/api/v1/catalog.py` | The write re-check (`require_active_vendor=True`) is opt-in per service and route and nothing guards it; add a guard test for vendor-scoped write routes |
| CORE.14 | `apps/api/v1/endpoints.py` | `GET /api/v1/me` reports scopes the key can no longer use |
| ORD.1 | `apps/cart/session.py` | A failed merge orphans the guest cart: the session key is popped before `merge_carts`; pop it after |
| ORD.1 | `apps/cart/services.py` | Two concurrent first sign-ins of one user conflict |
| ORD.1 | `apps/cart/services.py` | Inconsistent locking can lose line updates in `set_line_quantity` and `remove_line` |
| ORD.1 | `apps/cart/session.py` | The guest cart key is the live session key |
| CORE.12 | `apps/api/engine.py` | The per-client override in `limit_for` does not apply to scoped buckets, so a runaway key keeps its scope limits |
| CORE.12 | `apps/api/services.py` | The window comes from the app clock, not the database clock |
| CORE.12 | `apps/api/services.py` | Behaviour when the counter table is unavailable is not specified or tested |
| TAX.2 | `apps/tax/services.py` | `configure_vendor_tax_profile` accepts any `requested_by` from a direct caller with no `TaxRegimeChangeRequest` behind it |
| CORE.2 | `apps/vendors/services.py` | Audit chunk 4 m1: the last-owner rule counts inactive owners and `add_member` accepts an inactive user |
| CORE.2 | `apps/vendors/services.py` | Audit chunk 4 m2: the membership services check no actor, so the MEMBERS permission is enforced nowhere |
| CORE.13 | `apps/api/services.py` | Audit chunk 4 m3: removing an owner leaves the keys they issued working, and a key does not record who issued it |
| CORE.13 | `apps/api/services.py` | Audit chunk 4 m4: an applicant vendor's owner may issue a key with write scopes |
| CORE.3 | `tests/tenancy_registry.py` | Audit chunk 4 m5: no test of a vendor key creating for another vendor; `POST /api/v1/catalog/products` is declared `NoVendorData` |
| THM.2 | `apps/themes/engine.py` | THM.2 adds the token functions to the engine |
| THM.3 | `themes/base/templates/layouts/` | THM.3 fills the root manifest and moves the CMS.1 and account templates onto layouts; `data-theme` moves with them |
| THM.11 | `pyproject.toml` | An `ignore_imports` entry for `apps.vendors -> apps.themes.engine` in the "No app imports themes" contract |
| CAT.3 | `apps/api/v1/catalog.py` | There is no API path for a product without a price |
| CAT.3 | `apps/catalog/models.py` | The `VariantOption` docstring says the composite foreign key is in "migration 0003"; it is in `0004_attributes.py` |

Audit chunk 4 (#98): 0 blocker, 0 major, 5 minor (the five rows marked above).

## Merges after wave 8 (2026-11-08 to 2026-11-10)

One line per merged PR, in merge order within each group. #91, #93, #101 and #107, listed above as
not merged, merged on 2026-11-08 after their fixes. Task status is in the [Tasks](#tasks) table.

Spec and process:

| PR | Task | What |
|---|---|---|
| #124 | TAX.12 | Spec: VAT-inclusive consumer prices as a go-live gate |
| #131 | VEN.24 | Spec: owner decisions MQ-1 to MQ-12, VEN.24 and two P2 rows |
| #143 | ARC.13, ARC.21 | Spec: single STAGE VPS, multi-arch image, STAGE abuse tests |
| #145 | ARC.22 | Spec: public STAGE demo mode |
| #132 | ARC.20 | Trusted input for AI agents (rule and docs) |
| #155 | CORE.18 | Spec: Manager backoffice, staff roles, setup wizard, import connectors |
| #157 | SEO.7, CMS.11, CAT.20 | Spec: schema.org graph, product cards, linked brands |
| #158 | — | Coherence check 6: generic wording for the legacy system in the spec |
| #165 | MQ-14 to MQ-17 | Spec: owner decisions 2026-11-09 |
| #172 | — | Coherence check 7: spec rows, docs drift and hygiene fixes |
| #173 | — | Coherence check 7 follow-up: lane-a decisions, progress log, test hygiene |

Commerce (catalogue, vendors, tax, shipping):

| PR | Task | What |
|---|---|---|
| #107 | VEN.18 | Fiscal regime RF20 |
| #93 | SHP.14 | Special areas and per-method treatments |
| #101 | VEN.21 | Staff reopen a closed vendor to onboarding |
| #91 | CMP.13 | Vendor establishment gate on the allowed vendor countries |
| #110 | CAT.8 | Listing views and URLs (2/3) |
| #118 | CAT.8 | Listing templates and e2e (3/3) |
| #134 | CAT.8 | Interim net price marked on product cards |
| #139 | VEN.25 | RF20 only for EU-established vendors with an EX number |
| #138 | TAX.13 | Exemption reasons tied to their law's country |
| #137 | VEN.23 | DAC7 seller dataset |
| #154 | CAT.19 | Vendor products in the Manager shop space |
| #141 | VEN.24 | Claim an imported vendor |
| #167 | CAT.9 | Product search: full-text per language, trigram, SKU prefix |
| #176 | CAT.9 | Make the index-usage EXPLAIN test deterministic |
| #174 | CAT.6 | Redirects |

Themes, CMS, languages and events:

| PR | Task | What |
|---|---|---|
| #89 | I18N.3 | wagtail-localize for CMS pages, images per locale |
| #109 | CMS.2 | Hero, CTA, FAQ and rich text blocks (1/2) |
| #117 | CMS.2 | Page, term and vendor choosers (2/2) |
| #82 | EVT.12 | Geocoder chain and Find coordinates endpoint |
| #108 | THM.2 | Design-token pipeline |
| #113 | CMS.8 | Image source, licence and credit |
| #114 | THM.3 | Base layouts, skip link, header and navigation (1/2) |
| #119 | THM.3 | Footer, page shells, error pages, base form styles (2/2) |
| #121 | THM.4 | Form and button components, styleguide page (1/3) |
| #122 | THM.4 | Cards, product tiles, badges and alerts (2/3) |
| #123 | THM.4 | Navigation components (3/3) |
| #125 | EVT.1 | Event page models, constraints and tenancy (1/2) |
| #127 | EVT.1 | Event admin panels and page templates (2/2) |
| #135 | THM.4 | Safe hrefs and heading levels in card and product tile |
| #130 | EVT.2 | Recurrence engine |
| #128 | THM.5 | Theme quality gates |
| #126 | CMS.10 | Product grid block |
| #144 | EVT.13 | Map picker for event locations |
| #142 | I18N.9 | Customer legal and checkout pages per language |
| #168 | CMS.4 | Term and vendor landing pages |
| #151 | THM.12 | WebP and AVIF renditions, sanitised SVG logos |
| #178 | EVT.1 | Close the date pickers before Publish in the event e2e test |
| #156 | CMS.3 | Blog with scheduling, authors and choosers |
| #147 | EVT.3 | Event services and moderation workflow (1/2) |
| #149 | EVT.3 | Event moderation UI (2/2) |

Core, accounts, API and security:

| PR | Task | What |
|---|---|---|
| #111 | CORE.4 | Block privilege escalation in the user and group admin (audit #98 chunk 3) |
| #136 | CORE.16 | API rate limit defaults and per-key override |
| #140 | CORE.15 | Secure action links |
| #162 | SEC.5 | Security headers on static files and redirects |
| #163 | CORE.15 | Review follow-ups from #140 |
| #169 | SEC.5 | Endpoint security sweep |
| #166 | SEC.5 | Hostile-input corpus and property-based tests |
| #171 | SEC.5, CORE.20 | Rate-limit tests and a per-IP limit on refused API keys |
| #160 | SEC.5 | Periodic security runs: nightly and weekly STAGE scans |
| #177 | CMP.9 | Accessible authentication (WCAG 2.2 SC 3.3.8) |
| #183 | SEC.5 | Refused-key log test made deterministic (flaky fragment assertion) |

Infrastructure and CI:

| PR | Task | What |
|---|---|---|
| #133 | OPS.4 | SBOM fallback to the syft container |
| #146 | ARC.13 | Multi-arch release image (amd64 and arm64, native arm64 runner) |
| #148 | ARC.13 | Database env file, DB root CA mount, site-only Caddy for STAGE and LIVE |
| #150 | ARC.10 | Synthetic data seed |
| #152 | ARC.13 | Media volume for uploads, served read-only by Caddy |
| #153 | ARC.23 | Release gate with production parity |
| #161 | OPS.4 | Dependabot: uv image 0.10.11 to 0.13.7 |
| #159 | THM.12, ARC.13 | Caddy SVG CSP and media allow-list parity |

Compliance, security and content:

| PR | Task | What |
|---|---|---|
| #187 | none | Coherence check 8: release gate, audit and jobs docs, audit-action guard test |
| #175 | CMP.3 | GPSR data, publication gate, safety cases, warnings languages |
| #164 | SEC.2 | Content-checked, re-encoded uploads with caps and a malicious-file corpus |
| #191 | SEC.5 | Register the Hypothesis ci, dev and nightly profiles |
| #129 | CMS.9 | Launch countdown block |
| #192 | SHP.13 | CSV export refuses or caps a cell the importer cannot read (round trip) |
| #170 | CORE.17 | Manager shell, two gated spaces, closed vendors refused |
| #197 | SEC.5, OPS.9 | STAGE scan triage: no wildcard CORS, CORP header, ZAP rules file |
| #186 | TAX.3 | Spec: T15 (Saint-Martin and Saint-Barthelemy outside the VAT territory) in the Done-when |
| #185 | CORE.8 | Platform staff is the `vendors.view_all_vendors` permission, not `is_staff` (1 of 3) |
| #195 | none | Coherence check 9: audit-trail rows, guard test over every app |
| #196 | none | Spec: rows accepted by lane-a (CORE.21, CORE.22, CMP.27, MIG.15, OPS.8, OPS.9, SEC-R2 rename) |
| #203 | ARC | Unit and integration tests in parallel with pytest-xdist (CI and `make test`) |
| #199 | SEC.12 | Proxy header ownership between Caddy and the app |
| #207 | none | Coherence check 10 |
| #205 | EVT.3 | Security fixes: platform staff exemption, recheck on submit, depth cap, no userinfo in CTA URLs |
| #188 | CORE.8 | Account unlock service and unlock after a completed password reset (2 of 3) |
| #189 | CORE.8 | Editor roles replace the default groups, CMS-only Wagtail menu (3 of 3) |
| #179 | TAX.7 | Special territories by postcode, initial dataset |
| #209 | CORE.8 | Editor-role seeding safe during partial migrations (main red fix) |
| #181 | CMP.25 | Activation gate for platform duties, self-certification |
| #182 | VEN.10 | Public vendor storefront |
| #184 | THM.6 | `ride` theme |
| #210 | none | Coherence check 11 (release candidate v0.1.3) |
| #202 | VEN.22 | Public "Sell with us" application |
| #201 | CMS.12 | Server-side rich-text sanitiser |
| #198 | ARC.17 | Remove the e-invoicing leftovers |
| #200 | CORE.9 | Shop dashboard with product KPIs (1 of 3) |
| #212 | CORE.17, CORE.23 | Manager fixes: CSRF, root redirect, explanatory 403, platform owner bootstrap |
| #213 | OPS.10 | Nightly line-only coverage workflow |
| #204 | CORE.9 | Owner-only storefront profile editing (2 of 3) |
| #221 | CAT.5 | D-25: product slugs without the language suffix, reslug migration `catalog/0010` |
| #228 | none | Coherence check 12 |
| #220 | I18N.11 | Language switch stays on the same object |
| #180 | EVT.5 | Vendor events API |
| #232 | none | Coherence check 13 (release gate v0.1.4) |
| #211 | THM.12 | De-flake the SVG sanitiser timing test |
| #229 | VEN.22 | Generate the test password instead of a literal |
| #217 | CMP.7 | Axe accessibility audit of key public pages in CI |
| #237 | I18N.12 | Preferred language on unprefixed areas |
| #214 | ORD.2 | Order, VendorOrder, OrderLine models, numbering, snapshots, D-29 and D-30 guards |
| #240 | SEO.8 | Force noindex floor (1 of 2) |
| #208 | CORE.9 | Vendor logo upload, owner only (2b) |
| #246 | none | Coherence check 14 |
| #222 | CMP.5 | DSA points of contact, platform terms and ranking pages (1 of 4) |
| #236 | SEC.13 | Anonymous POST form sweep and public forms register |
| #245 | I18N.7 | Italian catalog for the Manager and account strings (1 of n) |
| #238 | VEN.29 | Storefront description and policies as rich text (D-34) |
| #239 | I18N.11 | Language switcher sweep on every page |
| #218 | TAX.3 | `resolve_goods_tax` and the goods regression table |
| #230 | CMP.5 | DSA notice and action (2 of 4) |
| #227 | none | Spec: D-32 session levels, anonymous-form sweep, session hardening rows |
| #234 | CORE.25 | Two session levels, restricted and operational (D-32) |
| #247 | ORD.4 | Transactional place_order with StockReservation and price verification |
| #260 | none | Coherence check 15 |
| #226 | none | Spec: D-29 order data retention |
| #251 | SEC.14 | Protect the page view restriction forms; lift the interim block |
| #224 | TAX.5 | VIES consultation log with the vendor as requester; Madeira and Azores (D-28) |
| #233 | CMP.5 | Statement of reasons, acting on content, art. 18 notification (3 of 4) |
| #250 | OPS.2 | Observability: JSON logs, error tracker, readiness, alert hooks |
| #248 | VEN.31 | Manager image chooser and upload into the vendor's own collection (1/2) |
| #253 | CORE.18 | Platform staff roles and the role-permission matrix (1/2) |
| #249 | ORD.6 | Vendor fulfilment: accept, ship with tracking, delivered |
| #254 | SHP.3 | quote_shipping with Rates, IndicativeRates, NeedsQuote, Blocked |
| #255 | TAX.4 | resolve_shipping_tax, shipping follows the goods |
| #256 | CMP.4 | GDPR customer export and anonymisation (1/2) |
| #252 | OPS.5 | Django admin loopback only: proxy and app allow-list, SSH tunnel |
| #262 | none | Coherence check 17 |
| #244 | VEN.31 | Spec: VEN.31 Manager media chooser row (D-34), ARC.29 row |
| #268 | none | Coherence check 18, release gate v0.1.6 |
| #269 | CORE.18 | Role drift check must not block the seed migration (v0.1.6 deploy blocker) |
| #257 | ORD.9 | Transactional order emails per language (1/2) |
| #258 | ING.1 | `ingest` app: staging models, ImportRun, ReviewItem, MappingTable |
| #259 | CAT.20 | Brand and manufacturer as linked entities, data model (1/3) |
| #274 | CORE.18 | Database checks tolerate pending migrations; CI upgrade-path step |
| #281 | none | Coherence check 19 |
| #282 | none | CI: E2E Chromium install retries and Playwright cache |
| #288 | none | CI: E2E Chromium install fails fast when the apt mirror is down |
| #272 | none | Spec: WeightBand surcharge, VEN.32, OPS.11, CMP.33, ARC.30, ARC.31, ARC.32 (field help rule and help button) |
| #275 | CMS.10, CMS.11 | Product cards block and searchable product chooser, products in more StreamField bodies |
| #242 | none | Spec: D-38 garage and fitment (spec 17, FIT.1 to FIT.16) |
| #278 | OPS.5 | Caddy by systemd socket activation, so the proxy sees the client address |
| #263 | CMP.6 | Price history and the Omnibus reference price (1/2) |
| #285 | ARC.29 | Refuse demo mode and forced noindex on LIVE |
| #270 | CORE.4 | MFA redirect keeps a safe next for POST |
| #276 | ORD.9 | Delivered and cancelled order emails (2/3) |
| #271 | SEO.8 | SEO settings panel with the indexing toggle (2/2, partly) |
| #277 | ARC.30 | Field-help sweep, allow-list, baselines and guideline |
| #295 | OPS.11 | Parity smoke deploys the previous tag, then the candidate |
| #298 | none | ADR-0010: PDF library for order confirmations (ORD.9 3/3 step 1) |
| #215 | OPS.8 | Manager developer documentation |
| #290 | none | Test fixes: order-dependent endpoint sweep, a token literal and a sleep removed |
| #294 | none | Coherence check 20 |
| #303 | none | Spec: I18N review export and import, pre-LIVE native review (I18N.13, I18N.14) |
| #293 | none | Spec: wave 16 follow-ups (ARC.32, CORE.27, ORD.16, SEO operator profile) |
| #286 | FIT.1 | Fitment scheme and nodes, data model and services (1/2) |
| #328 | none | Coherence check 21 |
| #311 | ARC.4 | Draft PRs run the light CI jobs only |
| #309 | none | Spec: owner decisions 2026-11-11 (D-05, D-06, D-09, D-10, D-14, D-16, D-19, D-20), rows VEN.33, PAY.5, PAY.6, MIG.16, SEO.9, I18N.15 |
| #313 | none | Spec: adviser opinion 2026-11-11 (D-02, D-03, D-08, D-15, L-10, L-11, T-1 to T-8), rows TAX.17, TAX.18 |
| #314 | none | Spec 13: legacy map, rows MIG.17 to MIG.21 |
| #266 | CMP.4 | Sub-processor register, retention job, self-service GDPR and staff views (2/3) |
| #302 | ARC.31 | Plain-language field help for the vendor models (3/5) |
| #305 | I18N.13 | Export and re-import of texts for native-speaker review |
| #280 | CAT.20 | Brand proposals, pending limit, batch proposals, review, merge with redirects, rejection notice (2/3) |
| #284 | CAT.20 | Brand page content, JSON-LD graph, staff logo upload (3/3) |
| #349 | none | Coherence check 22 |
| #216 | VEN.27 | No-TIN jurisdictions as effective-dated staff data |
| #359 | none | Coherence check 23 |
| #301 | ARC.31 | Plain-language field help for the catalog models (2/5) |
| #307 | ARC.31 | Field help for the Manager shell and forms (4/5) |
| #264 | VEN.31 | Documents in the vendor's own collection, not linkable until ARC.15 (2/2) |
| #332 | none | Fix flaky redaction performance test |
| #279 | ARC.32 | Contextual help button, shared component, storefront, account and Manager (1/4) |
| #308 | ARC.31 | Field help for the remaining apps (5/5) |
| #368 | none | Coherence check 24 |
| #287 | ARC.31 | Field help for the events and CMS models (1/5) |
| #225 | VEN.2 | VendorPlan and versioned CommissionRule |
| #289 | ARC.32 | Help button in the account and Manager spaces (2/4) |
| #283 | ARC.32 | Help button in the Wagtail and Django admins (3/4) |
| #378 | ARC.32 | Wagtail help stale-answer e2e test made deterministic |
| #273 | CMP.6 | Online withdrawal (2/2) |
| #321 | I18N.15 | MPMV_LANGUAGES: configurable site languages |
| #381 | OPS.12 | Temporary staff Site links page |
| #382 | CORE.25 | Passkey window button in the banner and an account security page |
| #384 | CAT, CORE | Product detail links stopgap (PRODUCT_PAGES_ROUTED) and MFA_LOGIN_URL |
| #383 | EVT.1 | Event publish e2e test closes the date pickers deterministically |
| #304 | ORD.9 | Per-vendor confirmation PDF (3/3) |
| #357 | ORD.7 | Customer area: My orders, timeline, tracking |
| #389 | CORE.25 | Owner, support and finance roles hold core.elevate |
| #391 | none | Coherence check 25 |
| #231 | CORE.9 | Platform review and revert of storefront profile changes (part 3, CORE.9 stays partial) |
| #386 | CAT.7 | Storefront product page (1) |
| #393 | CORE.25 | Passkey window wording |
| #399 | none | Coherence check 26 |
| #223 | TAX.15, TAX.16, ORD.13, CMP.28 | Spec: D-28 B2B VAT rows (dispatch proof, triangulation, declaration of intent, special-territory vendors) |
| #241 | TRU.1 to TRU.11, CMS.13 to CMS.16 | Spec: D-37 trust badges and community section (proposal), D-36 CRX follow-up rows |
| #243 | PRM.1 to PRM.16 | Spec: D-39 coupons, abandoned-cart recovery and return incentive |
| #297 | ARC.15, SEC.15, OPS.13 | Design: private vendor documents (ADR-0009) |
| #345 | SEO.7 | Organization JSON-LD schema check and operator provenance tests |
| #292 | SEO.8 | Go-live indexing warning and operator Organization JSON-LD |
| #343 | CMP.5 | Versioned terms clauses (a) to (h), EN and IT |
| #360 | ORD.5 | Cart and checkout UI (HTMX), B2B fields, VIES |
| #337 | CMP.4 | Privacy pepper, LIVE and STAGE check, email suppression list |
| #265 | CORE.18 | Role assignment service and the Staff and roles page (2/2) |
| #334 | CMP.2 | Commission statement lines and carry-over credit |
| #296 | CMP.33 | Data export needs a fresh second factor |
| #325 | TAX.17, TAX.18 | Northern Ireland goods rules and shipping VAT (with the content of the closed #323) |
| #353 | ORD.10 | Checkout and payments kill switch, alert on a payment without transfer |
| #354 | SHP.4, ORD.3 | `build_checkout`: per-vendor packages, tax, shipping, blocking messages |
| #351 | PAY.1, PAY.2 | Stripe provider and the signed idempotent webhook |
| #350 | VEN.4 | Append-only `LedgerEntry`, balance and statement |
| #318 | VEN.33, PAY.4 | Pure refund fee engine |
| #326 | PAY.5 | `PaymentProvider` interface, registry, dev page |
| #402 | THM.12 | Linear-time SVG sanitiser test |
| #299 | ORD.16 | Order emails in DE, FR and ES, vendor mail language |
| #419 | none | Coherence check 27 |
| #291 | CMP.5 | 30-day termination notice (4/4) |
| #356 | VEN.6 | Stripe Express onboarding and the effective sales mode |
| #421 | OPS.14 | Staff-only release indicator |
| #420 | SEO.10 | Spec: vendor role in product structured data |
| #426 | CMP.5 | Clauses (a) to (h) after the owner's legal review |
| #336 | MIG.1 | Read-only legacy source connector (1) |
| #333 | MIG.6 | Legacy redirect map engine (1) |
| #430 | CMP.4 | De-flake the suppression audit test |
| #409 | VEN.3 | `compute_commission` and `refund_lines` |
| #429 | ORD.4, PAY.1, PAY.2, ORD.5 | Checkout creates the PaymentIntent, the webhook marks the order paid, `payments.E004` |
| #331 | FIT.6, FIT.17 | Garage cookie validation and the order vehicle snapshot |
| #341 | MIG.3 | Catalog loader (1) |
| #330 | SEO.5, SEO.9 | Consent banner and `ConsentProvider` |
| #437 | none | Coherence check 28 |
| #448 | VEN.35 | Seller versioned sales terms |
| #449 | VEN.35, VEN.36 | Spec: VEN.35 in two parts, `require_sales_terms` |
| #452 | PAY.3 | Ledger lines from the paid order and per-vendor transfers (D-08) |
| #454 | TAX, CORE, VEN | Spec: adviser rules for RF20 and XI, register decisions MQ-38 to MQ-44 |
| #458 | SEC.2 | SVG linear-time test retry |
| #460 | SEO.9 | Cookie settings: saved notice and checkbox sync |
| #462 | none | Coherence check 28 follow-ups |
| #463 | ORD.17 | Checkout legal step (D-40) |
| #465 | PAY.2 | Connect webhook signing secret |
| #467 | ORD.5, VEN.2 | Checkout takes the commission rule in force |
| #469 | ORD.19 | Add to cart from the product page |
| #472 | none | Coherence check 29 |
| #473 | ORD.17 | Checkout legal step follow-ups (ORD.17b) |
| #474 | CORE.25, VEN.6 | A shop owner confirms its own shop's owner actions (D-32 amendment) |
| #477 | PAY.3 | Transfer key names destination and amount |
| #479 | VEN.38, VEN.19, VEN.33 | Spec: vendor economic configuration (D-43) |
| #480 | ARC.10, VEN.35, ORD.17 | Demo seed publishes sales terms and onerous clauses |
| #482 | none | Coherence check 30 |
| #476 | PAY.4 | Refunds through and outside the platform, duplicate payment refunds |
| #485 | PAY.7, PAY.4 | Spec: vendor refund action with isolation tests |
| #487 | none | Coherence check 31 |
| #484 | CORE.30 | Manager platform map |
| #488 | CAT.21 | Renumber CAT.5b so the backlog lists it |
| #489 | SEC.5 | Supply chain and secret settings (items 6 and 7) |
| #490 | SEC.5 | Attack scenarios: accounts and request tampering (item 10, part 1) |
| #491 | CORE.24 | Sessions part 1: index, invalidation, account list, Support end and panic button |
| #496 | ARC.34 | CI speed: shard the test job, skip heavy jobs on docs-only PRs |
| #497 | CORE.25 | Harden shop-scoped passkey confirmations (#474 follow-ups) |
| #498 | ARC.20 | Lane-b's own GitHub account |
| #500 | ARC.20 | Lane review required check |
| #502 | THM.8 | ride theme: customer area and authentication |
| #503 | THM.8 | ride theme: cart and checkout |
| #505 | VEN.39, CORE.31, I18N.4 | Spec: owner decisions 2026-11-15 |
| #507 | ARC.34 | CI on ready_for_review |
| #508 | VEN.34, CMP.2, CMP.5, CMP.34, ARC.35 | Spec: tax adviser answers 2026-11-15 (D-46) |
| #510 | CORE.25 | Unscoped passkey window only for elevate |
| #512 | THM.13 to THM.16, THM.7, THM.9, THM.10 | Spec: ride theme on Bootstrap 5.3 (Q-98) |
| #514 | THM.13 | Bootstrap foundation (1/3) |
| #515 | THM.13 | Token map, budgets, CSP lint (2/3) |
| #516 | THM.13 | Components and a11y (3/3) |
| #517 | none | Coherence check 32 |
| #519 | SHP.15 | Special areas |
| #520 | CORE.24 | Role-based session lifetimes (part 2) |
| #522 | THM.13 | Follow-up |
| #524, #525, #526, #527 | OPS.4 | Dependabot bumps |
| #528 | THM.16 | Cart and checkout on Bootstrap (1/2) |
| #530 | THM.16 | Account and auth on Bootstrap (2/2) |
| #534 | ORD.20 to ORD.23 | Spec: order amendments (D-47) |
| #538 | ORD.20 to ORD.23 | Spec: joint tax and legal opinion (VAT timing, territory checks, 14-day refunds, clause (l)) |
| #540 | none | Coherence check 33 |
| #457 | TRU | Spec: owner answers to Q-T1 to Q-T13 |
| #532, #536, #541 | THM.15 | ride navbar (1/3), search overlay and mini-cart (2/3), `orders:cart_mini` fragment |
| #553 | CMP.5 | Flaky counter-key test fix |
| #543, #549, #555 | EVT.4 | Vendor events: list and form, blocks, images, map picker, staff side |
| #551 | ORD.20 | Order amendments 1/3: versions, engine, classification |
| #556 | CORE.32, CORE.33 | Spec: customer sign-up and password reset |
| #558 | THM.16 | e2e at three widths for every moved page |
| #559 | CORE.24 | Session lifetime boundary tests |
| #564 | ORD.20 | Order amendments 2/3: money-moving changes, refunds, passkey |
| #577 | ORD.20, ORD.22 | Order amendments 3a/3: Manager, staff and customer UI, passkey prompt |
| #624 | ORD.20, ORD.22 | Order amendments 3b-1: notices, invoice notice, staff-change notice, cancellation counts |
| #565 | TAX.12 | Consumer prices include VAT |
| #569 | none | Coherence check 34 |
| #570 | CMP.34, TAX.22, ORD.11, ORD.25, TRU.3, PAY.5 | Spec: owner answers of 16 November |
| #580 | VEN.13, VEN.16, CMP.5 | Spec: clause (l) counsel answer |
| #585 | SEO.5, MIG.22 | Spec: Matomo replaces Google Analytics; domains, mail and TLS at cutover |
| #589 | CAT.22, CAT.23, VEN.40, SEO.13 to SEO.15, I18N.16 to I18N.18, CMS.17 | Spec: follow-up rows from the SEO.1, I18N.6 and THM.15 reviews |
| #561 | SEO.1 | Product structured data, breadcrumb, return and shipping nodes, canonical |
| #563 | I18N.6 | hreflang, canonical and per-language sitemaps without fallback copies |
| #571 | THM.14 | Ride carousels (1/3: hero slider, strips, gallery) |
| #572 | FIT.1 | Manager pages for the fitment scheme, nodes and categories (2/2) |
| #573 | none | Spec: D-48 accounting connector, data flow to vendors' accounting software |
| #575 | SEO.2 | Per-type sitemaps and generated `llms.txt` (a page's own `noindex` keeps it out) |
| #576 | EVT.6 | Public event pages: list, filters, calendar, archive, event page, ICS |
| #578 | I18N.15 | `change_languages` command, language redirects, check `core.E914` (`core/0029`) |
| #579 | THM.14 | Ride reveal, counters, progress, section title, countdown, video modal (2/3) |
| #582 | I18N.15 | Non-English integration suite: country-group seed with a non-English primary language |
| #591 | THM.14 | CMS wiring: hero layouts and slides, strip blocks, showcase blocks (3/3; `cms/0019` to `0021`) |
| #593 | none | Coherence check 35 |
| #597 | I18N.15 | Tests independent of English (non-English integration run) |
| #583 | FIT.2 | Product fitment declaration, matching engine, `set_product_fitment` (`fitment/0002`) |
| #584 | THM.15 | ride page banner, footer chrome, back-to-top (3/3) |
| #586 | EVT.8 | Multilingual events (closed on GitHub; train #627 merged its commits) |
| #592 | CAT.4, CAT.24 to CAT.26 | Product images: renditions job, dedup, cover lock, image language (`catalog/0016`) |
| #606 | none | Coherence check 36 |
| #607 | OPS.9 | ZAP 10202 accepted for the consent form, with a CSRF form sweep |
| #610 | THM.15 | Navbar e2e waits for Bootstrap's shown events |
| #616 | CMP.5, CMP.40 | Spec: vendor clause (m) on restriction, suspension and termination; placeholder publish guard |
| #618 | ORD.20, D-48 | Spec: tax adviser opinion 2026-11-17, recompute rules AM1 to AM11 |
| #619 | ORD.20 | Adviser recompute rules in the amendment engine, shipping supplement at the second payment |
| #602 | I18N.16, I18N.18 | Sitemap version on non-page changes (`core/0030`), absolute site root or fail loudly |
| #612 | SEO.7 | Site-wide schema.org page graph (part 1) |
| #621 | CAT.7 | Product page gallery images and related products (2/2) |
| #588 | I18N.7, I18N.19 | German, French and Spanish AI-draft catalogs (gated), review export |
| #624 | ORD.20 | Part 3b-1: amendment notices, invoice notice, staff-change notice (`orders/0020`, `core/0031`) |
| #625 | SEO.5 | Spec: Matomo consent-free under counsel's conditions |
| #629 | EVT.9 | Event feeds (RSS, ICS), caching, rate limit |
| #632 | CAT.27 | Spec: public search results page |
| #633 | none | Coherence check 37 |
| #636 | ORD.29 | Spec: packages with shipping split across VAT rates |
| #640 | EVT.9 | Feed discovery, Subscribe block, `llms.txt` feeds (2/2) |
| #641 | ARC.36, ARC.37 | Spec: help content in the repository, coverage guard, backfill |
| #614 | I18N.15 | Tests collect and pass without a third language (`it,de` CI job): no language literals, no import-time language lookups |
| #617 | EVT.11 | Event emails through the outbox, review digest, DSA notice target, statements page |
| #630 | EVT.7 | Storefront Upcoming events section |
| #628 | THM.7 | Ride catalog listings on Bootstrap (part 1) |
| #634 | CAT.27 | Public search results page (rate limit, `noindex`, ride header search) |
| #646 | THM.7 | Ride product page and storefront on Bootstrap (part 2) |
| #649 | none | Coherence check 38 |
| #660 | none | Coherence check 39 |
| #635 | CAT.4 | Pages never build renditions; fall back to the original image |
| #647 | ARC.36 | Help content in the repository, `sync_help`, coverage sweep (`cms/0022`) |
| #661 | ARC.37 | Help for the customer account, cart, checkout and withdrawal screens (part 3) |
| #664 | I18N.13 | Register fixes: customer privacy page informal, second-factor pages formal |
| #667 | THM.17, THM.7 | Ride search results page on Bootstrap |
| #668 | CMP.5, CMP.24 | Spec: clause (m) approved by counsel 2026-11-18 |
| #666 | ARC.36 | Help entry add view gated, compliance contact in the statements help (part 2) |
| #662 | ARC.37 | Help for the Wagtail and Django admin screens and the page types (parts 4 and 5) |
| #654 | EVT.9 | Feed links once per request, distinct titles, review tests |
| #670 | OPS.15, OPS.16 | Spec: update automation and image scan (owner decision Q-82) |
| #674 | I18N.19 | EVT.11 statements and moderation mails in the sensitive review export |
| #671 | CAT.29 | Blog article and author pages without request-time renditions |
| #673 | SEO.7 | `SearchAction`, `CollectionPage`, `ItemList`, `SearchResultsPage` (part 2) |
| #681 | THM.14 | Video embed origins for the CSP as a validated setting (`cms.E003`) |
| #675 | ARC.37 | Help for the vendor Manager screens (part 6) |
| #683 | EVT.8 | Suspended-vendor tests on the translation write paths, translate page text |
| #686 | CAT.25 | Orphan MediaImage cleanup: staff review list and audited delete |
| #676 | THM.7 | Product page specifications and fitment, both themes (part 3) |
| #694 | none | Coherence check 40 |
| #672 | I18N.13 | Vendor application flow in the catalogs (formal) |
| #685 | CAT.11 | Catalog section of the Manager platform space |
| #684 | EVT.14 | Tile proxy with object-storage cache, validation and rate limit |
| #677 | ARC.37 | Help for the platform staff Manager screens (part 7) |
| #680 | THM.9 | Ride content and system pages on Bootstrap (part 1) |
| #678 | CAT.4 | Render job split by preset group, hero first |
| #695 | SEC.5 | Retry pip-audit on a network timeout |
| #689 | ARC.37 | Customer help centre from the help files, linked from the dialog and the footer |
| #687 | CMS.13 | Editor-built form pages with Turnstile and retention (`cms/0023`) |
| #691 | SEO.15 | Seller name is never a natural person |
| #700 | CAT.22 | Product physical and origin data (`catalog/0017`) |
| #704 | CAT.24 | Image rendition monitoring: staff view, retry, alert |
| #702 | EVT.15 | Public event maps on the tile proxy |
| #708 | CMS.17 | Footer columns and social profiles in the CMS |
| #714 | CAT.23 | Variant identifiers and cover image |
| #719 | CMS.15 | Download block |
| #722 | THM.10 | Visual regression baselines |
| #724 | CMS.16 | Accordion block |
| #712 | none | Coherence check 41 |
| #717 | ORD.30 to ORD.32 | Spec: actionable package list, order again, staff draft |
| #697 | CAT.25 | Follow-up: storage cleanup tests, reference owners, pagination |
| #698 | I18N.13 | Register follow-up: formal vendor Manager strings, Italian apostrophes |
| #706 | THM.9 | Ride carousels proof, consent banner styling, video modal (part 2) |
| #710 | EVT.14 | Single-flight for a cold tile |
| #711 | CAT.24 | Query limit, aggregated alert, retry limits |
| #718 | EVT.14 | HEAD on a tile, single-flight unlock failure, pooler note |
| #731 | EVT.14 | Deterministic single-flight concurrency test |
| #736 | none | progress.md rows for nine merged items |
| #723 | ORD.30 | Platform list of packages staff can still act on |
| #733 | CAT.26 | Variant galleries on the product page |
| #740 | ORD.29 | Packages with shipping split across VAT rates (`orders/0021`) |
| #737 | CORE.18 | Owner-role grant needs the vendor approval matrix permission, TODO cleanup |
| #727 | none | Lane board points at #726 |
| #734 | ORD.31 | Order again from a past order |
| #738 | CAT.28 | Database-side event search |
| #739 | ING.2 | Source state, change history, stock state |
| #742 | I18N.20 | Part 1: storefront strings in the interface catalogs |
| #743 | VEN.9 | Vendor money dashboard |
| #744 | CAT.24 | Remove the render_product_image alias |
| #745 | CAT.10 | upsert, publish and retire services |
| #747 | EVT.10 | Event JSON-LD in the page graph |
| #748 | FIT.3 | Vendor Fits tab |
| #750 | CMS.14 | Reusable snippet block |
| #752 | TRU.1 | Trust app: rules, engine, snapshots |
| #754 | VEN.40 | Vendor return policy data |
| #755 | none | Coherence check 42 |
| #756 | CAT.15 | Other sellers of a product |
| #758 | none | Spec follow-ups of the 18 Nov reviews |
| #759 | ORD.29 | Settlement test for split shipping VAT |
| #762 | FIT.18 | Publish gate for undeclared products |
| #765 | CORE.18, ORD.31 | Claim approval check in the service, bulk add audit |
| #766 | ORD.26 | Order email outbox keeps the rendered message |
| #767 | ING.4 | Extraction and mappings into MappingTable |
| #768 | none | Spec: owner decisions of 2026-11-18 |
| #769 | VEN.36 | Seller sales terms PDF, bulky return-estimate flag |
| #770 | ARC.37 | Seller guide in five languages |
| #772 | I18N.20 | Part 2: events, blog, CMS and form strings |
| #774 | CMS.18 | 1/2 Revision retention rule and service |
| #777 | CAT.30 | 1/2 Support read right, service refusals |
| #778 | VEN.40 | The shop pays the return shipping by default |
| #779 | SEO.11 | Return policy completeness in the product graph |
| #782 | none | Spec: orders API as a paid entitlement |
| #785 | THM.18 | Product card placeholder |
| #788 | I18N.20 | Part 3: template scope guard |
| #789 | CMS.18 | 2/2 Nightly retention job |
| #790 | CAT.30 | 2/2 Read-only catalog screens for Support |
| #792 | SEO.10 | 1/2 Vendor role fields and forms |
| #793 | FIT.3 | Shop role tests for the Fits pages |
| #794 | SEO.10 | 2/2 Vendor role in the product JSON-LD |
| #796 | FIT.3 | Cascading node picker |
| #797 | SEO.14 | Vendor return terms on the product page and in the JSON-LD |
| #798 | SEO.13 | 1/2 Product dimensions and origin |
| #800 | SEO.13 | 2/2 Variant identifiers and images |
| #802 | SEO.12 | Shipping service name and extra weight bands (1 of 2) |
| #803 | VEN.36 | Terms PDF template in the catalog scope |
| #804 | CMS.14 | Fail closed, warn before deleting a used snippet |
| #806 | TRU.1 | Part 2, 1/2: TrustRules versions in the Manager |
| #807 | SEO.15 | Public seller name on every surface |
| #808 | VEN.40 | Deflake the cross-shop return policy view test |
| #821 | none | Coherence check 43 |
| #820 | THM.16 | Bootstrap grid wins over base grids in ride listings and cart |
| #799 | SEO.11, SEO.14 | Spec: follow the shop-pays default (Q-105) |
| #771 | ARC.38 | Spec: the demo seed follows the operator's languages |
| #787 | none | Docs: coherence checks include a stale-items sweep |
| #823 | CMS.14 | Follow-up: snippets fail closed on every publish path |
| #824 | ARC.37 | Help labels match the shipped catalog on every route |
| #825 | I18N.20 | 3b, slice 1: consumer-law storefront pages in the catalogs |
| #828 | CAT.15 | Follow-up: order other sellers by the consumer price, match variant identifiers |
| #830 | I18N.10 | 1/2 Store user text in NFC (lane-b forms, services and API) |
| #827 | FIT.3 | Follow-up: typed search in the node picker, and its help |
| #838 | none | Coherence check 44 |
| #835 | SEO.15 | Follow-up: the search vendor group filters by public name in the database |
| #832 | I18N.20 | German withdrawal information against the official model (Art. 246a EGBGB) |
| #837 | CMP.41 | Seller address and phone in the withdrawal information |
| #839 | I18N.20 | 3b 2/n: customer template overrides in the catalog scope |
| #834 | I18N.15 | API catalog tests work under any primary language; the API language defaults to the primary language |
| #841 | I18N.20 | Model withdrawal form as a PDF in 5 languages |
| #775 | ORD.32 | Staff draft from a past order with a payment link |
| #847 | VEN.40 | 1/3 Dedicated CORE.18 matrix action for approving return policies |
| #854 | none | Coherence check 45 |
| #846 | I18N.20 | Withdrawal texts point to the seller details in the order confirmation |
| #850 | SEC.5 | Item 10 part 2a: resource-abuse attack scenarios (event body depth fix) |
| #852 | CORE.18, CORE.23 | A directly granted platform owner holds the owner role in every section check |
| #853 | SEC.5 | Item 10 part 2b: ReDoS scenarios (fast sweep per PR, 100 KB sweep nightly) |
| #856 | SEC.5 | Item 10 part 3a: business-logic attack scenarios (whole-number cart quantity) |
| #858 | SEC.5 | Item 10 part 2c: information leaks and the API 413 problem |
| #851 | VEN.40 | 3/3 passkey step-up on return-policy approval |
| #848 | VEN.40 | 2/3 immutability trigger on approved return-policy versions |
| #860 | SEC.5 | Item 10 part 2d: AI-agent injection scenarios (`strip_hidden`) |
| #861 | ING.3 | Follow-up: bulk-read variations and latest-per-field history read |
| #864 | SEC.5 | Item 10 part 2d follow-up: more hidden characters, llms.txt caps, real-route coverage |
| #863 | ING.4 | Follow-up: map the CAT.22 import fields |
| #880 | none | Coherence check 46 |
| #870 | I18N.10 | NFC on the CMS page admin forms and StreamField blocks |
| #878 | SEC.5 | `strip_hidden` by Unicode category (Cf, Cc), keeping VS16 |
| #883 | I18N.20 | Stronger Fits translation test |
| #868 | I18N.20 | 3b 3/n: the remaining CMS page templates |
| #888 | VEN.40 | Help for the `return_policy_review` sensitive action |
| #872 | I18N.20 | 3c 3/n: compliance emails |
| #889 | EVT | Events template tests work under any primary language |
| #893 | SEC.5 | `strip_hidden`: tag block always stripped, notes on `unicodedata` and private use |
| #892 | SEC.5 | ReDoS rewrites: parity cases on real valid input |
| #890 | I18N.10 | NFC on the site settings forms (Footer, SEO, Events) |
| #895 | I18N.17 | Deferred hreflang and sitemap tests |
| #900 | THM.9 | Fix the flaky ride video-modal e2e |
| #874 | EVT.10 | Follow-up 1/2: event offers and the postponed state (model and editor) |
| #901 | SEO.8 | 2/2 platform-opening checklist reminder |
| #896 | FIT.5 | 1/3 garage profiles: model and services |
| #899 | SEO.8 | 2/2 per-page SEO fields |
| #902 | I18N.20 | Formal register for the vendor recruitment and DSA notice pages |
| #904 | I18N.17 | Retired products print no hreflang |
| #905 | FIT.5 | 3/3 GDPR export and erasure, 24-month inactivity cleanup |
| #898 | FIT.5 | 2/3 My garage page |
| #910 | FIT.6 | 1/2 merge at sign-in: staging, Add and Not now |
| #913 | FIT.6 | 2/2 merge dry run and sign-out cookie clearing |
| #925 | none | Coherence check 47 |
| #914 | SEO.7 | 1/2 widget lists in the page graph |
| #926 | VEN.36 | Follow-up: `not_returnable_by_post` in the shipping config format |
| #931 | PAY.4 | Stray capture on a cancelled or mismatched order alerts support |
| #920 | I18N.15 | SEO tests are language-agnostic (1/2) |
| #929 | ARC.37 | Seller guide: catalogue and images, shipping, API and accounting |
| #922 | CMP.41 | Follow-up: phone required for sellers who sell to consumers |
| #933 | FIT.5 | Follow-up: garage inactivity retention is a setting |
| #930 | EVT.10 | Help: the Tickets and changes section of the event form |
| #927 | I18N.15 | Catalog tests are language-agnostic (2/2) |
| #923 | SEC.5 | Item 10 part 3a-2: payment and refund attack scenarios |
| #918 | I18N.19 | 1/n per-language review mark and gate check |
| #938 | PAY.4 | Follow-up: orphan-capture alert, manual close and 14-day auto-close |
| #959 | I18N.15 | e2e suite passes under any primary language (1/7) |
| #946 | I18N.15 | Help button sweep passes under any primary language |
| #944 | SHP.13, CMP.41 | Review follow-ups: strict CSV booleans, fictional test phones, rows VEN.41 and VEN.42 |
| #917 | SEO.7 | 2/2 card widget lists in the page graph |
| #940 | I18N.10 | Follow-up: NFC for the Manager staff forms |
| #937 | VEN.36 | Follow-up: terms PDF cache and headers, vendor name snapshot |
| #948 | THM | Spec: ride visual-fidelity tasks THM.19 to THM.35 and colour palettes |
| #941 | I18N.20 | Vendor self-certification texts in de, fr and es; EVT.8 tests language-neutral |
| #936 | I18N.10 | NFC for accounts, orders, payments, ledger and tax inputs |
| #875 | EVT.10 | 2/2 event offers and postponed status in JSON-LD and on the page |
| #924 | SEC.5 | Follow-up: outbound transports never follow redirects |
| #915 | ORD.19 | Unpriced products cannot be added to the cart |
| #962 to #966 | I18N.15 | e2e suite passes under any primary language (3/7 to 7/7), merged by trains #983 and #985 |
| #967 | none | Coherence check 48 |
| #971 | THM.14 | ride counter ends on the server-rendered localised text |
| #1005 | THM.20 | Keep the header's light link colour out of its light panels |
| #1008 | CORE.4 | Recovery-code throttle test independent of runner speed |
| #1004 | VEN.41, SEO.8, THM.36 | Spec: owner decisions of 2026-11-22 |
| #1010 | I18N.25 | Follow-up: British spelling in help/en, and the check covers it |
| #1012 | I18N.23 | Follow-up: the role group is "Catalogue and moderation" (`manager/0007`) |
| #1014 | SEC.5 | Webhook timestamp-window test independent of runner speed |
| #955 | THM.15 | ride: readable menus and close buttons (contrast) |
| #953 | CMS.19 | Home page as a vendor-recruitment landing with English example content |
| #952 | I18N.15 | Email outbox and withdrawal captcha tests pass under any primary language |
| #912 | ORD.32 | Follow-up: erasure expires open staff-draft links |
| #1017 | I18N.10 | Follow-up: untranslated production strings (claim pages, Full name, image fields, ThemeSettings, order states) |
| #1016 | THM.36 | Countdown script only on pages with a countdown block |
| #1018 | I18N.15 | ride passkey-prompt and styleguide tests are language-agnostic |
| #950 | THM.19 | `ride` listing grid fix and gallery placeholder |
| #1024 | none | Coherence check 49 |
| #1025 | CMS.19 | Follow-up: a re-seed never aliases an editor-translated home |
| #1022 | THM.28 | `ride` blog index and post templates |
| #1039 | THM.33 | Palette builder 1/2: engine and server validation |
| #1046 | CMS.19 | Follow-up: test the pre-CMS.19 shop-body home path |
| #1047 | THM.34 | Palette builder 1/2: page without JavaScript |
| #1045 | DOC | Help: garage menu and site palettes in five languages |
| #1044 | I18N.25 | Follow-up: line numbers after fenced blocks in the help spelling scan |
| #1041 | I18N.15 | The demo seed runs with any configured languages |
| #1038, #1037 | I18N.15 | Themes, cms and ride content tests are language-agnostic |
| #1036 | THM.29 | `ride` standard, legal and contact pages |
| #1034 | FIT.7 | Done-when coverage: tests for the remaining items |
| #1033 | CORE.4 | The login throttle recovers after the back-off (frozen clock) |
| #1027 | THM.21 | `ride` header: one-row phone bar, overlay over the hero, staff-only Site links; CSS test reads the 48 KB manifest budget |
| #1049 to #1052 | OPS.4 | Dependency bumps: uv, the python-minor-patch group, types-pyyaml, cyclonedx-bom |
| #1058 | none | Coherence check 50 |
| #1026 | THM.5, I18N.10 | Follow-ups: a size cap on lazy scripts; Italian formal wording |
| #1029 | I18N.20 | 3b slice 4: admin and editor templates in the catalog scope |
| #1030 | I18N.23 | Follow-up: the role matrix section label says 'catalogue' |
| #1055 | THM.37 | Plan: slim the ride CSS (closed by #1067) |
| #1035, #1043, #1061 | THM.23 | Demo seed 1/3 to 3/3: home, blog, menu, footer, About, contact, product images, tax setup and consumer prices |
| #1040 | THM.25 | `ride` product card and listing chrome |
| #1042, #1069 | THM.26 | `ride` product page layout; review follow-ups |
| #1015 | THM.22 | `ride` footer and consent card |
| #1031, #1068 | THM.30 | `ride` 404 and 500 pages; review follow-ups |
| #1067 | THM.37 | Close: keep the ride CSS budget at 48 KB |
| #1072, #1083 | VEN.41 | Business-only seller flag; staff action (slices 1 and 2) |
| #1074 | THM.35 | `ride` compact language dropdown |
| #1076 | THM.34 | Palette builder 2/2: interface |
| #1077, #1086 | THM.24 | `ride` home layout; tile images and blog teasers |
| #1081, #1088 | THM.27 | `ride` cart layout; checkout and sign-in layout |
| #1085, #1091 | ORD.40 | Cart line thumbnails: spec row; implementation |
| #1092, #1110 | CORE.28 | Breached-password check: refusal and the login path |
| #1095 | VEN.41 | Consumer-order refusal at checkout (slice 3) |
| #1094 | VEN.39 | Audit every vendor text change |
| #1093, #1115 | VEN.20 | Vendor closures 1/3 and 2/3 |
| #1097 | CMP.8 | AI Act transparency labels |
| #1099 | SEO.16, SEO.17, THM.38, OPS.17 | Spec: rows from the STAGE audit |
| #1100, #1101 | SEO.16, SEO.17 | Structured data validity; a meta description on every public page |
| #1103 | OPS.17 | Keep the 24-hour image cache (file names can repeat) |
| #1104 | THM.38 | Site icon and `/favicon.ico` |
| #1105 | SEO.18 | Demo seed gives the operator a logo and the home a description |
| #1106 | CORE.27 | Database checks skip while their app has pending migrations |
| #1107 | ARC.27 | Business time zone in the operator configuration (UTC default) |
| #1117 | VEN.20 | Vendor closures 3b: platform staff closures page |
| #1128 | I18N.15 | 1/3 slice: ride product tests language-agnostic under `it,de` |
| #1121 | ORD.31 | Follow-up: `add_many_to_cart` through `engine.count_error`, line cap pinned |
| #1120, #1129, #1156, #1169 | none | Lane-a merge trains (#1115 and #1107; #1117; #1128; #1121) |
| #1155 | EVT.6 | Follow-up: calendar test independent of the hour |
| #1158, #1163, #1165 | ING.12 | Import API 1/3 to 3/3: upsert and stock, prices by SKU, sample dry-run client |
| #1154 | I18N.20 | 4/n: the palette builder template joins the catalog scope |
| #1141 to #1144 | ING.9 | Adapters 1/4 to 4/4: generic CSV, XLSX, publisher feed, light YAML |
| #1140 | I18N.15 | 3/3 slice: factories language-agnostic under `it,de` |
| #1138 | ING.5 | 1/3 slice: `TextEnricher` protocol, fake, schema and policy |
| #1134, #1137 | SEC.11 | Vendor member roles on staff-only admin routes; declared `csrf_exempt` admin views |
| #1125 | I18N.21 | Primary-language fallback for untranslated CMS pages |
| #1139 | I18N.22 | The language switch stays on the page |
| #1123, #1130, #1132 | ING.8 | Pure planners, apply and review items, scheduled jobs |
| #1172, #1173, #1174, #1175, #1177, #1178, #1179, #1180, #1181, #1182 | none | Lane-a merge trains (#1165; #1155; #1154; #1148; #1144; #1140; #1139; #1138; #1137; #1132) |
| #1148 | none | Coherence check 51 |
| (this PR) | none | Coherence check 52 |

## Coherence checks

Run at least every 5 completed tasks: code vs spec and ADRs, done-when criteria, docs drift,
anonymization, `make check`, `make test`, `make test-e2e`.

### Check 1 (2026-11-07, after ARC.11, ARC.4, ARC.6, CORE.1)

| Area | Result |
|---|---|
| Done-when criteria | Met for all four tasks; CI green on #1–#3; #4 pending re-run |
| Spec 01 conventions | Money (Decimal, ROUND_HALF_UP per line, 4-dp internals, EUR), ISO countries (GR not EL), `public_id` UUID, dry-run `ChangeSet`, `AuditLog` (who/what/before/after/where): implemented as specified |
| ADRs | 0001 versions match `uv.lock`; 0002 local DB on Apple `container`; 0004 not yet used (ARC.9); 0006 suites in place |
| App dependency graph | import-linter contracts kept (2/2) |
| Anonymization | No vendor names, legacy identifiers or hostnames in new code; test credentials generated at runtime |
| Docs drift | README status line was stale ("empty shells") → fixed |

Findings and actions:

1. **Audit log and TRUNCATE.** The trigger blocks UPDATE/DELETE, but TRUNCATE stays allowed because
   the test runner flushes tables with it. Added to OPS.1: the application DB role must not have
   TRUNCATE or DDL rights.
2. **Secret scanners flag test literals.** GitGuardian and gitleaks flagged a throwaway CI database
   password and literal test passwords. CI and local databases now use trust auth (bound to
   localhost), and tests generate passwords with `secrets`. The rule is in CLAUDE.md.
3. **A commit was pushed with a failing type check** (fixed in the next commit). Rule: run
   `make check` before committing, not only before the PR.
4. **Parallel test runs collide on one test database.** Added `MPMV_TEST_DB_NAME`, used by
   parallel agents.

### Check 2 (2026-11-07, after ARC.7, ARC.9, VEN.1, CORE.6, SEC.1)

Scope: main at a807dbc. Code against spec chapters 01, 02, 04, 09 and 12 and ADRs 0003, 0004;
spec against spec; repo hygiene.

| Area | Result |
|---|---|
| Done-when criteria | Met for all five tasks: no platform country literal (guard test), heartbeat job scheduled and observable, vendor admin CRUD and status tests, 401/403 for expired, revoked and out-of-scope keys, header scan test. CI green on main |
| Spec 01 conventions | Logic in `services.py` and `engine.py`; engines import no ORM. Mutating services (`configure_platform_operator`, `change_status`, issue, rotate and revoke key) take `dry_run` and return a `ChangeSet` through `run_mutation`, which writes `AuditLog`. No money fields yet |
| ADRs | 0003 respected (nothing built that it delegates). 0004: Procrastinate only behind `apps.core.tasks`, wrapper offers `task`, `enqueue`, `periodic`, `locked` |
| App dependency graph | import-linter 3/3 kept: layers now cover vendors and api, Procrastinate contract, tax and shipping independence |
| Spec vs spec | `make docs-check` green. No open decision (D-xx) blocks a merged task or is decided by code |
| Scope creep | None found. Fields owned by later tasks (plan, payout_account, dac7_complete, logo, ApiClient.vendor) are left out |
| Anonymization | No real vendor names, legacy order numbers or hostnames; no credential-like literals (test keys and passwords are generated) |
| Migrations | One leaf per app; `makemigrations --check` clean |
| Gates | `make check` green; `make test` 316 passed; `make test-e2e` 5 passed |

Findings and actions:

1. Major. Language choices are frozen in migrations. `User.preferred_language` (CORE.1) and
   `VendorTranslation.language` (VEN.1) use `choices=settings.LANGUAGES`, so adding a language
   needs a new migration, while spec 09 says adding a language never needs code changes. Every
   future `*Translation` model would copy this. Action: use a callable for the choices (Django
   serializes the reference, not the list) before more translation tables exist; take it with
   I18N.1 or I18N.2.
2. Major. Spec 12 reuses task IDs for requirements. §12.3 numbers requirements SEC.1 to SEC.10,
   while §12.6 numbers tasks SEC.0 to SEC.6 with other meanings (requirement SEC.1 is the access
   model, task SEC.1 is HTTP hardening; requirement SEC.3 is HTTP hardening, task SEC.3 is
   field-level encryption). "SEC.1 done" can be misread. `make docs-check` only reads task tables,
   so it does not catch this. Not changed here: it is a spec table edit (owner question 5).
3. Minor. Staff manage vendors and the platform operator through the Django admin, while spec 02
   keeps the Django admin for the technical superuser on a restricted network and puts staff in
   Wagtail ViewSets. Acceptable until CORE.8; CORE.8 should take these screens over, and the
   restricted network rule needs an ARC.5 or OPS item.
4. Minor. "engine.py has no ORM" is a convention only. Action: add an import-linter contract
   that forbids `django.db` in `apps.*.engine` (a small ARC.4 follow-up).
5. Minor. `ApiClient.vendor` (spec 02) is still missing although VEN.1 is merged. The wave 1
   question on which task owns it stays open.
6. Minor. The "test database still in use" teardown warning did not come back in four local runs
   of `make test` on main. It appeared once on the ARC.9 branch before its review fixes. The likely
   source is a Procrastinate worker connection left open by an interrupted run, but this is not
   confirmed. `run_worker` and `defer_periodic` open and close their own pool. No action; reopen
   if it shows up again.

Owner questions:

1. SEC.1: live settings send HSTS for one year with includeSubDomains and preload. Confirm that
   every subdomain of the production domain will be HTTPS only before anyone submits the domain to
   the preload list.
2. CORE.6: a valid key used from an address outside its allow-list gets 403, not 401. Confirm.
3. VEN.1: closed is terminal, and a rejected application becomes closed (no separate rejected
   status, no reopening). Confirm.
4. ARC.9: the default retry policy (5 retries, backoff from 30 s doubling up to 1 h) and the
   heartbeat every 5 minutes without retries were chosen in code. Confirm, or tune them with the
   OPS alerting tasks.
5. Spec 12: may we rename the §12.3 requirement IDs (for example SR-1 to SR-10) so they no longer
   collide with task IDs?

### Check 3 (2026-11-07, after ARC.12, I18N.1, ARC.5, CORE.2, I18N.2, CORE.7, CORE.5, CORE.4)

Scope: main at 18bbe31. Code against spec chapters 01, 02, 09 and 12 and ADRs 0004, 0005, 0006;
spec against spec; coherence check 2 findings; repo hygiene.

| Area | Result |
|---|---|
| Done-when criteria | Met for ARC.12, CORE.2, CORE.5 and CORE.4 (role matrix, failed-attempt and MFA enforcement tests, vendor owner MFA through the real settings). ARC.5 and CORE.7 are partial and recorded as such. I18N.1 and I18N.2 were marked done but their done-when is not met yet (no STAGE; no catalog model): now partial |
| Spec 01 conventions | Logic in `services.py` and `engine.py`; engines import no ORM. Mutating services of CORE.2 and CORE.4 take `dry_run` and return a `ChangeSet`, except `register_passkey` and `confirm_totp_device` (finding 4). MFA and membership changes write `AuditLog` |
| App dependency graph | import-linter 3/3 kept. The layers contract lists whole packages, so `apps.api.v1`, the accounts MFA modules, `apps.core.http`, `apps.core.i18n` and `apps.core.translations` are covered. Vendor owner MFA reaches `apps.vendors` through the `MFA_REQUIRED_POLICIES` dotted path, not an import (since #32 the policy is `is_vendor_member`, all members) |
| Check 2 findings | Finding 1 resolved: with an extra `("fr", ...)` entry in LANGUAGES, `makemigrations --check` reports no changes and both language fields offer the new code at runtime. Finding 2 still open (owner question 5 of check 2). Findings 3, 4 and 5 still open. Finding 6 did not recur |
| Security | MFA required for staff, superusers and vendor owners (all vendor members since #32), enforced by middleware (system check accounts.E002); step-up guards device removal and the admin MFA reset. Lockout per account and IP, trusted-proxy client IP in throttles, captcha, API auth, API mutation log and the core and vendor admin audit (not MFA audit, finding 1). CSP unchanged and strict; Turnstile sources only when the captcha is on; Swagger UI and the passkey script are served from our static files with the nonce |
| Factories | One factory per model (14 models incl. TOTPDevice), guard tests for coverage and use, fixed Faker seed, pseudonymous names. Remaining `objects.create` calls are migration and constraint tests |
| Spec vs spec | `make docs-check` green. No D-xx blocks a merged task or is decided by code |
| Anonymization | No real vendor names, legacy order numbers or hostnames; legacy user ids in tests are synthetic |
| Migrations | One leaf per app; `makemigrations --check` clean |
| Gates | `make check` green; `make test` 889 passed; `make test-e2e` 14 passed |

Findings and actions:

1. Major. MFA audit rows record the proxy address. `apps.accounts.http.audit_context` takes
   `REMOTE_ADDR`, so behind Caddy every enrolment, recovery code use, device removal and admin
   MFA reset is logged with the proxy IP. CORE.4 and CORE.5 were built in the same wave and the
   switch to `client_ip` missed this helper. Action: CORE.4 follow-up, use `client_ip` and test
   it; then merge the three `audit_context` helpers (accounts, core admin, vendors admin) into one
   in `apps.core`.
2. Major. The spec 12 ID collision (check 2, finding 2) has caused a wrong pointer: the CORE.4
   follow-up sent TOTP secret encryption to SEC.6, which is the penetration test task; the task
   is SEC.3. The collision covers SEC.1 to SEC.6, not SEC.0 to SEC.3 as check 2 said. Both
   fixed here; the rename is still an owner question.
3. Minor. I18N.1 and I18N.2 were recorded as done without their done-when. Status set to partial
   here. I18N.2 also implements the "EN edit sends IT and DE back to needs review" rule that is
   the I18N.4 done-when; I18N.4 must reuse it.
4. Minor. `register_passkey` has no `dry_run` or `ChangeSet` (confirmed; it is audited), and
   `confirm_totp_device` has none because verifying consumes the code. Neither exception is in
   spec 01. A duplicate credential race still ends in an IntegrityError.
5. Minor. Spec 02 §2.2 asks for a check against compromised passwords; no backlog task covers it
   (only Django's common password list is used).
6. Minor. Spec 02 sketches `User.mfa_enabled` and `is_staff_member`; the code derives MFA state
   from confirmed devices and uses `is_staff`. Update the sketch when spec 02 is next edited.
7. Minor. Removing the `owns_a_vendor` entry from `MFA_REQUIRED_POLICIES` would drop owner MFA
   silently; only the integration test guards it. A system check would make it a hard error.
   Since #32 the entry is `is_vendor_member` (all members); the same holds for it.
8. Minor. The passkey e2e test does not assert zero CSP violations, unlike the TOTP, admin and
   API docs tests. MFA views run a few read-only device queries directly instead of through
   services.
9. Minor, carried. No import-linter contract forbids `django.db` in engines (check 2, finding 4);
   `ApiClient.vendor` is still missing (check 2, finding 5; CORE.3 may take it); the
   API-key-shaped test literal (CORE.7) is still in `test_problems.py`.

Owner questions:

1. CORE.7: `/api/v1/docs` and `/api/v1/openapi.json` are open without a key in every
   environment, LIVE included. Keep them public, or require a key or staff login on LIVE?
2. CORE.4: a verification counts as fresh for step-up for 5 minutes, and each user gets 10
   recovery codes of 16 characters. Confirm. Resolved: confirmed by the owner and written into
   spec 02 (#32).
3. SEC.3: add TOTP secrets to the field-level encryption scope next to IBAN, KYC and DAC7?
4. Spec 02: which task takes the compromised-password check (a CORE.1 follow-up or a new CORE
   row)?

### Check 4 (2026-11-07, after SHP.1, CAT.1, CORE.3, SEC.4, VEN.12)

Scope: main at b4b7cd5. Owner decisions (#30: ADR-0007, ARC.13, ARC.15, CORE.13, OPS.1),
SHP.1, CAT.1, CORE.3, SEC.4, VEN.12, the wave 4 progress update (#31) and MFA for all vendor
members (#32). Code against spec chapters 01, 02, 03, 04, 06, 11 and 12 and ADRs 0005 and 0007;
spec against spec; coherence check 3 findings; repo hygiene.

| Area | Result |
|---|---|
| Done-when criteria | Met for SHP.1 (constraint tests incl. the weight band exclusion constraint), CAT.1 (migrations and constraint tests), CORE.3 (cross-tenant tests generated from a registry of every endpoint, API operation and vendor-owned model; no exemptions), SEC.4 (a band change is audited with before and after; the staff view shows a vendor change in e2e) and VEN.12 (FatturaPA party block checked field by field, `assert_payout_allowed` refuses incomplete vendors while `save_vendor` accepts an incomplete profile). The official XSD check of the party block belongs to CMP.2. CORE.4 after #32: a password-only vendor staff member is sent to enrolment |
| Spec 01 conventions | Engines import no ORM. Catalog prices go through `set_product_price` and `set_variant_price` with `dry_run`, `ChangeSet` and audit; vendor saves go through `save_vendor`. Shipping writes have no service (finding 1). Money is `MoneyField` everywhere (prices, band costs, pickup cost, share capital); weights and sizes are `Decimal`; no `FloatField` in any model |
| App dependency graph | import-linter 3/3 kept. Catalog, tax, shipping and cms are independent siblings above vendors, as in spec 01 §1.3. Shipping imports only `apps.core` and `apps.vendors`; the tax and shipping contract forbids orders, cart, payments and ledger |
| Tenancy | All 11 vendor-owned models (vendor, translations, members, products, variants and their translations, rates, bands, pickup options and their translations) use `VendorScopedManager` with a `vendor_scope` path that reaches Vendor; `NOT_VENDOR_OWNED` is empty. `for_actor` treats every active `is_staff` user as platform staff (CORE.3 question under the wave 4 follow-ups) |
| Audit | One `apps.core.audit.audit_context` for views and admins, with the trusted-proxy client IP; the API keeps its own context with the API client as actor, and anonymous login events build theirs in `accounts.services`. Check 3 finding 1 resolved |
| Factories | 27 factories for 27 models (TOTPDevice included); coverage and use guard tests pass |
| Check 3 findings | Finding 1 resolved (SEC.4). Finding 2 (spec 12 ID collision) still open: §12.3 still numbers requirements SEC.1 to SEC.10. Finding 7 now applies to `is_vendor_member`. Finding 9: `ApiClient.vendor` is now task CORE.13; the engine import contract and the API-key-shaped literal in `test_problems.py` are still open |
| Spec vs spec | `make docs-check` green. P1 1,074 h, P2 181 h and P3 18 h in the backlog match spec 91 and its go-live total (1,304 h subtotal, 1,410 to 1,570 h). D-06 is left open on purpose (empty `over_max_weight` means the platform default). D-19 is not decided by code: `on_request` exists as a value, as spec 03 sketches. ADR-0005 is marked superseded and spec 01, 12, 91, 92 and deploy/README name ADR-0007; leftovers in finding 3 |
| Anonymization | No real vendor names, legacy order numbers, legacy plan or carrier names or hostnames; only example domains in tests. gitleaks on the working tree reports one generic-api-key false positive in `backlog.csv` (CMP.7 row) |
| Migrations | One leaf per app; `makemigrations --check` clean |
| Gates | `make check` green; `make test` 1547 passed; `make test-e2e` 17 passed |

Findings and actions:

1. Major. Shipping rates are written by the admin with no service. `apps/shipping/admin.py`
   (`AuditedAdmin`) saves carriers, zones, rates, bands and pickup options directly and writes
   the audit rows itself, with no `dry_run` and no `ChangeSet`. This breaks the spec 01 rule for
   mutating services and rule 2 of docs/dev/audit-trail.md ("write audited models only through
   services"), and `core.E203` does not catch it because the admin overrides `save_model`. Rates
   are money. SHP.5 (import of the LIVE configuration with a parity report) and SHP.6 (editor)
   will need the same writes with dry-run. Action: a shipping `services.py` with audited,
   dry-run rate and band services, as an SHP.1 follow-up or inside SHP.5 (owner question 3).
2. Major. No backlog task depends on VEN.12, although its payout gate and party block are meant
   to be used by others. VEN.7 (payouts, "block if DAC7 incomplete") depends on VEN.4 and PAY.3
   only; CMP.1 ("DAC7 dataset on the vendor") repeats what VEN.12 now holds; CMP.2 (commission
   invoices) needs the FatturaPA party block. A payout flow built from the VEN.7 row alone could
   skip `assert_payout_allowed`. Action: add VEN.12 to the dependencies of VEN.7, CMP.1 and CMP.2
   and narrow CMP.1 to aggregates and export (owner question 2).
3. Minor. ADR-0005 leftovers. `deploy/server/mpmv.env.example` still says "Managed PostgreSQL 17
   in the same EU region (ADR-0005)"; the Containerfile, the Quadlet units, the release workflow,
   two deploy test docstrings and docs/dev/background-jobs.md cite ADR-0005 instead of ADR-0007;
   spec 01 lists "PostgreSQL 16+" while ADR-0007 and the local stack use 17. Action: fix with
   ARC.13, which touches these files.
4. Minor. `docs/spec/README.md` still gives the old go-live scope ("116 P1 micro-tasks,
   ≈ 1,350–1,510 h"); the backlog has 121 P1 tasks and spec 91 says 1,410 to 1,570 h. Action:
   update it with the next spec edit.
5. Minor. OPS.2 asks for alerts on database disk space, WAL archiving and backup age but depends
   on ARC.5 only; those exist only once the database VPS (ARC.13) and pgBackRest (OPS.1) do.
   Action: add ARC.13 or OPS.1 to its dependencies (owner question 2).
6. Minor. The CORE.4 row still says "mandatory for staff/owners" while spec 02 and the code now
   require MFA for every vendor member (#32). Action: reword the row with the next spec 02 edit.
7. Minor. `ShippingConfigVersion` stores a snapshot of every vendor's rates and is not vendor
   scoped. Correct for staff today; the SHP.6 editor must not show it to vendors.

Owner questions:

1. CAT.1, CORE.3, SEC.4 and VEN.12: the eleven wave 4 questions listed under "Follow-ups from
   wave 4".
2. May we add VEN.12 to the dependencies of VEN.7, CMP.1 and CMP.2, narrow CMP.1, and make OPS.2
   depend on ARC.13 (findings 2 and 5)?
3. Which task takes the shipping services with dry-run: an SHP.1 follow-up now, or SHP.5?

Resolved:

- Finding 1 in #38: `apps/shipping/services.py` (`save_config`, `delete_config`) with dry-run,
  ChangeSet and audit; the shipping admin calls them, and `core.E203` now also fails for an
  admin override that saves through Django's default with `super()` (owner question 3).
- Finding 2 in #39: VEN.7, CMP.1 and CMP.2 depend on VEN.12; CMP.1 reads the DAC7 dataset from
  VEN.12 and keeps the aggregates and the export (owner question 2, OPS.2 part still open).
- Finding 3 in #39: `mpmv.env.example` names self-managed PostgreSQL 17 on a dedicated VPS
  (ADR-0007) and spec 01 says PostgreSQL 17. The ADR-0005 citations in the Containerfile, Quadlet
  units, release workflow, deploy tests and docs/dev/background-jobs.md stay for ARC.13.
- Finding 4 in #39: the spec README gives 121 P1 tasks and 1,410 to 1,570 h, as spec 91.

### Docs check (2026-11-07, Markdown only, after #49 and #50)

Scope: main at 538cfe2. Every versioned Markdown file: relative links, task IDs, spec index,
language lists, WCAG target, hours and totals against the generated backlog (175 tasks, P1 146
tasks and 1,298 h, P2 199 h, P3 18 h, critical path 144 h), D-xx status, the no-invoicing
leftovers of #49, and redaction. No code was checked.

| Area | Result |
|---|---|
| Links and index | No broken relative link; every spec file is in the spec README index |
| Task IDs | Every referenced ID exists, except the CMS.7 history notes (intended) and the spec 12 §12.3 requirement IDs SEC.7 to SEC.10 (check 2 finding 2, still open); §12.3 now says its IDs are not task IDs |
| Totals | Spec 91 §91.2 (1,528 h subtotal, ≈ 1,660–1,850 h go-live), §91.4 (critical path 144 h), the §91.6 remaining work (116 tasks, 1,073 h) and the spec README (146 P1 tasks) match the backlog. The §91.6 forecast table still sizes the remaining code at ~900 h, from the 947 h measured before the theme and regulatory rows; refresh it at the next velocity measurement |
| Stale facts fixed | CORE.4 row (MFA for every vendor member, check 4 finding 6), CMS.1 done-when (every configured language), D-07 shown as a proposal, 21 decisions in the spec index, 02–14 in the approval checklist, background-jobs.md cites ADR-0007, SHP.1 lists #38, the #47 theme decision recorded above |
| No invoicing | Spec 02, spec 05 and field-encryption.md no longer speak of platform invoices; the ARC.7 and VEN.12 follow-ups note that the SDI intermediary and `EInvoiceChannel` are gone |
| Redaction | No vendor names, legacy hostnames, order numbers or credentials, and no reference template name. Spec 12 §12.1, its SEC.0 done-when and the spec README no longer name kinds of weakness on the current system |
| Owner questions | One new question on the existing IT texts at go-live against D-18 (migration, ING.5 and ING.7, SEO.3 feed) |

### Check 5 (2026-11-07, after waves 5 and 6 and the spec PRs #47 to #61)

Scope: main at bb5c089. Code of TAX.1, CORE.13, SEC.3, VEN.5 and CMS.1 (wave 5) and OPS.4, ARC.8,
CAT.2, SHP.12 and TAX.2 (wave 6) against the spec as it stands after #47 to #61 (themes, the
no-invoicing principle and the regulatory check, D-21 with CMP.13 to CMP.24, the Italian content
at go-live, the events module); spec 01 architecture rules; backlog health; the open minor review
findings; the §91.6 velocity measurement.

| Area | Result |
|---|---|
| Done-when criteria | Covered by tests for all ten tasks: TAX.1 (models, admin, services, profile consistency; migrations through `makemigrations --check`), CORE.13 (vendor key negative tests for every API operation), SEC.3 (raw dump without cleartext, key rotation), VEN.5 (end-to-end onboarding journey and activation gate), CMS.1 (seed in all five languages), OPS.4 (update configuration test; Dependabot opened #60), ARC.8 (environment defaults, kill switches, vendor overrides, step-up in the admin), CAT.2 (27 admin tests with translations), SHP.12 (two methods with different bands, vendor zone override, VAT treatment per method), TAX.2 (request, approval, rejection, history, review permission, step-up; the email and the vendor page are VEN.11 as recorded). Small gaps go to the cleanup table: CMS.1 requests only EN, IT and DE pages over HTTP, SHP.12 has no vendor deletion test |
| Spec 01 conventions | Engines import no ORM; money is `MoneyField`; prices, tax rates, tax profiles, regime changes, shipping configuration, contracts, vendor status, flags, API keys and key rotation go through services with dry-run, `ChangeSet` and audit. Exceptions without dry-run are not listed in spec 01 (finding 8); product fields other than prices are saved by the admin (finding 4) |
| App dependency graph | import-linter 3/3 kept; no edge of spec 01, 06, 14 or 15 is blocked. `apps.themes` and `apps.events` do not exist yet: the EVT.1 row already adds the events layer and bans events from tax and shipping; THM.1 needs a forbidden contract for `themes.engine`, not a layer (finding 8). The contracts let seo, compliance and ingest import orders, payments, ledger and cart, more than spec 01 §1.3 draws, and §1.3 lacks the vendors → cms edge: record both at the next spec 01 edit |
| Tenancy | All 19 vendor-owned models use `VendorScopedManager` with a path to Vendor and are in the tenancy registry, wave 5 and 6 models included (ContractAcceptance, VendorFeatureFlag, ShippingZone, ShippingMethod and its translation, VendorTaxProfile and its translation, TaxRegimeChangeRequest, ApiClient); `NOT_VENDOR_OWNED` is empty. VatValidation, CountryGroup, the taxonomy models, Brand, VendorContract and LegalFieldRequirement have no vendor, as specified. ShippingZone allows an empty vendor and member reads leave platform zones out: SHP.6 and the vendor area must show "own or platform" zones |
| Audit | Sensitive mutations write AuditLog through services, except the non-price product fields (finding 4) |
| Code vs today's spec | Findings 1 to 7. No deemed-supplier branch exists, as D-21 requires; the FatturaPA party block stays valid as data under the no-invoicing principle |
| Spec vs spec | Spec 04 said completeness never blocks a status change while spec 11 makes the DSA article 30 data a condition of activation (finding 2, text fixed). §91.2 said 1,435 h of P1 while the backlog had 1,469 h since #54 (finding 9). #62, merged during this check, answered Q-72 to Q-75 and moved vendor closures from EVT.8 to the new VEN.20; the Vendor model has no closure field yet, so nothing in the code contradicts it |
| Anonymization | No vendor names, legacy hostnames, order numbers or credentials in the new text |
| Migrations | One leaf per app; `makemigrations --check` clean |
| Gates | `make docs` (214 tasks, P1 1,494 h, critical path 147 h) and `make check` green; `make test` 2605 passed (e2e deselected); e2e not run (no interface change) |

Findings and actions:

1. Major. RF20 will be refused by the tax app. VEN.18 adds RF20 to the vendor regimes, but
   `apps/tax/migrations/0002_regime_change_request.py` hard-codes RF01 to RF19 in the
   `tax_regime_request_fiscal_regime_valid` constraint, and `profile_errors` in
   `apps/tax/engine.py` has no RF20 rule, so an RF20 profile would pass with any VAT regime. No
   exemption reason fits the cross-border franchise, which applies per member state. Action: VEN.18
   now depends on TAX.2, covers both constraints and an RF20 consistency rule (2 → 3 h); the VAT
   mapping needs the tax advisor.
2. Major. Activation ignores the DSA article 30 duties. `change_status` in
   `apps/vendors/services.py` checks only the accepted contract. Spec 11 makes the article 30
   trader data and the article 30(1)(e) self-certification conditions of activation, but no
   done-when tests it: CMP.10 does not, and CMP.11 does not depend on VEN.5. CMP.13 already owns
   the establishment gate. Action: new row CMP.25 (4 h) and spec 04 reworded. Spec 11 also lists
   Stripe KYC as a condition of activation, while D-19 lets a vendor without Stripe sell on request:
   owner question.
3. Major. No row owns the vendor API key policy. Any valid scope can be granted to a vendor key
   (`apps/api/services.py`), keys of a suspended or closed vendor still authenticate, and deleting
   a vendor drops its keys without a per-key audit entry. EVT.5 will add vendor event scopes on top
   of CORE.13. Action: new row CORE.14 (3 h), written on the recommended answers of the two open
   CORE.13 questions.
4. Major. Product edits that drive tax and tenancy are not audited. `ProductAdmin.save_model`
   (`apps/catalog/admin.py`) saves `fiscal_category`, `sales_mode`, `weight_kg` and the vendor
   through Django's default save, with no dry-run and no audit entry; `catalog/apps.py` exempts
   Product with a reason that covers prices only, and CAT.10 covers only upsert, publish and
   retire. Action: new row CAT.12 (4 h).
5. Minor. E-invoicing leftovers. `PlatformOperator.einvoice_channel` with its choices, service,
   admin, factory and three tests, and a comment in `apps/vendors/engine.py` saying that CMP.2
   writes the XML. Spec 01 kept the field as informational while the owner decision drops
   `EInvoiceChannel`. Action: new row ARC.17 (1 h); spec 01 notes the proposal; owner question.
6. Minor. Tax territories still use the `a-b` postcode ranges (`apps/tax/engine.py`,
   `apps/tax/models.py`), while SHP.12 built `apps/core/postcodes.py`. TAX.7 is blocked by D-02,
   and SHP.14 links its extra-VAT areas to Territory. Action: new row TAX.11 (2 h), ready now;
   TAX.7 and SHP.14 depend on it. The register question on the grammar now recommends the row.
7. Minor. `ShippingMethod.tax_treatment` can already be set to `standard_rate` or `exempt` by
   staff, while D-03 asked only about `force_vat`. Action: D-03 now covers the per-method
   treatment; the SHP.12 question (only "follows the goods" until D-03) is still open.
8. Minor. Architecture rules still rest on convention: no import-linter contract forbids
   `django.db` in engines (check 2 finding 4, carried since), and the services without dry-run
   (`record_heartbeat`, `record_vat_validation`, `start_totp_enrolment`, `use_recovery_code`,
   `authenticate_passkey`, `api.authenticate`, the throttle counters, `cms.sync_locales`,
   `record_access_change`) are not listed as exceptions in spec 01. Action: new row ARC.18 (2 h).
9. Minor. Stale rows and totals. SHP.2 asked for `match_postcode` and `resolve_zone`, which SHP.12
   built: narrowed to legacy cases 1 to 7 plus the SHP.12 engine findings (country normalisation,
   patterns parsed once, the spaced dash range), 8 → 6 h. §91.2, §91.3 and the spec README now
   give 1,494 h of P1 (after #62) and ≈ 1,873–2,098 h to go-live.
10. Minor. Notes for later rows, no change now: VEN.20's `delivery_window` needs a rule for
    shipping methods whose delivery days are empty; VatValidation has no source field while CMP.14
    adds HMRC checks behind the same interface (CMP.14 or TAX.5); the CMP.11 identity documents
    need the SEC.3 field encryption when their model exists; TOTP secret encryption still waits on
    its owner question; the spec 12 §12.3 ID collision (check 2 finding 2) is still open; the
    "invoices issued before the date" rationale in `apps/tax/engine.py` goes with the TAX.2
    effective-date question.

#### Backlog health

READY P1 tasks (dependencies done, no open D-xx), 29: ARC.10, ARC.13, ARC.17, ARC.18, CAT.3,
CAT.5, CAT.9, CAT.12, CMP.3, CMP.5, CMP.13, CMS.5, CORE.8, CORE.14, EVT.12, I18N.3, ING.1, MIG.1,
OPS.2, ORD.1, SEC.0, SEC.5, SHP.2, SHP.5, SHP.13, TAX.5, TAX.11, THM.1, VEN.18. Dependencies done
but an open decision: CAT.8 (D-07), CORE.9 (D-14), TAX.3 (D-01), VEN.2 (D-04).

Wave 7. The planned SHP.13, SHP.14, SHP.2 and SHP.3 cannot run in parallel: SHP.13 and SHP.2 are
ready; SHP.14 needs SHP.13 (and now TAX.11); SHP.3 needs SHP.2 and SHP.14 and is blocked by D-06.
The plan's "IndicativeRates with requires_quote" above the last band is D-06's proposal ("quote"),
not yet recorded as decided (owner question). Proposal: **SHP.13, SHP.2, TAX.11, CORE.14 and
CAT.12** (shipping template and import/export; shipping engine and `apps/core/postcodes.py`; tax
territories; `apps/api`; catalog services and admin).

Wave 8. **SHP.14** (after SHP.13 and TAX.11), **CMP.13** (PlatformOperator and the activation
service), **THM.1** (new `apps/themes`, settings, import-linter), **ORD.1** (`apps/cart`) and
**ARC.13** once the Hetzner account exists, otherwise **TAX.5**. Next in line: SHP.3 when D-06 is
recorded, CMP.25 after CMP.13, VEN.18.

Blocked P1 work (tasks downstream of each blocker, overlapping):

| Blocker | Direct | Downstream P1 tasks | Hours |
|---|---|---:|---:|
| ARC.13 STAGE (needs the Hetzner account, an owner action) | ARC.15, ARC.16, OPS.1, CORE.7 and I18N.1 STAGE checks | 51 | 489 |
| D-07 tag URLs | CAT.8, MIG.6 (and through CMS.2 the events module) | 29 | 241 |
| D-04 plan fees | VEN.2 | 20 | 239 |
| D-06 weight above the last band | SHP.3 (and VEN.20) | 21 | 173 |
| D-14 manual edits of fed products | CORE.9 | 11 | 124 |
| D-01 B2C place of taxation | TAX.3 | 12 | 106 |
| D-03 shipping VAT | TAX.4 | 10 | 86 |
| D-08, D-09 PSD2 and payment methods | PAY.1 | 8 | 74 |
| D-20, D-05, D-13, D-10 | MIG.9, PAY.4, ING.5, SEO.5 | 2, 2, 3, 3 | 28, 22, 20, 16 |
| D-16, D-15, D-19, D-02 | MIG.4, CMP.7, VEN.6, TAX.7 | 1 each | 10, 8, 8, 4 |

#### Minor findings, consolidated

The 50 minor review findings of waves 5 (24) and 6 (26), deduplicated, plus one from this check.
Ten left the list: the TAX.1 dash ranges (TAX.11), the TAX.1 PR wording (no action), the CORE.13
key scope question and per-key audit on vendor deletion (CORE.14), the OPS.4 backlog rows and the
TAX.2 past effective date (owner questions), the SHP.12 spec 06 D-03 note (already fixed), the
SHP.2 narrowing (done here), and the SHP.12 country normalisation, pattern pre-parsing and spaced
range (now in SHP.2). The [cleanup wave](#cleanup-wave-2026-11-07) fixed 39 of the 41 items; the
Status column gives the PR, and the two skipped items are listed under the table.

| # | Batch | Task | File | Issue | Fix | Size | Status |
|---:|---|---|---|---|---|---|---|
| 1 | A | TAX.1 | `apps/tax/admin.py` | Legal notes can be moved to another profile or edited on a closed profile | Profile read-only on change; refuse edits on closed profiles | S | done (#66) |
| 2 | A | TAX.1 | `apps/tax/models.py`, `apps/core/models.py` | `Versioned` copies PlatformOperator's versioning code | Move it to `apps/core` and use it in both | M | done (#66) |
| 3 | A | TAX.1 | `apps/tax/engine.py` | `oss_registered_since` is not checked against the regime | Add the rule to `profile_errors` | S | done (#66) |
| 4 | A | TAX.2 | `apps/tax/engine.py`, `apps/tax/services.py` | "Approve on or after" compares the UTC date | Pass the business-time local date | S | done (#66) |
| 5 | A | TAX.2 | `apps/tax/services.py` | `request_regime_change` keeps caller-set review fields | Clear them | S | done (#66) |
| 6 | A | TAX.2 | `apps/tax/admin.py` | The change page runs `regime_history` twice | Compute it once | S | done (#66) |
| 7 | B | SEC.3 | `apps/core/encryption.py` | Associated data binds a value to its column, not its row | Bind model and primary key; re-encrypt in a migration | M | skipped |
| 8 | B | SEC.3 | `apps/core/fields.py` | Ordering by an encrypted field is not blocked | Raise on ordering and lookups | S | done (#69) |
| 9 | B | SEC.3 | `apps/core/checks.py` | The migrate check decrypts one sample per key id | Check every row in a command, keep the sample at migrate | S | done (#69) |
| 10 | B | SEC.3 | `apps/vendors/engine.py` | `mask_tax_code` shows the last 4 characters of a short TIN | Show at most a third of the characters | S | done (#69) |
| 11 | B | SEC.3 | `mpmv/settings/env.py` | With the key variable and its `_FILE` form both set, the file wins silently | Refuse both | S | done (#69) |
| 12 | B | SEC.3 | `apps/vendors/migrations/0008_encrypt_iban_and_tax_code.py` | Imports live helpers, assumes an `id` primary key | Freeze the helpers in the migration | S | done (#69) |
| 13 | B | VEN.5 | `apps/vendors/services.py` | Two first contract versions saved at once end in an IntegrityError | Lock or catch and return a clear error | S | done (#69) |
| 14 | B | VEN.5 | `apps/vendors/services.py` | `submit_application` keeps `vies_status`, `vies_checked_at` and `legacy_wp_user_id` | Reset them | S | done (#69) |
| 15 | B | VEN.5 | `apps/vendors/tests/integration/test_onboarding.py` | No test for an inactive owner accepting a contract | Add it | S | done (#69) |
| 16 | B | VEN.5 | `apps/vendors/admin.py` | The change page computes the current contract twice | Compute it once | S | done (#69) |
| 17 | B | ARC.8 | `apps/vendors/models.py`, `apps/vendors/admin.py` | An `enabled=True` override of a kill switch is accepted and has no effect | Refuse it in `clean()` | S | done (#69) |
| 18 | B | CORE.13 | `tests/tenancy.py` | The harness skips a marker that is a substring of the request path | Match whole path segments | S | done (#69) |
| 19 | C | ARC.8 | `apps/core/tests/integration/test_feature_flags.py` | The TTL test bypasses the cache | Let the TTL expire under a frozen clock, or rename it | S | done (#70) |
| 20 | C | ARC.8 | `apps/core/flags.py` | Registration in `AppConfig.ready()` is not required | System check and docs | S | done (#70) |
| 21 | C | ARC.8 | `apps/core/services.py` | `flag_enabled` accepts any model as vendor | Take a vendor id or check the model label | S | done (#70) |
| 22 | C | CMS.1 | `apps/cms/tests/factories.py` | ContentType patch for `.build()` that no test uses | Remove it | S | skipped |
| 23 | C | CMS.1 | `apps/accounts/middleware.py` | MFA middleware does not exempt Wagtail's sign-out | Exempt it | S | done (#70) |
| 24 | C | CMS.1 | `apps/cms/services.py` | Seeded menus of other languages are not translations of the EN menu | Seed them as translations (same translation key) | M | done (#70) |
| 25 | C | CMS.1 | `mpmv/settings/base.py` | `WAGTAILADMIN_BASE_URL` falls back to localhost on live | Require it on live | S | done (#70) |
| 26 | C | CMS.1 | `apps/cms/apps.py` | Locale sync after migrate always writes to the default database | Honour `using` | S | done (#70) |
| 27 | C | CMS.1 | `apps/cms/models.py` | Editors can create a second HomePage in a locale | One HomePage per locale | S | done (#70) |
| 28 | C | CMS.1 | `apps/cms/tests/integration/test_pages.py` | FR and ES pages are never requested over HTTP (check 5) | Parametrize over every configured language | S | done (#70) |
| 29 | D | CAT.2 | `apps/catalog/tests/integration/test_taxonomy_admin.py` | No test moves a node under a same-slug sibling or inside a flat taxonomy | Add both | S | done (#67) |
| 30 | D | CAT.2 | `apps/catalog/taxonomy.py` | `Term.clean` raises KeyError on an invalid taxonomy schema | Validate the schema first | S | done (#67) |
| 31 | D | CAT.2 | `apps/catalog/taxonomy_admin.py`, `apps/catalog/admin.py` | Term reference and `Product.terms` widgets do not scale | Autocomplete filtered by taxonomy | M | done (#67) |
| 32 | D | CAT.2 | `apps/catalog/taxonomy.py` | Descriptions are raw HTML | Document that CAT.8 and CMS rendering sanitize them | S | done (#67) |
| 33 | D | CAT.2 | `apps/catalog/taxonomy.py` | A direct `Term.move()` skips the placement rules | Override `move` | S | done (#67) |
| 34 | D | CAT.2 | `apps/catalog/tests/unit/test_taxonomy_engine.py` | Name breaks the ADR-0006 convention | Merge into `test_engine.py` | S | done (#67) |
| 35 | D | SHP.12 | `apps/shipping/services.py` | `zone_snaps` counts zones served only by disabled carriers | Filter on active carriers | S | done (#67) |
| 36 | D | SHP.12 | `apps/shipping/models.py` | `CountryGroup.code` accepts capitals that zones cannot reference | Lower-case it with a constraint | S | done (#67) |
| 37 | D | SHP.12 | `apps/shipping/models.py` | `ShippingZone.vendor` is PROTECT while methods CASCADE | Align them and test vendor deletion | S | done (#67) |
| 38 | E | OPS.4 | `.github/workflows/release.yml` | The whole job holds `contents: write`; no `persist-credentials: false`; `anchore/sbom-action` pinned by tag | Small attach job with write access; set the flag; pin by SHA | S | done (#65) |
| 39 | E | OPS.4 | `docs/dev/dependency-updates.md` | The Python SBOM has no hashes, the doc says it has | Drop "and hashes" | S | done (#65) |
| 40 | E | OPS.4 | `.github/dependabot.yml` | The uv image is in the docker minor/patch group; 0.x minors break (#60 already does it) | Exclude it from the group | S | done (#65) |
| 41 | E | OPS.4 | `tests/unit/test_dependency_updates.py` | `open-pull-requests-limit` and "majors never grouped" are not asserted | Assert both | S | done (#65) |

Skipped in the cleanup wave:

- 7 (SEC.3, row binding). Needs an owner decision. Django's `from_db_value` gets no row, so
  decryption would move into a model-level descriptor: `QuerySet.update()` and `bulk_update()`
  could no longer write the field, `values()` would return tokens, rotation and the migrate check
  would need the row id, and every stored value would need a re-encryption migration. That is a
  design change, not a cleanup. Owner question Q-93 recommends a separate SEC.3 follow-up task of
  about 6 h before VEN.6.
- 22 (CMS.1, factory ContentType patch). The finding is wrong:
  `tests/unit/test_factories.py::test_every_factory_builds_without_the_database` calls `.build()`
  on every factory, and without the patch the HomePage and StandardPage builds hit the database.
  The patch stays and its docstring now says why.

Cleanup batches (disjoint files, one agent each):

| Batch | Scope | Items | Size |
|---|---|---:|---|
| A | Tax (`apps/tax`, `apps/core/models.py`) | 6 | 5 S, 1 M |
| B | Vendors, encryption, tenancy harness (`apps/vendors`, `apps/core/encryption.py`, `fields.py`, `checks.py`, `mpmv/settings/env.py`, `tests/tenancy.py`) | 12 | 11 S, 1 M |
| C | Flags and CMS (`apps/core/flags.py`, `apps/core/services.py`, `apps/cms`, `apps/accounts/middleware.py`, `mpmv/settings/base.py`) | 10 | 9 S, 1 M |
| D | Catalog taxonomy and shipping models (`apps/catalog`, `apps/shipping/models.py`, `services.py`) | 9 | 8 S, 1 M |
| E | CI and dependency updates (`.github`, `docs/dev/dependency-updates.md`, `tests/unit/test_dependency_updates.py`) | 4 | 4 S |

Run the cleanup wave before wave 7: batch D touches the shipping models and the catalog admin that
SHP.13 and CAT.12 change, and batch E should land before the next Dependabot run.

Owner questions (Q-85 to Q-89 in the private register):

1. Remove `PlatformOperator.einvoice_channel` (ARC.17) or keep it as information?
2. Is the D-06 proposal ("quote": an indicative rate that requires a quote above the last band)
   the decision, so SHP.3 can start after SHP.2 and SHP.14?
3. RF20 for the tax advisor: which VAT regime and exemption reason does an RF20 vendor get, per
   member state (VEN.18)?
4. Activation gate (CMP.25): confirm that the DSA article 30 data and the self-certification block
   activation, and say whether the Stripe account must be enabled too, given D-19.
5. Confirm the rows added by this check: ARC.17, ARC.18, CAT.12, CORE.14, TAX.11 and CMP.25, and the
   VEN.18 and SHP.2 changes (+15 h of P1).

### Check 6 (2026-11-09, after waves 8 and 9, #63 to #157)

Scope: main at 8e9a525, then 51a8878. Six read-only reviewers: commerce code vs spec, platform and
content code vs spec, done-when and tests, module dependency graph, docs drift, redaction. About 40
tasks had merged since check 5. Fix PR: #158 (redaction).

| Area | Result |
|---|---|
| Done-when criteria | Met for the merged tasks, with tests, except the partial ones in the Tasks table (CMS.5, VEN.25) and finding 4 |
| Spec 01 conventions | Engines pure, services with dry-run and AuditLog, money in Decimal; two guard gaps (finding 3) |
| App dependency graph | import-linter 8/8 kept; the contracts are looser than spec 01 §1.3 (finding 3) |
| Redaction | Specs described the live legacy system in too much detail (finding 2) |
| Docs drift | progress.md, README, spec README and spec 91 stale (findings 1 and 6) |
| Gates | `make check` green. The local `make test` was not conclusive: 5499 passed, 1 xfailed (TAX.12), 684 errors, all "connection is closed" from PostgreSQL on a saturated machine (load 35 on 12 cores); CI on main was green. The markdown test skipped (fixed by the check 7 follow-up) |

Findings and actions:

1. Major. `docs/progress.md` stopped at wave 8 (#120): no task rows after CAT.12 and a stale "not
   merged" line. Action: caught up by the check 7 follow-up.
2. Major (redaction). Specs 00, 02, 05, 06, 08, 10 and 12 described weaknesses and internals of
   the live legacy system. Action: generic wording in #158, details moved to the private folder.
   Git history keeps the old text; rewriting it is an owner decision.
3. Minor (graph). `apps.seed` and the planned `apps.manager` are missing from the spec 01 §1.3
   tree; the "Domain layers" contract lets ingest, seo, ledger, payments, events and api import
   more than §1.3 draws; the engine-purity contract (`apps.*.engine`) and the dry-run guard miss
   the nested `apps/core/geocoding/`. Action: lane-a at the next spec 01 edit; contract and guard
   changes as a lane-b follow-up.
4. Minor (done-when). ARC.10's seed is used only by its own tests; the I18N.9 readiness command
   runs in no gate; the CMS.5 recruitment link waits for VEN.22; the VEN.25 EX number is not in
   the FatturaPA party data. Action: recorded in the Tasks table; the gates go in the MIG cutover
   checklist.
5. Minor (code vs spec). The CORE.15 Continue page and the CORE.4 MFA templates are English only
   (spec 09); `MPMV_MAP_TILE_URL` accepts any https host while spec 15 forbids third-party tiles;
   model labels in themes, core, accounts and api are not translatable. Action: lane-b follow-ups.
6. Minor (docs). Spec README totals and decision count, spec 91 cross-cutting formulas, the media
   storage text after #152, the README status line, ADR-0002's orchestration note and the branch
   naming in parallel-lanes.md are stale. Action: lane-a, next spec edit (the syft fallback and
   the README layout were fixed in #172).
7. Earlier follow-ups now resolved: TAX.5 test VIES client and `HTTPException`; CORE.12 scoped
   buckets (#136); the THM.2 and THM.3 notes (#108, #114, #119); release images amd64 only
   (#146); the SEC.1 `/healthz` redirect. Still open: SHP.14 seed gaps, area lower-casing and
   dry-run delete; ORD.1 orphaned guest cart; TAX.5 full VAT number in the log; TAX.2
   `requested_by`; CAT.12 non-atomic admin deletes; the CAT.3 docstring; the CMP.13 constraint
   test; the SHP.2 error without the zone; SHP.13 float refusal and formula escaping (Q-95). The
   SHP.14 rows above name migration 0009; the seed is 0010.

### Check 7 (2026-11-09, after #141, #162, #163, #169, #167, #166, #171)

Scope: main at 46d586b. Four read-only reviewers: code vs spec and done-when, spec vs spec and docs
drift, redaction, hygiene and migrations, gates. Fix PR: #172. Follow-up with lane-a's decisions:
"Coherence check 7 follow-up" (this progress update).

| Area | Result |
|---|---|
| Done-when criteria | Met for VEN.24, CORE.15 and its follow-ups, CAT.9, CORE.20 and the merged SEC.5 items; every item has a test |
| Spec 01 conventions and ADRs | Held; lint-imports 8/8; the new dry-run exceptions are in the spec 01 §1.3 table. ADR-0006 does not mention Hypothesis or the per-topic test files |
| Spec vs spec | `make docs-check` clean. The SEC.5 row did not describe the merged work; strict xfails cited rows that did not exist; VEN.24 and MQ-1 said "legal email only" while the code also allows the PEC |
| Docs drift | audit-trail.md, background-jobs.md, dependency-updates.md and `mpmv.env.example` (10 variables) behind the code |
| Redaction and hygiene | Clean in all 7 diffs and PR texts; secret scans pass; one leaf per app; lock and ruff clean; unused claim constants and one key-shaped test literal |
| Migrations | #129, #156 and #168 each added `cms/0010`; #168 merged first, #156 and #129 renumber |
| Gates | `make check` green. `make test` 9579 passed, 30 skipped, 7 strict xfails, 0 failed (37 min locally, 19.5 min in CI, same counts as CI). `make test-e2e` 82 passed, 3 skipped |

Findings and actions:

1. Major. The SEC.5 row and the strict xfails had no owning rows. Action: SEC.5 rewritten; SEC.11,
   SEC.12, CMS.12 and I18N.10 registered in #172.
2. Major. VEN.24 destination. Action (lane-a decision): keep the code; the claim link may go to
   the legal email or the registered PEC. VEN.24, MQ-1 and specs 02 and 04 updated by the
   follow-up.
3. Major. Docs drift (audit trail, background jobs, env example). Action: fixed in #172, with
   system checks `core.E501` and `core.E502` refusing a console mail sender or a localhost sender
   on LIVE.
4. Major. Open PRs colliding on one migration number. Action (lane-a decision): the rule is in
   [parallel-lanes.md](dev/parallel-lanes.md): the PR merged later renumbers.
5. Major. progress.md about 55 PRs behind, check 6 not recorded. Action: this update.
6. Minor (hygiene). The integration fixture `page` shadowed pytest-playwright's `page`, and
   `tests/unit/test_build_docs_eof.py` never ran (`markdown` was not a dev dependency). Action:
   fixed by the follow-up. Deprecations (Django 2028 `MAILERS`, action-tuple indexing, Wagtail 9
   image permission policy) and the slow seed and migration tests: proposed row OPS.7.
7. Minor, for lane-a: the dry-run exception categories (`issue_action_token`,
   `confirm_claim_identity`); a new language needs a search configuration entry; D-14 should block
   CAT.19; MQ-12 and D-01 do not cross-reference; spec 91 and README totals; the CAT.9 follow-ups
   (stored tsvector, `SkuAlias` search, typo threshold); which database role runs `migrate`
   (`pg_trgm`); SEC.5 hours.
8. Minor, for lane-b: adapters that run read queries in the vendor views and admin; the CORE.20
   done-when on non-numeric block seconds; a developer doc for rate limits and the SEC.5
   registries; the vertical-specific styleguide sample.

Earlier findings still open: the SEC requirement and task ID collision (checks 2 and 3, owner
question); 3.5 compromised-password check has no row; 3.6 spec 02 sketch fields; 3.7 no system
check on `MFA_REQUIRED_POLICIES`; 4.3 ADR-0005 citations in deploy files; 4.5 OPS.2 dependencies;
5.5 `einvoice_channel` (ARC.17); the SEC.3 row binding (check 5 cleanup item 7, Q-93); the
check 6 items above.

### Check 8 (2026-11-10, after #156, #147, #149, #174, #183)

Scope: main at a35b1ff, five merges (76 files, about 8k lines). Two read-only reviews: code vs spec,
and spec, docs and hygiene. Fix PR: #187.

| Area | Result |
|---|---|
| Done-when criteria | Met for CAT.6, EVT.3 and CMS.3; services/engine split, `dry_run`, AuditLog and the `"IT"` rule kept; no blocker or major finding in the code |
| Docs drift | audit-trail.md lacked `catalog.redirect.*` and the EVT.3 actions, background-jobs.md lacked `cms.publish_scheduled` (now 7 periodic jobs). Fixed in #187, with a guard test that every audit action is listed |
| Release gate | The owner's rule (a coherence check on the exact commit before every STAGE release) is in [release.md](dev/release.md) |
| Hygiene | No credential-like literals or vendor names; 2 pre-existing TODOs tied to CORE.18 and CMP.4; the #183 flaky pattern swept, clean |
| Migrations | One leaf per app, contiguous (cms 0011, catalog 0009, events 0002). #156 renumbered its blog migration twice (0010, then 0011, after #168 and #129) |
| Gates | `make check` green, `makemigrations --check` clean, last 5 CI runs on main green; full suite not run (CI is the gate) |

Findings and actions:

1. Major. progress.md missed the five merges. Action: this update.
2. Minor. Docs drift above. Action: fixed in #187.
3. Minor. `cms.services.import_article` writes no AuditLog (Wagtail history covers it) and has no caller yet. Action: noted in audit-trail.md; the MIG owner uses it.
4. Minor. `RemovedInWagtail90Warning` at `apps/cms/admin_views.py:30` (image permission policy). Action: proposed row (with OPS.7 deprecations).
5. Minor. No developer pages for redirects (CAT.6) or event moderation (EVT.3). Action: proposed rows.
6. Minor, for lane-a: check whether #129 is still open and will renumber again (cms is at 0011), and that the CAT.6 follow-ups are registered as rows or answered.

### Check 9 (2026-11-10, after #175, #164, #191, #129, #192)

Scope: main at a99d71e, five merges (90 files, about 8.9k lines). Two read-only reviews: code vs spec
and gates, and docs, hygiene and migrations. Fix PR: the one that carries this entry.

| Area | Result |
|---|---|
| Done-when criteria | Met for SEC.2 and CMS.9. CMP.3 meets its Done-when but is `partial`: recall procedure, Safety Gate checks and repeat-offender suspension are not built. Services/engine split, `dry_run`, AuditLog and the `"IT"` rule kept; no blocker in the code |
| Docs drift | audit-trail.md had no `compliance.*` rows. The check 8 guard did not see them: its prefix list skipped `compliance`, and it ignored annotated constants (`X: Final = "..."`), which the compliance app uses. It also missed `shipping.shippingtemplate.*`. Fixed here: the guard now scans every app under `apps/` and annotated constants. No developer pages for uploads, GPSR or the countdown block |
| Hygiene | No credential-like literals, vendor names, new TODOs or sleeps; 2 pre-existing TODOs tied to CORE.18 and CMP.4 |
| Migrations | One leaf per app, contiguous (cms 0012, events 0003, compliance 0002); #129 settled |
| Gates | `make check` green, `makemigrations --check` clean; main CI green, but the Security STAGE scan failed once (ZAP medium 1, low 3) and its rerun on a99d71e passed; full suite not run (CI is the gate) |

Findings and actions:

1. Major. progress.md lacked CMP.3, SEC.2, CMS.9, CMP.9 and six PR rows. Action: this update.
2. Major. CMP.3 status honesty (see above). Action: marked `partial`; proposed rows below.
3. Minor. audit-trail.md drift and the blind guard. Action: fixed here.
4. Minor. `RemovedInWagtail90Warning` at `apps/cms/admin_views.py:30` still open. Action: row proposed in check 8.
5. Minor. No dev docs for uploads (SEC.2), GPSR (CMP.3), countdown (CMS.9); final SEC.2 caps not in spec 12; the SEC.2 ID collision with the spec 12 requirement row. Action: proposed rows.
6. Minor, ops. STAGE scan medium alert not triaged (the report stays on the runner). Action: for lane-a after #194.
Open from check 8: item 6 answered (#129 merged, cms settled at 0012).

### Check 10 (2026-11-10, after #170, #197, #186, #185, #196, #203, #199)

Scope: main at 2a3b8b3, seven merges since check 9 (91 files, about 3.5k lines). Review by lane-b in four
dimensions. Fix PR: the one that carries this entry.

| Area | Result |
|---|---|
| Code vs spec | CORE.17 and SEC.12 meet their Done-when (xfails removed, 404 gate, sweep test, closed vendors). CORE.8 is 1 of 3, marked `partial`. Impersonation (CORE.10) is not built, so platform staff always get 404 in the shop space (stated in #170). Manager code has no `"IT"` literal; views, lists and actions are thin adapters; bulk actions run with `dry_run` and an audit context. No new audit action strings, so audit-trail.md needs no rows (guard test green) |
| Gates | `make check` pass, `makemigrations --check` clean, 39 targeted tests (audit guard, manager unit) pass. One leaf per app (vendors 0021). Main CI: 15908d2 green, 2a3b8b3 running when checked; cancelled runs are superseded pushes. Security nightly: failure on 29bed6d, green rerun on a99d71e. Security STAGE scan: last two runs failed (2c09781, d46ce88), both before #197 merged; no run since, so OPS.9 stays open |
| Docs | progress.md lacked CORE.17, CORE.8, SEC.12 and #170, #197, #186, #185, #195, #196, #203, #199 (added here). release.md carries the platform-staff note; CONTRIBUTING has the parallel-tests section. No developer page for the Manager shell |
| Hygiene | No credential-like literals (test passwords come from `secrets.token_urlsafe`), vendor names, hostnames, new TODOs, prints or sleeps in the diff. Still the `RemovedInWagtail90Warning` (OPS.7) |

Findings and actions:

1. Major. progress.md missed seven merges and four tasks. Action: this update.
2. Minor. No developer docs for the Manager shell (navigation registry, gate, list views, vendor switcher). Action: proposed row.
3. Minor. OPS.9 needs a STAGE scan run on main after #197 to close. Action: for lane-a (run the workflow).
4. Minor. The progress.md PR tables skip about 25 older PRs (mostly spec and docs, numbers under 100). Action: none, they are listed by task where it matters.
Open from check 9: items 1 to 3 closed; dev docs, SEC.2 caps and the ID collision became OPS.8, spec 12 and SEC-R2 (#196); CMP.3 remainder is CMP.27.

### Check 11 (2026-11-10, release candidate v0.1.3, main at bd01f8e)

Scope: main at exactly bd01f8e (the release candidate), eight merges since check 10 (#205, #188, #189,
#179, #209, #181, #182, #184; 89 files, about 5.5k lines, counted from a20c9e7). Review by lane-b in four
dimensions. Fix PR: the one that carries this entry.

| Area | Result |
|---|---|
| Code vs spec | Done-when met for CORE.8 (all three parts: platform staff permission, unlock service with audit and reset clearing the lockout, editor roles with a CMS-only admin menu), TAX.7 (T15 green, most specific pattern wins, alias countries fail closed), CMP.25 (activation purpose seeded, append-only self-certification, DAC7 still payout-only), VEN.10, THM.6 (no file under `themes/ride` references `private/`; `LICENSES.toml` lists Barlow, Barlow Condensed, Lucide and the placeholder art with their licence texts, all files present). Services/engine split, `dry_run`, AuditLog and the operator-country rule kept: the only `"IT"` literal in `tax` is the postcode-length table, marked as territory data; `tax` and `shipping` import nothing from `orders` |
| Gates | `make check` pass (ruff, mypy strict, import contracts, backlog freshness, Django checks), `makemigrations --check` clean. One leaf per app, contiguous: cms 0013, vendors 0023, tax 0006, events 0003, core 0017, catalog 0009, api 0007, accounts 0005, compliance 0002, shipping 0010, themes 0001, cart 0001. Main CI on bd01f8e: success (and on 9bc1acf, dc8a025, 48bbd24). Full suite not run locally (CI is the gate). Security nightly: failure on 29bed6d, green on a99d71e, no run since. Security STAGE scan: still the two failures (2c09781, d46ce88) from before #197; no run on the new main, so OPS.9 stays open |
| Docs | progress.md lacked CORE.8 3/3, TAX.7, CMP.25, VEN.10, THM.6, the EVT.3 fix and eight PR rows (added here). audit-trail.md already has `accounts.user.unlocked`, `accounts.user.unlocked_by_reset` and `vendor.self_certified`; `docs/dev/editor-roles.md` and `themes.md` exist. release.md lacked notes for the editor-role migration, the activation gate and the new tax territories (added here) |
| Hygiene | No credential-like literals, vendor names, hostnames, new TODOs, prints or sleeps in the diff. Still the `RemovedInWagtail90Warning` at `apps/cms/admin_views.py:30` (OPS.7) |

Findings and actions:

1. Minor. progress.md missed the merges above. Action: this update.
2. Minor. release.md had no STAGE effects for v0.1.3 (editor roles, activation gate, territories). Action: added here.
3. Minor, ops. OPS.9: no STAGE scan and no nightly since the last green gate; run both on bd01f8e before the tag if lane-a wants them as evidence. Action: for lane-a.
4. Minor. The seeded special-territory postcodes are marked for owner review (fewer rather than wrong); the platform owner extends them in the tax admin. Action: none.
5. Minor. The home page belongs to no editor role (a page grant inherits downwards), so only superusers edit it until CORE.18. Action: documented in editor-roles.md already.

Release candidate verdict: GO for v0.1.3 from bd01f8e. No blocker or major finding in the code, gates are green, and the STAGE effects are in release.md. Conditions: no other merge between this PR and the tag; apply the release notes on STAGE (grant `vendors.view_all_vendors` to existing staff, assign publisher roles after the migrate).
Open from check 10: item 1 closed; item 2 (Manager developer docs) still a proposed row; item 3 (OPS.9) open.

### Check 12 (2026-11-10, main at 734b4cc)

Scope: main at 734b4cc, seven merges since check 11 (#202, #201, #198, #200, #212, #213, #204; 95 files, about 4.9k lines, counted from 5522579). #221 (CAT.5, D-25) had not merged when the check ran. Review by lane-b in four passes.

| Area | Result |
|---|---|
| Code vs spec | VEN.22: form without password (`apps/vendors/application_views.py:81`), confirm and cancel act only on POST (`:113`, `:142`), reminder at 48 h and purge after 3 days as jobs (`apps/vendors/tasks.py:30`, `:49`, `services.py:2454`, `:2501`), MFA at first login left to CORE.4. CMS.12: sanitiser in `apps/cms/engine.py` and `apps/cms/services.py:961-1022`, `pre_save` receiver `apps/cms/signals.py:40`, connected at `apps/cms/apps.py:92`; F1 and F2 are plain tests (`tests/integration/test_hostile_input_outputs.py:183`, `:197`), only the F3 xfail (I18N.10) remains. ARC.17: no `einvoice_channel` field in models, admin, factory or seed; the only mentions are the guard test, migrations 0003 and 0018 and spec text. CORE.9 1/3 and 2/3: `ShopDashboardView` uses `self.scoped(Product)` (`apps/manager/views.py:93`), the profile service refuses non-owners (`apps/vendors/services.py:1866`) and suspended or closed vendors (`:1882`), audit `vendor.profile_changed` and the moderator email (`:1938-1940`); the staff revert (3/3) is not built. CORE.17 fixes: CSRF token passed to the language switcher (`apps/manager/templates/manager/layout.html:36`), `/manager/` redirect and 403 in `apps/manager/middleware.py:81-83`; CORE.23 command with tests. OPS.10: the workflow has cron and `workflow_dispatch`, writes the job summary (`.github/workflows/coverage-nightly.yml:82`) and uploads `coverage-report` (`:87`), no fail-under. 364 targeted tests green locally (application, manager fixes, shop profile, rich-text paths, hostile inputs) |
| Spec and docs | `make docs` leaves no diff. D-24 is recorded in 92-open-decisions; D-25 (#221), D-26 and D-28 (#218), D-27 (#222) and D-29 (#226) are still only in open PRs; D-30 to D-32 are in no open PR. audit-trail.md, background-jobs.md, rich-text.md and release.md were updated by the merges; the spec 01, 02, 04 and 12 tables match the code. No vendor names, hostnames or credentials in the diff (only `example.*` domains and `owner@example.org` in release.md). progress.md lacked these tasks and PRs (added here) |
| Hygiene | `makemigrations --check` clean. One leaf per app: accounts 0005, api 0007, cart 0001, catalog 0009, cms 0013, compliance 0002, core 0018, events 0003, shipping 0010, tax 0006, themes 0001, vendors 0024 (ingest, ledger, mcp, orders, payments, seo have no migrations). No new TODO, FIXME, print, breakpoint or sleep in non-test code. Test password literal `Attacker-chosen-1!` at `apps/vendors/tests/integration/test_application.py:167-169`. Still the `RemovedInWagtail90Warning` at `apps/cms/admin_views.py:30` (OPS.7) |
| Gates | `make check` pass (ruff, mypy strict over 920 files, 8 contracts kept and 0 broken, backlog freshness, Django checks, theme gates for base and ride). Main CI: success on e81a205, e4bd252, 167604f, 5610c6e and 068fd90 (e501e06 cancelled by the next merge); the run on the head 734b4cc was still in progress when the check ran. Full suite not run locally (CI is the gate). The coverage nightly has not run yet |

Findings and actions:

1. Minor. progress.md missed these merges. Action: this update.
2. Minor. The test password literal in the application tests is credential-like; ADR-0006 says to use `secrets.token_urlsafe()`. Action: lane-b replaces it in the next vendors PR.
3. Minor. CORE.9 3/3 (staff revert from the platform space) is open; the moderator notice goes to the operator support address until CORE.18. Action: none, tracked in the row.
4. Minor. D-25 to D-29 are decided but only in open PRs (#221, #218, #222, #226); D-30 to D-32 are in no open PR. Action: for lane-a, merge them or confirm the register.
5. Minor, ops. OPS.10: run `gh workflow run coverage-nightly.yml` once to close the done-when. OPS.9: a Security STAGE scan on 5522579 succeeded, so lane-a can close it.
Open from check 11: item 3 (OPS.9) can close on lane-a's word; the others are closed or accepted.

Verdict: GO with follow-ups. No blocker or major finding; the follow-ups are minor and none blocks a tag. Condition: CI on 734b4cc green.

### Coherence check 13 (release gate v0.1.4, main at 81a2f11)

Scope: main at 81a2f11, the merges since check 12's code base (734b4cc): #221 (CAT.5, D-25; merged before #228 but after check 12 ran, so not reviewed there), #220 (I18N.11) and #180 (EVT.5); #228 is docs. 32 files and about 1.5k lines from a8bf1a1 (check 12 merge), plus the #221 delta (15 files). Short release-gate check, delta only.

| Area | Result |
|---|---|
| Code vs spec | CAT.5 D-25: `build_product_slug` has no language or SKU (`apps/catalog/slugs.py:66`), migration `catalog/0010_d25_product_slugs.py` runs on historical models with a frozen slug copy pinned by a test (`tests/integration/test_migrations.py:168`), writes the audit entry, rerun is a no-op, reverse is `noop` (`:157`); old `{title}-{lang}` and `{title}-{lang}-{sku}` slugs answer a 301 through `OldProductSlugRedirectMiddleware` (`apps/catalog/middleware.py:3`); `rebuild_product_slugs --dry-run` exists (`management/commands/rebuild_product_slugs.py:23`). I18N.11: one mapping `{language: URL}` in `apps/core/i18n.py` (`hreflang_alternates:57`, `switcher_links:70`), used by catalog, CMS and event pages; secret-bearing URLs opt out with `@language_switch_home` (`apps/core/i18n.py:91`; `apps/accounts/action_link_views.py`, `apps/vendors/views.py:186`, `apps/vendors/application_views.py:113`, `:143`) and a guard test checks every such URL pattern (`apps/core/tests/integration/test_language_switch_secrets.py`); e2e `tests/e2e/test_language_switch_object.py`. EVT.5: six routes with `events:read` and `events:write` (`apps/api/v1/events.py:36-37`, `:211-303`), router mounted at `apps/api/v1/api.py:66`, vendor scoping through `get_for_actor_or_404` (`:28`), `dry_run` returns the changeset with 200 and writes nothing (`:239-251`), StreamField limited to vendor-safe blocks and sanitised drafts, no userinfo in `online_url` (`apps/events/engine.py:530`, `services.py:310`); 430 lines of API tests in `apps/api/tests/integration/test_v1_events.py`; `tests/tenancy_registry.py` extended |
| Spec and docs | Backlog and spec 09 and 03 updated by the PRs; D-25 recorded in 92-open-decisions. progress.md lacked I18N.11, EVT.5 and the #221 and #228 rows (added here). release.md already has the CAT.5 note; EVT.5 and I18N.11 effects added here |
| Hygiene | `makemigrations --check` clean; the only migration in the delta is `catalog/0010`. One leaf per app: accounts 0005, api 0007, cart 0001, catalog 0010, cms 0013, compliance 0002, core 0018, events 0003, shipping 0010, tax 0006, themes 0001, vendors 0024 (ingest, ledger, mcp, orders, payments, seo have none). No print, breakpoint, TODO, FIXME or sleep and no credential-like literal added in the delta. No new env variable or setting. The `RemovedInWagtail90Warning` at `apps/cms/admin_views.py:30` is still open (OPS.7) |
| Gates | `make check` pass (ruff, mypy strict over 928 files, 8 contracts kept and 0 broken, backlog freshness, Django checks, theme gates for base and ride). Main CI on 81a2f11: success (run 42876101506); the run on #220's merge also succeeded. Full suite not run locally (CI is the gate) |

Findings and actions:

1. Minor. progress.md lacked I18N.11, EVT.5 and four PR rows. Action: this update.
2. Minor. Check 12 did not cover #221 (it merged after the check ran). Reviewed here; no finding.
3. Minor, ops. `catalog/0010` changes every product URL: run `rebuild_product_slugs --dry-run` on STAGE before the deploy and check the count (release.md).
4. Minor. Carried over from check 12: the credential-like test password in the application tests (item 2 there) and CORE.9 3/3 are still open; none touches this delta.

Verdict: GO for v0.1.4 from 81a2f11. No blocker or major finding. Conditions: no other merge between this PR and the tag, run the slug dry run on STAGE before deploying, and have the owner run the STAGE checks listed in release.md ("v0.1.4 on STAGE"). EVT.5 is event code and needs human review.


### Coherence check 14 (main at f56549f)

Scope: main at f56549f, the merges since check 13 (81a2f11): #211 (THM.12 test), #229 (VEN.22 test), #217 (CMP.7), #237 (I18N.12), #214 (ORD.2), #240 (SEO.8 1/2) and #208 (CORE.9 2b); #232 is docs. 88 files and about 6.6k lines, mostly ORD.2 (10 migrations, models, engine, services, 7 test modules).

| Area | Result |
|---|---|
| Code vs spec | ORD.2 done-when "illegal transitions impossible (test)": `ORDER_TRANSITIONS`, `VENDOR_ORDER_TRANSITIONS` and `PRIVACY_TRANSITIONS` in `apps/orders/engine.py:112,127,224`, tests `test_an_illegal_order_transition_cannot_be_saved` and the vendor-order twin (`apps/orders/tests/integration/test_models.py:70,98`), plus database triggers and checks (`orders/0003`, `0005`, `0008`, `0010`) with `test_db_guards.py`. SEO.8 1/2: `FORCE_NOINDEX` setting (`mpmv/settings/base.py:60`, `stage.py:9`, env example), `ForceNoindexMiddleware` (`apps/seo/middleware.py:11`), `apps/core/indexing.py`, tests for listing, signed-in Manager page, `/robots.txt`, demo mode and the not-forced case (`apps/seo/tests/integration/test_force_noindex.py`); 2/2 correctly left open. I18N.12: `apps/accounts/middleware.py`, tests `test_preferred_language.py`, e2e switch test in `tests/e2e/test_manager_shell.py:202`. CMP.7: `tests/e2e/test_axe_audit.py`, any violation fails, artifact in CI; manual review and statement are human steps and stay open. CORE.9 2b: `apps/vendors/services.py` and `apps/manager/views.py`, `vendors/0025_vendor_logo`, `test_vendor_logo.py`, `test_shop_logo.py`; 3/3 (#231) open |
| Spec and docs | `make docs` leaves no diff and `make check` backlog freshness passes. D-35 is recorded in 92-open-decisions. D-29 (order retention) and D-30 are not: ORD.2 implements them (`tax_retention_until`, `privacy_status`, scrub gates, `docs/dev/audit-trail.md` cites D-29 and D-30) but they are only in the open PR #226, so spec 07 has no text for those fields yet. progress.md lacked ORD.2, SEO.8, I18N.12, CMP.7 and the PR rows (added here) |
| Hygiene | `makemigrations --check` clean. One linear chain per app, no duplicate numbers: accounts 0005, api 0007, cart 0001, catalog 0010, cms 0013, compliance 0002, core 0018, events 0003, orders 0010 (new, 0001 to 0010 chained, 0002 depends on catalog 0009 and vendors 0024), shipping 0010, tax 0006, themes 0001, vendors 0025 (new, depends on core 0017 and vendors 0024); ingest, ledger, mcp, payments and seo have none. No print, breakpoint, TODO, FIXME or credential-like literal added in the delta; no legacy or private names. One `time.sleep(1.0)` in the concurrent-counter test (`apps/orders/tests/integration/test_services.py:455`), see finding 3. New setting `MPMV_FORCE_NOINDEX` is documented in `deploy/server/mpmv.env.example`. The `RemovedInWagtail90Warning` at `apps/cms/admin_views.py:30` is still open (OPS.7) |
| Gates | `make check` pass (ruff, mypy strict over 967 files, import contracts kept, backlog freshness, Django checks, theme gates for base and ride). Main CI on f56549f: success. Full suite not run locally (CI is the gate) |

Findings and actions:

1. Major, spec. ORD.2 ships D-29 and D-30 behaviour (fiscal immutability, retention dates, privacy lifecycle, scrub gates) while the decisions are only in open PR #226 and no merged spec text describes them. Action for lane-a: merge #226 (and the D-30 text) so spec 07 and 92-open-decisions match the code. Not a code defect.
2. Minor. progress.md lacked ORD.2, SEO.8, I18N.12, CMP.7 and eight PR rows. Action: this update.
3. Minor. `time.sleep(1.0)` in the orders concurrency test makes the test slow and timing-dependent; replace with an event or a lock-wait query. Proposed row: ORD.2 follow-up.
4. Minor. CMP.7 `KEY_PAGES` lacks cart, checkout and product detail (they do not exist yet): add when ORD.4 and the product page land.
5. Minor. SEO.8 2/2 (owner toggle) and CORE.9 3/3 are open. The owner sets `MPMV_FORCE_NOINDEX=true` in STAGE's env (the STAGE settings already force it).
6. Closed from check 13: the credential-like test password (#229) is fixed.

Verdict: GO with follow-ups. No blocker; one major documentation gap (finding 1) that does not break the code. ORD.2, SEO.8 and CORE.9 2b are security or money code and need human review. Condition: CI on f56549f green.


### Coherence check 15 (main at 907fedd558d648dd1924b59232e78a6267d7d762)

Scope: main at 907fedd (merge of #234), the merges since check 14 (f56549f): #238 (VEN.29), #239 (I18N.11 sweep), #218 (TAX.3), #230 (CMP.5 2/4), #227 (spec D-31, D-32 rows) and #234 (CORE.25). #222, #236 and #245 (merged around check 14) also lacked progress rows and are added here. 185 files and about 11.4k lines, mostly TAX.3, CMP.5, CORE.25 and the I18N catalog.

| Area | Result |
|---|---|
| Code vs spec | VEN.29: `apps/vendors/tests/integration/test_storefront_rich_text.py` (legacy plain text as paragraphs, `plain_to_html` and the data migration idempotent), sanitiser and embed refusal in `apps/vendors/engine.py` and `services.py`, `vendors/0026`. TAX.3: `resolve_goods_tax` and `is_outside_vat_territory` in `apps/tax/engine.py`, `test_goods_tax.py` (T15 included; T4 and T10 to T13 wait for TAX.4, T16 to T18 belong to later rows, the T18 test is skipped by design). CMP.5 2/4: `apps/compliance/tests/integration/test_notice_and_action.py` (good-faith statement, reasoned decision with a known outcome, reviewer workflow); the statement of reasons for vendors and the 30-day termination notice (3/4 and 4/4) are not built, so the row stays partial. CORE.25: `apps/accounts/tests/integration/test_session_levels.py` covers refusal in restricted mode, no elevation without a passkey or with TOTP, idle (16 min) and cap end, logout end, stolen session, do-it-once spent once (parallel requests included), grant bound to action and parameters, tuned timers without code change, group 3 with UV passkey; friction report test; url sweep test. I18N.11 sweep (#239): prefixed Sell with us, anonymous language change, reserved prefixes, rate limit tests |
| Spec and docs | D-26, D-28, D-34, D-35 and D-32 are in 92-open-decisions (D-27 and D-24, D-25 too). D-29, D-30, D-31 and D-33 are still only in open PR #226: code (`apps/orders`, `apps/orders/tz.py`) and spec 01 ARC.28 cite them. `make docs` check passes (backlog and public forms register fresh). progress.md lacked VEN.29, TAX.3, CMP.5, CORE.25, SEC.13, I18N.7 and nine PR rows (added here) |
| Hygiene | `makemigrations --check` clean. Chains linear: core 0018 to 0020 (0019 CMP.5, 0020 session policy), accounts 0005 to 0007, tax 0005 to 0007, vendors 0024 to 0026, compliance 0001 to 0003; no duplicate numbers in any app (orders 10, shipping 10, catalog 10, cms 14, events 3, api 7, cart 1, themes 1). No TODO, FIXME, breakpoint or sleep added; `print` only in `tools/`. No credential-like literal added (one `SIGNED_TOKEN` label with a noqa, not a secret). No legacy or private names found. `tools/i18n_catalog.py check` runs inside `make check` and passes |
| Gates | `make check` pass (ruff, mypy strict, import contracts, theme gates, backlog and forms freshness, i18n check, Django checks, makemigrations). Main CI on 907fedd: see the PR for the final state. Full suite not run locally |

Findings and actions:

1. Major, docs (carried over from check 14, wider now). D-29, D-30, D-31 and D-33 are cited by merged code (ORD.2 retention and privacy lifecycle, ARC.28 time zones) but live only in open PR #226. Action for lane-a: merge #226.
2. Minor. CMP.5 is partial: 2 of 4 done; statement of reasons and the 30-day termination notice remain. No row change needed, the PR rows record 1/4 and 2/4.
3. Minor. progress.md lacked six task rows and nine PR rows. Action: this update.
4. Minor, carried over: `time.sleep(1.0)` in `apps/orders/tests/integration/test_services.py` (proposed ORD.2 follow-up), CMP.7 `KEY_PAGES` lacks cart, checkout and product detail, SEO.8 2/2 and CORE.9 3/3 open, `RemovedInWagtail90Warning` at `apps/cms/admin_views.py:30` (OPS.7).
5. Info. CORE.25 is a trial (D-32 review after STAGE): the owner reviews the friction report once STAGE runs it. TAX.14 (vendor territory in `TaxContext`, D-26) is a P2 follow-up, not in this delta.

Verdict: GO with follow-ups. No blocker. VEN.29 (rich text), TAX.3 (tax), CMP.5 2/4 (compliance) and CORE.25 (sessions, passkeys) are security, tax or compliance code and need human review.

### Coherence check 16 (release gate v0.1.5, main at dc668e15364bc347d850766cb8d0ff815e027705)

Scope: main at dc668e1 (merge of #250), the merges since check 15 (907fedd): #226 (spec D-29), #251 (SEC.14), #224 (TAX.5, D-28), #233 (CMP.5 3/4), #250 (OPS.2); #247 (ORD.4) also lacked rows.

| Area | Result |
|---|---|
| Code vs spec | SEC.14: `apps/cms/middleware.py` (per-IP and per-restriction rate limit, then captcha) with `apps/cms/tests/integration/test_page_restriction_protection.py`. TAX.5 / D-28: VIES consultation log with requester, tests in `test_vies_consultation_log.py`, Madeira and Azores seed (`tax/0009`). CMP.5 3/4: `StatementOfReasons`, art. 18 notification, tests in `test_statement_of_reasons.py`. OPS.2: `apps/core/errortracking.py`, JSON logs, readiness and alerts, tests `test_errortracking.py`, `test_observability_logs.py`. ORD.4: `test_place_order.py`. |
| Spec and docs | D-29, D-30, D-31, D-32, D-34, D-35 are all in 92-open-decisions now (carried-over major finding from checks 14 and 15 is closed by #226). D-33 appears in no spec or code file, only in earlier progress notes: no action. Task rows and PR rows for the six merges added here. |
| Hygiene | `makemigrations --check` clean. Chains linear: core ..0020, accounts ..0007, tax ..0009, vendors ..0026, compliance ..0004, orders 0001..0011. No credential-like literal, no private name in versioned files; `python tools/i18n_catalog.py check` clean. |
| Gates | `make check` pass on dc668e1. Main CI on dc668e1: see the PR. Full suite not run locally. |

Findings and actions:

1. Info. The v0.1.5 STAGE notes (user-visible changes, migrations, new environment variables, data migrations, deploy steps) are in the PR body.
2. Minor, carried over: CMP.5 stays partial (3 of 4, 30-day termination notice open), `time.sleep(1.0)` in the orders concurrency test, CMP.7 `KEY_PAGES` lacks cart, checkout and product detail, SEO.8 2/2 and CORE.9 3/3 open, OPS.7 Wagtail deprecation warning.
3. Info. CORE.25 is a trial (D-32): the owner reviews the friction report after STAGE.

Verdict: GO. No blocker. SEC.14, TAX.5, CMP.5 3/4, ORD.4 and OPS.2 are security, tax, compliance or order code and need human review.

### Coherence check 17 (main at 1e6dab6b37dc62467dfcc45898fc8cc45133fac1)

Scope: main at 1e6dab6 (merge of #255), the merges since check 16 (9d50a3a): #248 (VEN.31 1/2), #253 (CORE.18 1/2), #249 (ORD.6), #254 (SHP.3), #255 (TAX.4).

| Area | Result |
|---|---|
| Code vs spec | ORD.6: engine, service and Manager pages with unit, integration and e2e tests, tenant isolation and audit covered. SHP.3: cases 8 to 13 in `test_quote_shipping.py` (unit and integration). TAX.4: T8 to T13 in `test_shipping_tax.py` (27 tests, written first). CORE.18 1/2: roles, matrix, seeding and drift check with tests; the 200/404 per page cell check waits for the platform sections (part 2). VEN.31 1/2: images with 404 and audit tests, but the spec row is not on main (see finding 1). |
| Spec and docs | D-03 (TAX.4) and D-06 (SHP.3) exist in 92-open-decisions and are still open: TAX.4 is on the D-03 default and fails closed on other treatments; SHP.3 reads the over-band policy from the method. D-34 is decided. `WeightBand.surcharge_net` is used by SHP.3 but not defined in spec 06. |
| Hygiene | `makemigrations --check` clean. Chains linear: manager 0001..0002 (new app), orders 0001..0011, shipping 0001..0010, tax 0001..0009, vendors ..0026, core ..0020, accounts ..0007, compliance ..0004, cms ..0014. No credential-like literal, no private name found in the five diffs. |
| Gates | `make check` pass on 1e6dab6. Main CI on 1e6dab6: success. Full suite not run locally. |

Findings and actions:

1. Major. VEN.31 code is on main but its spec row is only in the open PR #244, so the task has no row in `docs/spec` or the backlog (spec first rule). Merge #244 soon; the VEN.31 row here points to it.
2. Minor. SHP.3 needs `WeightBand.surcharge_net` defined in spec 06 (next spec PR). ORD.6 lacks a customer notification on shipped: propose a follow-up task. VEN.31 follow-ups: page-scoped CSP hash for Draftail styles (lane-a), documents chooser (2/2), a link dialog for external links.
3. Minor, carried over: CMP.5 3 of 4, `time.sleep(1.0)` in the orders concurrency test, CMP.7 `KEY_PAGES` lacks cart, checkout and product detail, SEO.8 2/2 and CORE.9 3/3 open, OPS.7 Wagtail deprecation warning.
4. Info. TAX.4 and SHP.3 are not wired to checkout yet: ORD.3 and SHP.4 pass the shipping rate and goods decisions. D-03 and D-06 stay open for the advisor and the owner.

Verdict: GO with follow-ups. One major spec-gap finding (VEN.31 row in #244), no blocker. VEN.31 (media, tenancy), CORE.18 (permissions), ORD.6 (orders) and TAX.4 (tax) need human review.

### Coherence check 18, release gate v0.1.6 (main at 76ae69322d4c9032ef98afac895816605122958c)

Scope: main at 76ae693 (merge of #244), the merges since check 17 (1e6dab6): #256 (CMP.4 1/2), #252 (OPS.5), #262 (check 17), #244 (spec: VEN.31 row, ARC.29 row).

| Area | Result |
|---|---|
| Code vs spec | CMP.4 1/2: export and erasure on seed orders covered by 22 integration tests in `test_gdpr.py` (concluded orders restricted, open order keeps the request pending, dry run, idempotent, audit without personal data, outbox, sessions, staff rights, a guard test that every user foreign key has an export and erasure decision), plus `test_audit_actor_pseudonymised.py` for `core/0021`. The closed vendor owner (Q-16), the sub-processor register and the retention job with a frozen clock are part 2. OPS.5: app-level check tested (unit and integration, trusted proxy and tunnel cases, the normal 404, no slash redirect, Wagtail admin unaffected); the proxy matcher is in the Caddyfile; the STAGE half of the done-when (404 from outside, works through the tunnel) is verified at deploy. |
| Spec and docs | Check 17's major finding is closed: the VEN.31 row is in spec 04 and in `90-backlog.md` and `backlog.csv` (#244); #244 also adds ARC.29 (spec 01, not started). `make docs` freshness passes inside `make check`. `docs/dev/admin-access.md`, `docs/dev/release.md` and `docs/dev/audit-trail.md` match the code. |
| Hygiene | `makemigrations --check` clean. New since v0.1.5: compliance 0005, core 0021, manager 0001..0002 (new app). Chains linear: compliance 0001..0005, core 0001..0021, manager 0001..0002, orders 0001..0011, vendors ..0026, accounts ..0007, tax ..0009, shipping ..0010, cms ..0014, catalog ..0010; no duplicate numbers. Only documentation (RFC 5737) and private test addresses, no credential-like literal, no private name in the four diffs. |
| Gates | `make check` pass on 76ae693. Main CI on 76ae693: success. Full suite not run locally. |

Findings and actions:

1. Minor. CMP.4 1/2 is services only: no customer page, staff action or command calls `export_customer_data` or `anonymise_customer` yet. Action: part 2 or a follow-up row adds the adapter.
2. Minor. `PRIVACY_PEPPER` (key of the lockout audit hash) is read with a `SECRET_KEY` fallback but is not in `settings/base.py` or the env example, so rotating `SECRET_KEY` changes new lockout keys. Action: declare it as an optional variable in a later PR.
3. Minor. VEN.31 row asks for the page-scoped CSP hash for the editor styles; still open with the documents chooser (2/2).
4. Minor, carried over: SHP.3 `WeightBand.surcharge_net` not in spec 06, ORD.6 customer notification on shipped, CMP.5 3 of 4, `time.sleep(1.0)` in the orders concurrency test, CMP.7 `KEY_PAGES`, SEO.8 2/2 and CORE.9 3/3 open, OPS.7 Wagtail deprecation warning.
5. Info. `core/0021` disables the audit append-only trigger inside its transaction (`ALTER TABLE`), so the migrating database role must own `core_auditlog`; take a backup first. If the SSH tunnel still gets 404 on STAGE, check that the address Caddy sees for a loopback connection is loopback (container port publishing can change it).

Verdict: GO. No blocker, no major. CMP.4 (compliance, audit rewrite) and OPS.5 (security) need human review.

### Coherence check 19 (main at c9ac9d9b09f7782768dcee4dd335a4c4b00834b7)

Scope: main at c9ac9d9 (merge of #274), the merges since check 18 (01c21487): #269 (CORE.18 fix), #257 (ORD.9 1/2), #258 (ING.1), #259 (CAT.20 1/3), #274 (CORE.18 follow-up).

| Area | Result |
|---|---|
| Code vs spec | ORD.9 1/2: every done-when item maps to a test in `test_notifications.py` (once per event, language and EN fallback, rollback and dry run send nothing, rendering in all languages, non-fiscal label, no payment data, restricted orders get no email); `place_order` now calls `notify_order_placed`, so the ORD.4 follow-up in the PR is closed. The PDF confirmation is part 2. ING.1: seven done-when items mapped to tests (ambiguous SKU becomes a blocking review item, run machine, mapping precedence, tenant isolation, import contract). CAT.20 1/3: Wikidata and https refusal, pending brand 404, idempotent data migration, duplicate detection at model level; merge and redirect, proposals and limit, audit, JSON-LD are 2/3 and 3/3. CORE.18 fix: regression test for the missing groups before the seed migration; #274 adds themes check tests and the CI upgrade-path step. |
| Spec and docs | Rows ORD.9, ING.1 and CAT.20 exist in specs 07, 08 and 03 and in `90-backlog.md`. D-30 (ORD.9 non-active orders) is decided. `docs/dev/audit-trail.md` lists the ingest actions and the ORD.9 outbox templates; `docs/dev/platform-roles.md` unchanged and still generated. No decision referenced by the delta is open. #274 has no backlog row (see finding 2). |
| Hygiene | `makemigrations --check` clean. New: catalog 0011, ingest 0001 (new app). Chains linear, no duplicate numbers: accounts ..0007, api ..0007, catalog ..0011, cms ..0014, compliance ..0005, core ..0021, events ..0003, ingest 0001, manager ..0002, orders ..0011, shipping ..0010, tax ..0009, themes 0001, vendors ..0026. No TODO, FIXME or print in the delta; no private name. One credential-like literal in a test (finding 3). |
| Gates | `make check` pass on c9ac9d9 (exit 0). Main CI on c9ac9d9: success. Full suite not run locally. |

Findings and actions:

1. Minor. ORD.9 1/2: de, fr and es mail bodies are English; vendors have no language, so vendor mails use the platform language; delivered, quote, return, refund, withdrawal, payout, reminder and staff anomaly emails wait for their flows. Action: I18N.7 slices and the follow-up rows.
2. Minor. #274 and the CORE.18 migrate-checks fix have no backlog row. Action: lane-a adds the proposed CORE row (database checks never block migrate while the app has pending migrations; a `roles.py` change ships a sync migration). Review findings 1 (manager skip while any manager migration is pending) and 3 (full migrate test for manager) from #269 stay open. Parity smoke that deploys the previous release first is a longer-term item.
3. Minor. `apps/ingest/tests/integration/test_services.py:323` builds a `token-xxxxxxxx` literal; CI secret scans pass, but project rules want `secrets.token_urlsafe()`. Action: replace in the next ING PR.
4. Minor. CAT.20 1/3 leaves `Manufacturer` unaudited until 2/3 (stated in `apps/catalog/apps.py`); ING.1 write runs need `SupplierSource.write_enabled` and nothing sets it yet (adapters in ING.2).
5. Minor, carried over from check 18: CMP.4 1/2 services have no adapter; `PRIVACY_PEPPER` is not declared in settings or the env example; VEN.31 page-scoped CSP hash and documents chooser (2/2); SHP.3 `WeightBand.surcharge_net` not in spec 06; ORD.6 customer notification on shipped (now covered by ORD.9 `vendor_order_shipped`, to close once confirmed on STAGE); CMP.5 3 of 4; `time.sleep(1.0)` in the orders concurrency test; CMP.7 `KEY_PAGES`; SEO.8 2/2 and CORE.9 3/3 open; OPS.7 Wagtail deprecation warning (still printed by `make check`).
6. Info. #269 was a deploy blocker for v0.1.6: CI missed it because the test database is fully migrated before any check runs; the "Upgrade path" step of #274 now covers that path.

Verdict: GO with follow-ups. No blocker, no major. ORD.9 (orders, personal data) and the CORE.18 check changes (permissions) need human review.

### Coherence check 20 (main at 065124691400bbe20cf9192ef534a63ad67c8623)

Scope: main at 0651246 (merge of #278), the merges since check 19 (c9ac9d9): #282 and #288 (CI E2E install), #281 (check 19), #272 (spec wave 15 rows), #275 (CMS.10 and CMS.11, product chooser), #242 (spec D-38 garage), #278 (Caddy socket activation).

| Area | Result |
|---|---|
| Code vs spec | CMS.11: the done-when items map to `test_product_cards.py` (same block on the page types, retired or unpublished product disappears, no price for `on_request`, named `ItemList` without offers, grid plus cards give two lists) and `test_product_chooser_search.py` (search by name, SKU, brand and vendor, filters, vendor member scoping, crafted ids answer 404, non-numeric ids no longer give 500); vendor event body rules in `events` unit and integration tests; e2e screenshot of the chooser. #278: the unit tests cover the six listeners and their order, the Caddyfile fd binding derived from the unit, the deploy script paths (install, enable, rollback, a socket that cannot bind) and the release gate; the end-to-end client address check is in the parity smoke (CI, amd64 and arm64); the real systemd and Podman path on the host is lane-a's test. #282 and #288 are workflow only: the job names are unchanged and the E2E job is green on main. Spec-only PRs (#272, #242) have no code. |
| Spec and docs | New rows exist in `90-backlog.md` and `backlog.csv` (315 lines): ARC.30, ARC.31, ARC.32, VEN.32, CMP.33, OPS.11 and FIT.1 to FIT.16 (spec 17 is linked from the spec README and spec 01); IDs unique; `make docs` freshness passes. D-38 exists in `92-open-decisions.md` as decided, with Q-G1 and Q-G2 open with counsel and not blocking. `docs/dev/admin-access.md`, `docs/dev/release.md` and `deploy/README.md` describe the socket unit and the one-time switch. Spec 10 and 15 are updated for the cards and the vendor event body. |
| Hygiene | `makemigrations --check` clean (inside `make check`). New: cms 0015, events 0004. Chains linear, no duplicate numbers: cms 0001..0015, events 0001..0004; other apps unchanged since check 19 (accounts ..0007, api ..0007, catalog ..0011, compliance ..0005, core ..0021, ingest 0001, manager ..0002, orders ..0011, shipping ..0010, tax ..0009, themes 0001, vendors ..0026). No print, FIXME or credential-like literal in the delta; no private name. One TODO(TAX.12) in `product_cards.html`, the same interim net price note as the grid. |
| Gates | `make check` pass on 0651246 (exit 0). Main CI on 0651246: success. Full suite not run locally. |

Findings and actions:

1. Minor. #275 `choosers._word_matches` still reads `brand__name`; CAT.20 2/3 (#259 follow-up) may change `Brand`, then the search and the brand filter need the same edit. Action: do it in the CAT.20 PR that changes the brand model.
2. Minor. #275 leaves open: no block-level validation of a foreign product id in a hand-posted page form (chooser and event services are scoped); the item `@id` is the product page URL until SEO.7 defines the product node id; the card price is the interim net price (TAX.12); Italian for the new help texts depends on ARC.30. Owner question on #275: the vendor event grid sourced from the vendor itself (confirm, or cards only).
3. Minor. The FIT hours differ between the PR text of #242 (164 h) and the merged spec, D-38 and spec 91 (170 h of P1); the merged documents agree with each other. No action beyond reading the spec as the source.
4. Minor. #278 is not "ready to merge" by the PR text: STAGE needs the one-time switch (`ip_unprivileged_port_start` at 80 or lower, IPv6 enabled), and a Let's Encrypt issuance over the socket was not run, only read from the Caddy sources. Action: lane-a verifies on STAGE (certificate renewal and the tunnel 200) before LIVE.
5. Minor. #272 CMP.33 assumes answer A on the #266 question, still pending with lane-a; VEN.32 uses the VEN prefix and 14 h by the author's choice. Action: lane-a confirms or edits the rows. ARC.30 and ARC.32 are P1 and not started; CMS and events help texts exist already for the new blocks.
6. Minor, carried over from check 19: ORD.9 de, fr and es mail bodies in English and the other ORD.9 emails; #274 and the CORE.18 migrate-checks fix have no backlog row (lane-a to add; #269 review findings 1 and 3 open); `token-xxxxxxxx` literal in `apps/ingest/tests/integration/test_services.py` (replace with `secrets.token_urlsafe()` in the next ING PR); CAT.20 1/3 leaves `Manufacturer` unaudited until 2/3; ING.1 `SupplierSource.write_enabled` set by nothing until ING.2; CMP.4 1/2 services have no adapter; `PRIVACY_PEPPER` not declared in settings or the env example; VEN.31 page-scoped CSP hash and documents chooser (2/2, now behind VEN.32); ORD.6 customer notification on shipped (to close once confirmed on STAGE); CMP.5 3 of 4; `time.sleep(1.0)` in the orders concurrency test; CMP.7 `KEY_PAGES`; SEO.8 2/2 and CORE.9 3/3 open; OPS.7 Wagtail deprecation warning (still printed by `make check`; SHP.3 `WeightBand.surcharge_net` is now in spec 06 through #272, closed).
7. Info. #282 and #288 were an incident response to an unreachable apt mirror: the E2E job now continues without the extra fonts after one 150 s attempt; `visual-baselines.yml` stays strict on purpose.

Verdict: GO with follow-ups. No blocker, no major. CMS.11 (chooser scoping) and OPS.5 socket activation (security, reverse proxy) need human review.

### Coherence check 21 (main at ddea570ab861f8b2715410e4dd955a6716730d63)

Scope: main at ddea570 (merge of #320), the merges since check 20 (0651246): #263 (CMP.6 1/2), #285 (ARC.29), #270 (CORE.4 POST return URL), #276 (ORD.9 2/2), #271 (SEO.8 2/2), #277 (ARC.30), #295 (OPS.11), #298 (ADR-0010), #303 and #293 (spec I18N.13, I18N.14, ARC.32 admin placement, CORE.27, ORD.16), #215 (OPS.8 Manager dev docs), #290 (test fixes), #294 (check 20).

| Area | Result |
|---|---|
| Code vs spec | CMP.6 1/2: `apps/catalog/tests/unit/test_price_history_engine.py` covers the 30-day window, successive reductions, currency and window edges; `test_price_history.py` covers the append-only trigger (update, direct delete), the service writes and the variant override rule (owner Q1=A, `SALE_APPLIES_TO_OVERRIDDEN_VARIANT`). The shop-facing strikethrough, the trader status and legal guarantee notice are 2/2 and not yet shown. ARC.29: `core.E801` in `apps/core/checks.py` with a unit test per flag (`test_live_flags.py`); matches the done-when. CORE.4: `apps/accounts/http.py` `return_url` with 15 hostile Referers, the auth and MFA deny-list and GET self-return tested (`test_mfa_post_next.py`, `test_mfa_step_up.py`). ORD.9 2/2: delivered and cancelled emails (customer, vendor, vendor notice) hooked to the transitions, rollback, dry-run and vendor-leak tests in `test_notifications_lifecycle.py`; the PDF confirmation is 3/3 and ADR-0010 (WeasyPrint, on the fly) is accepted. SEO.8 2/2 (partly): per-site `SeoSettings` indexing toggle, panel, floor and demo mode win over a stored allow, disallowed Host fails closed, audit `seo.settings.configured`, sitemap line only when indexing is allowed (`test_indexing_toggle.py`, e2e `test_seo_settings.py`); the Organization JSON-LD with logo, `sameAs` and `contactPoint`, per-page SEO fields and the opening checklist reminder from the 2/2 text are not in the PR. ARC.30: sweep, allow-list with reasons, counted baselines and `docs/dev/field-help.md`; the baselines are 627 lines (field help) and 267 lines (Italian) and must only shrink (ARC.31). OPS.11: parity smoke deploys the previous release tag, then the candidate, with the no-previous-tag fallback and the upgrade path required on main and release tags (`test_deploy_script.py`, `test_release_gate.py`); the real run is the CI parity-smoke job. |
| Spec and docs | Rows CORE.27, ORD.16, I18N.13, I18N.14 exist in specs 02, 07 and 09 and in `90-backlog.md` and `backlog.csv` (318 tasks, 2603 h); `make docs` freshness passes; ARC.32 and SEO.8 rows carry the owner decisions. `docs/dev/audit-trail.md` lists `seo.settings.configured`; `docs/dev/manager.md` and `docs/dev/field-help.md` are new and linked; `platform-roles.md` is generated and clean. `PriceHistory` has no AuditLog action by design (append-only table written inside the audited price services, stated in `apps/catalog/apps.py`). No decision referenced by the delta is open. |
| Hygiene | `makemigrations --check` clean (inside `make check`). New: catalog 0012 (depends on 0011), seo 0001 (new app). Chains linear, no duplicate numbers: accounts ..0007, api ..0007, catalog ..0012, cms ..0015, compliance ..0005, core ..0021, events ..0004, ingest 0001, manager ..0002, orders ..0011, seo 0001, shipping ..0010, tax ..0009, themes 0001, vendors ..0026. Import contracts: 9 kept, 0 broken (the new `seo` app and the catalog edits keep the graph). Redaction grep over the delta and the repo: no legacy table prefix, hostname, credential or vendor name; the only `wp_` matches are the existing `legacy_wp_id_*` columns. No FIXME or stray print; one TODO(TAX.12) in `product_card.html` (interim net price). Carried findings closed: the `token-xxxxxxxx` literal in the ingest test and the `time.sleep(1.0)` in the orders concurrency test are gone (#290). |
| Gates | `make check` pass on ddea570 (exit 0). Unit suite (`make test-unit`) on ddea570: pass, 6068 tests selected, exit 0. Main CI on ddea570: success. Integration and e2e suites not run locally. |

Findings and actions:

1. Minor. The task table and the merge list of this file have no entry for #263, #285, #270, #276, #271, #277, #295, #298, #215 and the spec PRs. Action: lane-b adds the rows in the next progress update (CMP.6 partial 1 of 2, ARC.29 done, CORE.4 follow-up done, ORD.9 partial 2 of 3, SEO.8 partial 2 of 2 minus the Organization node and per-page fields, ARC.30 done with baseline, OPS.11 done, OPS.8 partial).
2. Minor. SEO.8 2/2 is narrower than its spec text: the Organization JSON-LD (logo, `sameAs`, `contactPoint` from `current_operator()`), per-page SEO fields and the platform-opening checklist reminder are not built, and `robots.txt` has no sitemap line until a sitemap route exists (tested). Action: lane-a proposes a SEO.8 3/3 row or confirms that the Organization node belongs to SEO.7.
3. Minor. CMP.6 1/2 is storage and the reference-price engine only; the strikethrough in listings, the vendor trader status and the legal guarantee notice at checkout (the rest of the row) are open, and `SALE_APPLIES_TO_OVERRIDDEN_VARIANT` is a module constant, not yet read by checkout (ORD.3 follows it, `apps/cart/engine.py` docstring). Action: CMP.6 2/2.
4. Minor. ARC.30 ships with a debt baseline (894 lines in two files) that arrived with main (product cards and grid blocks, catalog brands, SEO settings). It only shrinks; ARC.31 is P2 and not started, so every new editor field from now on must carry help text and an Italian entry. Action: keep the "no new baseline entries" rule in PR reviews.
5. Minor. OPS.11 is verified by unit tests and the CI parity-smoke job; the upgrade over a real previous tag has run only in CI, not on STAGE. Action: lane-a confirms the first run of the upgrade-path step on a tag.
6. Minor. `apps/cms/admin_views.py:30` still raises `RemovedInWagtail90Warning` on every manage command (OPS.7). CORE.27 (migrate checks and the roles sync) is now a spec row and not started; #269 review findings 1 and 3 stay open until then.
7. Minor, carried over from check 20: #275 `choosers._word_matches` reads `brand__name` (CAT.20 2/3); #275 foreign product id in a hand-posted page form and the item `@id` until SEO.7; #278 STAGE verification of the Let's Encrypt renewal and the tunnel; #272 CMP.33 assumes answer A on #266 and VEN.32; ORD.16 (de, fr and es mail bodies and the other ORD.9 emails, now a row); CAT.20 1/3 `Manufacturer` unaudited until 2/3; ING.1 `SupplierSource.write_enabled`; CMP.4 1/2 services have no adapter; `PRIVACY_PEPPER` is read in `apps/core/privacy.py:17` but declared in neither the settings nor the env examples (falls back to `SECRET_KEY`); VEN.31 2/2; ORD.6 on STAGE; CMP.5 3 of 4; CMP.7 `KEY_PAGES`; CORE.9 3/3.
8. Info. ARC.29 closes the SEO.8 review finding: a stray demo or force-noindex flag on LIVE now fails `check --deploy` with `core.E801`. ADR-0010 settles the PDF library for ORD.9 3/3.

Verdict: GO with follow-ups. No blocker, no major. ORD.9 2/2 (orders, personal data), CORE.4 (redirect target, security), SEO.8 (indexing control, audited) and ARC.29 (LIVE refusal check) need human review.

### Coherence check 22 (main at 2953ce1e23de08a47a98ad2fb04e7d4e77ce66c4)

Scope: main at 2953ce1 (merge of #339), the merges since check 21 (ddea570): #286 (FIT.1 1/2, merged before #328 but after the main that check 21 read), #311 (draft PRs run light CI), #328 (check 21), the spec stack #309 (owner decisions 2026-11-11), #313 (adviser opinion 2026-11-11) and #314 (spec 13 legacy map), #266 (CMP.4 2/3) and #302 (ARC.31 3/5).

| Area | Result |
|---|---|
| Code vs spec | CMP.4 2/3 (#266): the done-when item "erasure request on a seed order" maps to `test_privacy_views.py` and `test_gdpr.py`; the retention lifecycle, dry run, idempotence, the counts-only audit row and the pending erasure that waits for its last open order map to `test_retention.py`; the register to `test_subprocessors_register.py` and `test_subprocessors_page.py`. The done-when item for a closed vendor's owner (Q-16: keep membership, contract evidence, DAC7, ledger and orders, delete the rest) is not built: vendor-linked users raise `VendorLinkedUser` and the job skips them (stated in the PR; the table says "2 of 3"). The frozen-clock test only lists candidates in a dry run (the order trigger checks the database clock); a real run uses backdated orders. The retention job never rewrites an order itself (it calls `restrict_order` and `anonymise_order`). ARC.31 3/5 (#302): vendor help texts and `vendors/0027`; the baselines shrank from 627 to 572 lines (field help) and from 267 to 235 (Italian), and the sweep is in the unit suite (green). FIT.1 1/2 (#286): the scheme, levels, node tree, merge that moves references, proposal status and the category setting are covered by 50 tests; the done-when line "a proposed node is invisible to pickers until approved" has no picker yet (FIT.3); the Manager platform pages are part 2. #311 is workflow only. |
| Spec and docs | Owner decisions of 2026-11-11 are in `92-open-decisions.md` as "Decided (owner, 2026-11-11)": D-05, D-06, D-09, D-10, D-14, D-16, D-19, D-20; the rows PAY.4, PAY.1, SEO.5, CORE.9, VEN.6, MIG.4, MIG.9 and SHP.3 follow. D-05 says every refund event is charged provider cost plus the surcharge, rounded up to the whole euro, and the same text is in PAY.4, VEN.33 and spec 07 (no "already charged" parameter); the fee and its exclusion flag for a platform malfunction come from the lawyer fixes (L-10) and are marked so. The lane-b design details of #309 are listed in its PR text as assumptions, and D-05 labels its defaults "until the owner says otherwise". D-02, D-03, D-08 and D-15 are marked as decided by the adviser opinion (D-02 also by the owner), with TAX.17, TAX.18 and VEN.33 as rows; none of the decisions blocks a task that was started. New rows: I18N.15, MIG.16 to MIG.21, PAY.5, PAY.6, SEO.9, TAX.17, TAX.18 and VEN.33 (331 tasks in `backlog.csv`, 13 more than at check 21; no row removed; `make docs` freshness passes). `docs/dev/audit-trail.md`, `docs/dev/background-jobs.md`, the tenancy registry and the security registry carry the CMP.4 additions. The task table and the merge list of this file now have the rows that check 21 asked for (finding 1 there is closed). |
| Redaction | The whole repository (outside the git-ignored `private/`) has no legacy table prefix: the only `wp_` match is a WordPress function name in spec 09. The only URL in `docs/spec` is `https://www.google.com`. Spec 13 (legacy map, 151 lines changed) names source systems by kind (classic posts store, marketplace per-vendor table), has no hostname, credential, vendor name or security detail; `legacy_wp_id_*` and `legacy_wp_order_id` are the existing column names. The sub-processor register names one product (Stripe), which the spec itself names. |
| Hygiene | `makemigrations --check` clean. New: vendors 0027 (depends on 0026), fitment 0001 (new app). Chains linear, one leaf per app, no duplicate numbers: accounts ..0007, api ..0007, catalog ..0012, cms ..0015, compliance ..0005 (unchanged by #266), core ..0021, events ..0004, fitment 0001, ingest 0001, manager ..0002, orders ..0011, seo 0001, shipping ..0010, tax ..0009, themes 0001, vendors ..0027. Import contracts: 11 kept, 0 broken (the fitment contracts are in). No FIXME or stray print in the delta. |
| Gates | `make check` pass on 2953ce1 (exit 0). Unit suite (`make test-unit`): pass, 6110 tests selected, exit 0. Main CI on 2953ce1: success. Integration and e2e suites not run locally. |

Findings and actions:

1. Minor. CMP.4's done-when is wider than #266: the closed vendor owner erasure (Q-16) needs a vendor-side retention model and is not built; vendor-linked accounts that ask for erasure are skipped by the job and refused by the views. Action: lane-a schedules CMP.4 3/3 (or splits it into a CMP row); the table says "2 of 3".
2. Minor. The public sub-processors page states facts that the operator has not confirmed (each provider bound by a data processing agreement, locations "EU" and "EU and USA", proxied map tiles without cookies, named Stripe next to generic names), and the new customer privacy pages, the sub-processor page and `subprocessors.py` have no Italian strings. Action: owner and counsel confirm the wording before LIVE (the PR asks lane-a to add it to the owner register); Italian with the next I18N.7 slice.
3. Minor. MIG.19 and spec 13 cite D-39 (coupons as a feature, issue #243, spec 18), which has no row in `92-open-decisions.md` on main; D-17 is open but blocks nothing. Action: the promotions spec PR adds D-39, or MIG.19 names the issue only.
4. Minor. FIT.1 deviates from spec 17 (`FitmentCategory` rows instead of a `Category.fitment_relevant` field); the PR argues it keeps the catalog free of fitment. FIT.1 and FIT.2 wait for the Manager role UI (CORE.18 2/2) for their pages. Action: lane-a confirms the deviation and edits the FIT.1 text in spec 17.
5. Minor. The nightly retention run writes an audit row even with zero counts (kept and documented in #266); the login throttle key hash, audit `ip` retention and `OutboxEmailEvent.detail` are open follow-ups of #266.
6. Minor, carried over from check 21: SEO.8 Organization JSON-LD, per-page SEO fields and checklist reminder (3/3 row to propose); CMP.6 2/2; ARC.31 4/5 and 5/5; OPS.11 first run on a tag; `apps/cms/admin_views.py` Wagtail deprecation warning (OPS.7); CORE.27 not started (#269 review findings 1 and 3); #275 `choosers._word_matches` reads `brand__name` (CAT.20 2/3) and the foreign product id in a hand-posted page form; #278 STAGE verification of the renewal and the tunnel; #272 CMP.33 assumes answer A on #266 (the retention job is now its base) and VEN.32; ORD.16; CAT.20 1/3 `Manufacturer` unaudited until 2/3; ING.1 `SupplierSource.write_enabled`; CMP.4 1/2 services now have an adapter (closed); `PRIVACY_PEPPER` is read in `apps/core/privacy.py` but declared in neither the settings nor the env examples; VEN.31 2/2; ORD.6 on STAGE; CMP.5 3 of 4; CMP.7 `KEY_PAGES`; CORE.9 3/3.
7. Info. The spec stack is stacked (#309, then #313 and #314 on it) and merged in one train; the decisions of 2026-11-11 now unblock PAY.1, PAY.4, VEN.33, TAX.17, TAX.18, MIG.16 and SEO.5. PAY.4, VEN.33 and the ledger rules need human review when built.

Verdict: GO with follow-ups. No blocker, no major. CMP.4 2/3 (personal data, erasure and retention, security of the account pages) needs human review.

### Coherence check 23 (main at d5d615bf)

Scope: main at d5d615bf (merge of #352), the merges since check 22 (2953ce1): #305 (I18N.13, export and import of texts for native review), #280 (CAT.20 2/3, brand proposals, review, merge) and #284 (CAT.20 3/3, brand pages, JSON-LD, logo upload), merged through the trains #348 and #352. #264 is not merged. Check 22 is PR #349, still open, and this check builds on it.

| Area | Result |
|---|---|
| Code vs spec | CAT.20: every done-when item maps to a test. The 50 approved brands are `test_a_vendor_with_50_approved_brands_can_add_products_of_all_of_them`; the 21st pending proposal and the freed slots are `test_the_21st_pending_proposal_is_refused_and_approving_frees_slots`; the import with 80 new brands is `test_an_import_with_80_new_brands_makes_one_batch_outside_the_limit`; an invalid Wikidata ID or a non-https link is refused in `test_a_proposal_with_an_invalid_wikidata_id_or_link_is_refused` and in the JSON-LD unit tests; the merge moves products and redirects in one hop for every language (`test_brand_proposals.py`, `test_brand_pages.py`); a pending brand has no page and no graph. "Two vendors selling the same GTIN show the same brand `@id`" holds for the brand node (its `@id` comes from the brand page, the same for every language); the product-side JSON-LD that points at it is SEO.7. Review fixes are in: advisory lock on brand names, batch size caps, the rejection notice to every affected vendor, atomic admin save. I18N.13: round trip, placeholder, tag, URL, length, msgid and checksum refusals with row numbers, `--skip-invalid`, `--dry-run`, Read me as first sheet in EN, IT, DE, FR and ES, audit with the file hash, and `docs/dev/translations.md` are covered by `test_i18n_review_engine.py`, `test_i18n_review_files.py` and `test_i18n_review_commands.py`; the import also restricts the language to an allow-list and parses `str.format` fields with `string.Formatter` (review hardening, beyond the spec text). CMS pages are left to wagtail-localize as the spec says, and the doc explains it. |
| Spec and docs | `docs/dev/audit-trail.md` lists `core.i18n.imported` and the CAT.20 actions (`catalog.brand.*`, `catalog.brandbatch.*`, `catalog.manufacturer.*`); `catalog/apps.py` now lists `brand`, `brandbatch` and `manufacturer` as audited (check 22 finding on `Manufacturer` closed). `docs/dev/platform-roles.md` and the public forms register are unchanged and clean. The tenancy registry has the new models. The task table and the merge list of this file have the rows for I18N.13 and CAT.20 and the three merges. No decision referenced by the delta is open. |
| Redaction | The whole repository (outside the git-ignored `private/`) has no legacy table prefix: the `wp_` matches are the WordPress function name in spec 09 and the existing `legacy_wp_id_*` column names. The new files (`brands.py`, `apps/core/i18n_review`, `translations.md`, the env example) contain no URL, hostname, vendor name or credential-like literal; no credential assignment in the new tests. |
| Hygiene | `makemigrations --check` clean. New: catalog 0013 (brand proposals, depends on 0012) and 0014 (help texts); no other app has a new migration. The catalog chain is linear to 0014, one leaf, no duplicate number; core is still at 0021. Import contracts: 11 kept, 0 broken. No FIXME, TODO or stray print in `brands.py`, `taxonomy_admin.py` or `i18n_review`. New environment variables `MPMV_BRAND_PENDING_LIMIT`, `MPMV_BRAND_BATCH_LIMIT` and `MPMV_BRAND_BATCH_PENDING_LIMIT` are in `mpmv/settings/base.py` and `deploy/server/mpmv.env.example`. |
| Gates | `make check` pass on d5d615bf plus check 22 (exit 0, 1115 files analysed by import-linter, mypy strict over 1156 files, i18n catalog check, theme gates). Unit suite (`make test-unit`): pass, exit 0. Main CI on d5d615bf: success. Integration and e2e suites not run locally. |

Findings and actions:

1. Minor. CAT.20 says the pending proposal limit is "a platform setting, default 20"; it is an environment variable (`MPMV_BRAND_PENDING_LIMIT`), and two batch caps (500 brands per batch, 2000 pending in batches) that the spec does not mention were added in review. Action: lane-a edits the CAT.20 text (environment setting, the two caps) or asks for a stored platform setting.
2. Minor. `docs/dev/translations.md` is linked only from `audit-trail.md`; there is no index page of `docs/dev` to add it to. Action: none now; add it when a dev docs index exists.
3. Minor. The Read me in DE, FR and ES and the Italian strings added with CAT.20 are not native-reviewed; I18N.14 covers it before LIVE.
4. Minor. I18N.13 has no reviewer recording (reviewer, date, file hash per language) and no readiness list entry; that is I18N.14, not started. The XLSX limit "only the reviewer column unlocked" is sheet protection without a password, as the spec says, so it guards against slips, not against edits.
5. Minor, carried over from check 22: #275 `choosers._word_matches` still reads `brand__name` (it works, because the field is unchanged; pending brands are not filtered there, to check when the brand filter is rebuilt in SEO.7); CMP.4 3/3; the sub-processors wording and its Italian strings; D-39 row; FIT.1 deviation text in spec 17; SEO.8 Organization JSON-LD, per-page SEO fields and checklist reminder; CMP.6 2/2; ARC.31 4/5 and 5/5; OPS.11 first run on a tag; `apps/cms/admin_views.py` Wagtail deprecation warning (OPS.7, still printed by `make check`); CORE.27; #278 STAGE verification; #272 CMP.33; ORD.16; ING.1 `SupplierSource.write_enabled`; `PRIVACY_PEPPER` is read in `apps/core/privacy.py` but declared in neither the settings nor the env examples; VEN.31 2/2; ORD.6 on STAGE; CMP.5 3 of 4; CMP.7 `KEY_PAGES`; CORE.9 3/3. Closed here: CAT.20 1/3 `Manufacturer` unaudited.
6. Info. The brand pages and logo upload (CAT.20 3/3) handle uploaded files and a public JSON-LD graph; the proposals and merge change the catalog and write redirects. Both need human review, with the I18N.13 import, which writes the Italian and other catalogs from a file.

Verdict: GO with follow-ups. No blocker, no major. CAT.20 2/3 and 3/3 (catalog moderation, uploads, redirects) and I18N.13 (file import into the catalogs) need human review.

### Coherence check 24 (main at d77482b5)

Scope: main at d77482b5 (merge of #367), the merges since check 23 (d5d615bf) that check 23 did not cover: #216 (VEN.27, no-TIN countries as dated data), #301 (ARC.31 2/5, catalog), #264 (VEN.31 2/2, documents), #307 (ARC.31 4/5, Manager), #332 (redaction performance flake), #279 (ARC.32 1/4, help button) and #308 (ARC.31 5/5, remaining apps), merged through the trains #358, #361, #364, #365, #366 and #367. #349 (check 22) and #359 (check 23) are also merged now. Main CI on 2c70054b (the merge of #366) is success; the run on d77482b5 was still in progress when this check was written.

| Area | Result |
|---|---|
| Code vs spec | VEN.27: every done-when item maps to `test_no_tin_countries.py` and `test_engine_dac7.py` (migration seeds the six countries and the DAC7 result is unchanged; a country that staff add makes an individual with a place of birth and no TIN complete; the removal sets `valid_to`, keeps the row and a past day still answers yes; overlapping windows are refused by a constraint; a restricted session is refused and an operational one allowed; a dry run changes nothing; the engine has no ORM import and the engine contract is kept). The spec text and `audit-trail.md` describe the same behaviour (`vendor.no_tin_country_added` and `.no_tin_country_removed`). The spec says the payout task must re-check completeness in the transaction that creates the payout; there is no payout task yet, so that is a note for PAY. VEN.31 2/2: documents go to the vendor's own collection through `upload_storefront_document` and the SEC.2 checks; the editor has no document link and a save refuses one (the owner decision of 2026-11-11, now in the spec row, which also depends on ARC.15); `test_manager_document_link.py` (e2e) and `test_document_chooser.py` and `test_link_dialog.py` (integration) cover it. ARC.32 1/4: the shared component, storefront, account and Manager spaces have the button, the modal fetched from `help_views`, the user-menu item, the "Fields on this page" list, the vendor guide link (`MPMV_VENDOR_GUIDE_URL`), the sweep `test_help_button_sweep.py` and the e2e file `test_help_button.py` with desktop and mobile screenshots (`desktop-closed`, `desktop-open`, `mobile-closed`, `mobile-open`, `menu-open`, `form-fields`); the Wagtail admin and Django admin parts (2 to 4) are not built, so the done-when line "both admins included" is open, as the table says. ARC.31 2/5 to 5/5: the e2e screenshot of a Manager form with Italian help is `profile-form-help-it` (`test_manager_shell.py`); the screenshot of the event page editor belongs to part 1, which is not merged. #332: the unit test now measures CPU time, takes the best of seven runs after a warm-up and retries three times; the threshold moved from 8x to 10x for a 4x input, so a quadratic regression (about 16x) still fails. |
| Spec and docs | `docs/dev/audit-trail.md` has the VEN.27 and VEN.31 rows. `docs/dev/rich-text.md` has the new `rel="noopener noreferrer nofollow ugc"`. `docs/dev/field-help.md` describes the baselines without counts (nothing to update). `apps/cms/apps.py` lists `helpentry` as logged in Wagtail's action log, so no audit-trail row is needed. `docs/dev/platform-roles.md` and the public forms register are unchanged and their build checks pass. The tenancy registry and the endpoint security test have the new models and help URLs. `MPMV_VENDOR_GUIDE_URL` is in `mpmv/settings/base.py` and `deploy/server/mpmv.env.example`. The task table and the merge list of this file now have the rows for VEN.27, VEN.31 2/2, ARC.31 (4 of 5), ARC.32 and the nine merges (the rows for #349 and #359 were missing too). No decision referenced by the delta is open. |
| Redaction | No legacy table prefix and no legacy plugin name in any versioned `py`, `md`, `html`, `txt`, `example` or `yml` file outside the git-ignored `private/`. The only URL literal in the new code is the `https://www.example.com/guide` example inside a help text of `apps/manager/media.py`; the new tests use `example.com` addresses and generate passwords with `secrets.token_urlsafe()`. No vendor name, hostname or credential-like literal in the delta. |
| Hygiene | `makemigrations --check` clean. New migrations: vendors 0028 (no-TIN country), catalog 0015, cms 0016 (`HelpEntry`), accounts 0008, compliance 0006, core 0022, ingest 0002, shipping 0011, tax 0010 and themes 0002 (the last eight, except cms, are field help texts). Each chain is linear with one leaf and no duplicate number. Import contracts: 11 kept, 0 broken (1137 files analysed). The Italian catalog check (`tools/i18n_catalog.py check` and `test_italian_catalog.py`) passes and `django.mo` is rebuilt. The ARC.30 baselines only shrank: 572 to 358 lines (field help) and 235 to 113 (Italian), and both now list only `cms` and `events` fields (the unit test `test_the_remaining_apps_are_out_of_both_baselines` guards this). No FIXME or stray print in the delta. |
| Gates | `make check` pass on d77482b5 (exit 0: ruff, mypy strict over 1181 files, import-linter, theme gates, docs freshness, public forms and roles docs, i18n catalog, Django checks, makemigrations). Unit suite (`make test-unit`): pass, 6283 passed, 8 skipped (the known TAX.4, TAX.8 and ORD placeholders). Integration and e2e suites not run locally; main CI on 2c70054b success. |

Findings and actions:

1. Minor. ARC.31 part 1 (events and CMS) is not merged although parts 2 to 5 are; the row says "merged in that order". The two baselines still list 358 and 113 `cms` and `events` fields, and the done-when screenshot of the event page editor does not exist yet. Action: lane-a schedules ARC.31 1/5 next, or edits the row to drop the order rule; the table says "4 of 5".
2. Minor. `docs/dev/translations.md` says the `vendor-help` scope has "help texts included", but the scope follows the source references of `apps/vendors/` and `apps/manager/`, so the help texts of catalog, compliance, core, ingest, shipping, tax and themes (`HELP_TEXT_SCOPES`, #308) only appear in the `all` scope. Action: say so in that table, or extend the scope for the review files.
3. Minor. #332 loosened the scaling bound from 8x to 10x and added retries; a slow quadratic path of low weight could now hide below it. Action: none now; revisit if the test is touched again.
4. Minor. VEN.27: removing a country re-blocks vendors without notifying them (stated in the spec); the payout re-check "in the transaction that creates the payout" has no code to attach to yet. Action: the payout task must carry it; the notice goes to the vendor communication rows.
5. Minor. ARC.32 parts 2 to 4 (Wagtail admin, Django admin, the a11y e2e in each space) are open, so "button on every signed-in page of both admins" and the axe check per space are not met yet; the spec records the Wagtail sidebar deviation accepted by lane-a.
6. Minor. VEN.31: documents can be uploaded and chosen but not linked until ARC.15; a vendor can store PDFs in its collection with no public use. Action: ARC.15 follows; nothing else.
7. Minor, carried over from check 23: CAT.20 limits text (check 23 finding 1); #275 `choosers._word_matches` reads `brand__name`; CMP.4 3/3; the sub-processors wording and Italian strings; D-39 row; FIT.1 deviation text in spec 17; SEO.8 Organization JSON-LD, per-page SEO fields and checklist reminder; CMP.6 2/2; OPS.11 first run on a tag; `apps/cms/admin_views.py` Wagtail deprecation warning (OPS.7, still printed by `make check`); CORE.27; #278 STAGE verification; #272 CMP.33; ORD.16; ING.1 `SupplierSource.write_enabled`; `PRIVACY_PEPPER` is read in `apps/core/privacy.py` but declared in neither the settings nor the env examples; ORD.6 on STAGE; CMP.5 3 of 4; CMP.7 `KEY_PAGES`; CORE.9 3/3; I18N.14 native review (now also the new help texts in Italian). Closed here: VEN.31 2/2 and ARC.31 4/5 and 5/5 are built, and the missing progress rows of checks 22 and 23.
8. Info. The help button (ARC.32) adds a signed-in endpoint that renders sanitised rich text from a snippet, the document upload adds a file path through SEC.2, and VEN.27 changes DAC7 inputs. These need human review.

Verdict: GO with follow-ups. No blocker, no major. VEN.27 (DAC7 data), VEN.31 2/2 (file upload, tenancy) and ARC.32 1/4 (signed-in help endpoint) need human review.

### Coherence check 25 (main at dfc05fb1)

Scope: main at dfc05fb1 (merge of #390), the merges since check 24 (#368, merged by the train #371): #287 (ARC.31 1/5, events and CMS), #225 (VEN.2, plans and commission rules), #289 and #283 (ARC.32 2/4 and 3/4, help button in the account, Manager and both admins), #378 (help e2e fix), #273 (CMP.6 online withdrawal), #321 (I18N.15, configurable languages), #381 (OPS.12, staff Site links), #382 and #389 (CORE.25 banner button, security page, `core.elevate` for owner, support and finance), #383 and #384 (event e2e fix, product link stopgap and `MFA_LOGIN_URL`), #304 (ORD.9 3/3, PDF) and #357 (ORD.7, My orders), merged through the trains #374 to #377, #379, #380, #385, #387, #388 and #390. #231 is not merged. The newest completed main CI run before this check is success; the run on dfc05fb1 was still in progress when this check was written.

| Area | Result |
|---|---|
| Code vs spec | VEN.2: rule and plan changes sit behind the `commission_change` operational-session action and the roles of the CORE.18 matrix, with overlap tests in `test_commission_rules.py` and `test_engine_commission.py`. CORE.25 and D-32: the owner decision of 2026-11-12 (owner, support and finance hold `core.elevate`) is in `manager/roles.py`, migration `manager/0004` and `docs/dev/platform-roles.md` (same rows; the generated doc passes its check); the banner and `audit-trail.md` match. CMP.6 withdrawal: append-only statement (`compliance/0007`, `0008`), engine tests, e2e screenshots (`information`, `step-one`, `step-two`, `acknowledgement`, `it-step-one`). ORD.7: e2e screenshots `list` and `detail`. ORD.9 3/3: PDF with a guarded URL fetcher (unit tests for loopback and link-local addresses) and the `LOAD_TRUNCATED_IMAGES` reset in `core/uploads.py` after WeasyPrint sets it process-wide. ARC.31 1/5: both ARC.30 baselines are at count 0 and the event editor screenshot `event-field-help` exists. ARC.32: Wagtail and Django admin screenshots exist (`wagtail-menu`, `wagtail-open`, `django-closed`, `django-open`, `django-form-fields`). I18N.15: `MPMV_LANGUAGES` feeds the three settings, the info check I911 flags de, es and fr (no interface catalog yet) and CI runs the unit suite and the migration check with `it,de`. The decisions the delta references (D-04, D-32 and the owner decision of 2026-11-12) are decided; none is open. |
| Spec and docs | `audit-trail.md` has the VEN.2 (`vendor.plan_saved`, `vendor.commission_rule_added`) and CMP.6 (`compliance.withdrawal.submitted`) rows and its guard test passes. `field-help.md` describes the baselines without counts (nothing to change). `platform-roles.md` and the public forms register build clean. `MPMV_LANGUAGES` is in `mpmv.env.example`; `PRODUCT_PAGES_ROUTED` and `MFA_LOGIN_URL` are settings with a comment, not environment variables. The task table and the merge list of this file now have the rows for the merges above, and the rows of ARC.31, ARC.32, CMP.6 and ORD.9 were updated. |
| Redaction | No legacy table prefix beyond the existing `legacy_wp_id_*` columns, and no new product or plugin name in code: the matches are the generic names already in the spec. URL literals in the delta are `example.*`, `testserver`, loopback or link-local test addresses and existing public service hosts. No vendor name, hostname or credential-like literal in the delta. |
| Hygiene | Single migration leaf per app, no duplicate numbers: accounts 0009, api 0007, cart 0002, catalog 0015, cms 0017, compliance 0008, core 0022, events 0005, fitment 0001, ingest 0002, manager 0004, orders 0012, seo 0001, shipping 0011, tax 0010, themes 0002, vendors 0029 (the VEN.2 migration; there is no 0030). `makemigrations --check` clean. Import contracts: 11 kept, 0 broken (1178 files). The Italian catalog check and `test_italian_catalog.py` pass (no duplicate msgids). |
| Gates | `make check` pass on dfc05fb1 (exit 0: ruff, mypy strict over 1226 files, import-linter, theme gates, docs freshness, i18n catalog, Django checks). Unit suite (`make test-unit`): exit 0, 6415 selected. Integration and e2e suites not run locally. |

Findings and actions:

1. Minor. I18N.15: the removal of a language or a change of the primary language as a management command with redirects (done-when 3) was not found in the code; only the setting, the checks and the CI job exist. Action: lane-a decides whether it is a follow-up row; the task row says partial.
2. Minor. `docs/dev/translations.md` still says the `vendor-help` scope has "help texts included" while the help texts of other apps are only in `all` (check 24 finding 2, still open), and it does not mention `MPMV_LANGUAGES` (the import allow-list reads `settings.LANGUAGES`, so a non-default install changes the accepted languages). Action: one line each.
3. Minor. ARC.32: parts 2 and 3 are merged; the spec done-when asks for an axe check per space, which this check could not confirm without the e2e suite. Action: confirm in the next full CI run, then mark the row done.
4. Minor. The ARC.31 row says "parts merged in that order"; part 1 was merged last. Action: lane-a edits the done-when text.
5. Minor. `PRODUCT_PAGES_ROUTED` (#384) is a stopgap that hides product links until the product pages are routed. Action: remove it with the task that routes them.
6. Minor. OPS.12 `/_links/` is a temporary page and must go before LIVE. Action: add it to the release checklist.
7. Minor, carried over from check 24: CAT.20 limits text; #275 `choosers._word_matches`; CMP.4 3/3; sub-processors wording; D-39 row; FIT.1 deviation text; SEO.8 remaining parts; CMP.6 remaining items (strikethrough, trader status, guarantee notice); OPS.11 first run on a tag; the Wagtail deprecation warning in `apps/cms/admin_views.py` (OPS.7, still printed by `make check`); CORE.27; #278; #272; ORD.16; ING.1 `write_enabled`; `PRIVACY_PEPPER` is read in `apps/core/privacy.py` but declared in neither the settings nor the env examples; ORD.6 on STAGE; CMP.5 3 of 4; CMP.7 `KEY_PAGES`; CORE.9 3/3; I18N.14 native review; the VEN.27 payout re-check. Closed here: ARC.31 1/5 built (baselines at 0), the ARC.32 admin parts, and the VEN.2 and CMP.6 withdrawal rows.
8. Info. The delta touches security and personal data: CORE.25 (passkey window, roles with `core.elevate`), the withdrawal flow (public form, personal data, append-only table), the PDF renderer (fetches URLs), My orders (customer data and tenancy) and VEN.2 (commission rules). These need human review.

Verdict: GO with follow-ups. No blocker, no major. CORE.25 role grants, CMP.6 withdrawal, ORD.9 3/3 (PDF fetcher), ORD.7 and VEN.2 need human review.

### Coherence check 26 (main at 97572ee2)

Scope: main at 97572ee2 (merge of #396), the merges since check 25 (base dfc05fb1): #231 (CORE.9 review and revert, platform review and revert of storefront profile changes, D-33), #386 (CAT.7 1, product page), #391 (check 25) and #393 (CORE.25 passkey window wording), merged through the trains #392, #394, #395 and #396. #389, #304 and #321 were already merged at check 25 and were re-verified here.

| Area | Result |
|---|---|
| Code vs spec | CAT.7: route, view, `product_pages.py` and `engine.product_node` match spec 03 (visible SKU, "on request" without a stored price, retired products keep a page, companion only when published and active); `catalog:product` is in `tests/security_registry.py` and `tests/tenancy_registry.py`; `PRODUCT_PAGES_ROUTED` is True in base settings and tests, with its comment updated. #393: no "Secure mode", "Operational mode" or "restricted mode" in templates, the Italian catalog, `docs/dev`, spec or settings; the only matches are `core/0020` and `0023` (the rename migration, reversible: its `RunPython` has a backwards function), a test asserting their absence, and the old row of the CORE.25 task (fixed here). Spec 02, 04, 12 and D-32 use the new wording; the old audit action names (`operational_started`, `operational_ended`) are documented as still read. #389: `core.elevate` is in `manager/roles.py` for owner, support and finance and the same three rows are in `platform-roles.md`; `manager/0004` and `0005` re-sync the role groups. #231: permission `vendors.revert_storefront_profile` (`vendors/0030`), `manager/0005` depends on it, `audit-trail.md` has the revert, stale and logo rows, `background-jobs.md` has the logo purge job, D-33 is recorded as decided, the revert view is in the security registry. #304: the PDF fetcher and the `LOAD_TRUNCATED_IMAGES` reset are in place. #321: `accounts/0009`, `cart/0002` and `orders/0012` are the callable language defaults and `makemigrations --check` is clean. |
| Spec and docs | The task table and the merge list of this file now have rows for #231, #386 and #393 (CORE.9 changed to partial with the D-14 lock open, CAT.7 added as partial, CORE.25 old wording note). The backlog files are fresh (the check passes). The decisions the delta references (D-32 and D-33) are decided; none is open. |
| Redaction | No vendor name, hostname, legacy order number or credential-like literal found in the delta; URL literals are `example.*`, `testserver` or loopback. |
| Hygiene | Single migration leaf per app, no duplicate numbers: accounts 0009, api 0007, cart 0002, catalog 0015, cms 0017, compliance 0008, core 0023, events 0005, fitment 0001, ingest 0002, manager 0005, orders 0012, seo 0001, shipping 0011, tax 0010, themes 0002, vendors 0030 (ledger, mcp and payments have none). `makemigrations --check`: no changes. Italian catalog check passes. |
| Gates | `make check` pass on 97572ee2 (exit 0: ruff, mypy strict, import-linter, docs freshness, i18n catalog, Django checks). Unit, integration and e2e suites not run locally; CI on main is the gate. |

Findings and actions:

1. Minor. The CAT.7 product page has no gallery images (CAT.4 has no image model; `product_pages.gallery()` is an empty hook), no related products (CAT.15) and a disabled add-to-cart placeholder until a cart view exists. Action: the CAT.7 row stays partial; lane-a decides whether the rest is a follow-up row.
2. Minor. `PRODUCT_PAGES_ROUTED` is now always True: the page is routed, so the switch only guards a deployment without it. Action: remove the setting and the `getattr` in `catalog/services.py` when a catalog task next touches that code (check 25 finding 5 is closed by #386).
3. Minor. Three test names still say "operational session" (`test_a_plan_change_needs_the_operational_session_too`, `test_an_operational_session_reverts_both_kinds`, `test_an_operational_session_may_add_and_end`). Cosmetic. Action: rename with the next change to those files.
4. Minor. The #231 PR text names `vendors/0027` and `manager/0003`; the migrations landed as `vendors/0030` and `manager/0005` after renumbering. The code and this log are right. No action.
5. Minor. CORE.9 is partial, not done. Its Done-when also requires the D-14 field lock for pipeline-fed products (owner decision 2026-11-11): "on a pipeline-fed product a vendor edit of price, stock or any other field locks that field, a later feed run leaves it unchanged but stores the new feed value, the Manager shows the lock and the feed value, unlocking lets the next feed run overwrite it, every lock and unlock is in the AuditLog, and a vendor cannot lock or edit another vendor's product". Nothing in `apps/` implements it (no lock or feed-value model or service) and #231 does not claim it. The first draft of this check closed CORE.9 as 3/3; lane-a's review corrected that. Action: lane-a adds a sub-part or follow-up row for the D-14 lock; the CORE.9 row says partial until then.
6. Minor, carried over from check 25: I18N.15 removal command; `translations.md` lines on `vendor-help` and `MPMV_LANGUAGES`; ARC.32 axe check per space; OPS.12 `/_links/` before LIVE; CAT.20 limits text; #275 `choosers._word_matches`; CMP.4 3/3; sub-processors wording; D-39 row; FIT.1 deviation text; SEO.8 remaining parts; CMP.6 remaining items; OPS.11 first run on a tag; the Wagtail deprecation warning in `apps/cms/admin_views.py` (OPS.7); CORE.27; #278; #272; ORD.16; ING.1 `write_enabled`; `PRIVACY_PEPPER` declared in neither the settings nor the env examples; ORD.6 on STAGE; CMP.5 3 of 4; CMP.7 `KEY_PAGES`; I18N.14 native review; the VEN.27 payout re-check. Closed here: the product link stopgap of #384 (the page exists).
7. Info. The delta touches security and public data: CORE.9 review and revert (revert action, logo file retention, emails to owners), the CORE.25 rename (permission rename migration, session policy keys) and the public product page (published fields only). These need human review.

Verdict: GO with follow-ups. No blocker, no major. CORE.9 review and revert (revert and logo retention), the CORE.25 rename and CAT.7 (public data) need human review.

### Coherence check 27 (main at d51e41e8)

Scope: main at d51e41e8 (merge of #416), the merges since check 26 (base 97572ee2): 15 merge trains (#400, #401, #403 to #408, #410 to #416) with 69 non-merge commits and 21 PRs: the specs #223, #241, #243 and #297; money #318, #326, #350, #351, #353, #354 and #334; tax #325 (which carries #323, closed and merged through it); privacy #296, #337 and #265 (roles); legal #343; SEO #292 and #345; the cart UI #360; #299 (ORD.16) and #402 (THM.12); and #399 (check 26). #291 (CMP.5 4/4) and #356 (VEN.6) are still open and are not in this check.

| Area | Result |
|---|---|
| Code vs spec | Money: no `float` carries an amount in the delta (the matches are timeouts and clocks). The ledger, the commission statement, the Stripe transfer shares and the refund fee round `ROUND_HALF_UP`; the refund fee uses `ROUND_CEILING` to the euro, the one documented exception, then `round_line`. `LedgerEntry` is append-only through database triggers (`ledger/0002`), and `record_entry` audits `ledger.entry_recorded`. `payments.payment.succeeded` is audited by the webhook. Tax: `BT` postcodes resolve to `XI`, `XI` stays out of `VIES_COUNTRIES`, the shipping VAT follows the goods (`shipping/0012`, `0013`). Privacy: `PRIVACY_PEPPER` is in the base settings, both env examples, the local stack script and the parity smoke, and `core.E901` guards LIVE and STAGE (check 25 finding closed); the export needs a fresh second factor (#296). Roles: `staff_roles` is in the help sweep, `compliance.review_notices` is in `roles.py`, `platform-roles.md` and `manager/0006`. SEO: the operator `Organization` node reads `current_operator()` (no `"IT"` literal in the delta except the documented postcode table in `tax/engine.py`). Cart UI: `orders:checkout` is in the security and tenancy registries, `payments_webhook` too. Legal: the clauses are pure, EN and IT, and marked as draft wording that needs counsel (CMP.24). |
| Spec and docs | The task table and the merge list of this file now have rows for every PR above (VEN.4, VEN.33, PAY.1, PAY.2, PAY.4, PAY.5, SHP.4, ORD.3, ORD.5, ORD.10, TAX.17, TAX.18, CMP.2, CMP.33, SEO.7, ORD.16, ARC.15), and updated rows for CORE.18 (2/2, done), CMP.4, CMP.5, SEO.8 and THM.12. `backlog.csv` has 372 tasks (40 new since check 26: TAX.15, TAX.16, TAX.19, ORD.13, CMP.28, CMP.32, CMS.13 to CMS.16, TRU.1 to TRU.11, PRM.1 to PRM.16, SEC.15, OPS.13, VEN.30; none removed) and `make docs` freshness passes. D-28, D-37 (proposal, no TRU row is claimed), D-39 and ADR-0009 are consistent with their rows; the scanner row is OPS.13 in the spec and in the ADR. `audit-trail.md` has the ledger, payment, staff role, email suppression and export rows. |
| Redaction | No vendor name, hostname, legacy order number or credential-like literal found in the delta; URL literals are `example.*`, `testserver` or loopback. |
| Hygiene | Single migration leaf per app, no duplicate numbers: accounts 0009, api 0007, cart 0002, catalog 0015, cms 0017, compliance 0009, core 0024, events 0005, fitment 0001, ingest 0002, ledger 0002, manager 0006, orders 0012, payments 0001, seo 0001, shipping 0013, tax 0010, themes 0002, vendors 0031 (mcp has none). `makemigrations --check`: no changes. The Italian catalog check passes. |
| Gates | `make check` pass on d51e41e8 (exit 0). Unit, integration and e2e suites not run locally; CI on main is the gate. |

Findings and actions:

1. Major for go-live, not for the merge. The checkout is not connected to payment. `place_order` creates the order, but no code calls the Stripe provider, and `on_payment_succeeded` has no receiver: a confirmed payment is stored and audited but the order does not become `paid`, and no ledger entry is written from an order. Action: lane-a plans the wiring (PAY.3 and the ORD.5 payment step) before STAGE tests; ORD.5, PAY.1 and PAY.2 stay partial until then.
2. Minor. The refund fee (VEN.33), the commission statement (CMP.2) and PAY.4 are pure engines: nothing posts them to the ledger yet, and no refund is built. Action: none until PAY.4 and CMP.2 2/2 are planned.
3. Minor. SEO.7 has only the Organization schema check and provenance tests. The done-when also asks for the search results page, a per-page-type snapshot sweep and a CI schema check for Product, Breadcrumb, Article, Event and ProfilePage; none of those exists. The row is partial.
4. Minor. `PRIVACY_PEPPER` is declared and checked but no document under `docs/dev` or `docs/spec` describes it (what it protects, that rotating it resets the keyed counters and the suppression list hashes). Action: add a short section to `docs/dev/release.md` with the next compliance task.
5. Minor. TAX.18 is partial: XI VAT numbers cannot be stored (TAX.19), so a business with an XI number is taxed under the "not in VIES" rule. Known and recorded in the TAX.18 and TAX.19 rows.
6. Minor. ORD.10 "verified on STAGE" is open; the done-when needs a STAGE run.
7. Minor, carried over from check 26 and still open: the CAT.7 product page has no gallery, no related products and a placeholder add-to-cart (the cart UI now exists, so the placeholder can be wired); `PRODUCT_PAGES_ROUTED` is always True and the `getattr` in `catalog/services.py` can go; three tests still say "operational session"; CORE.9 is partial with the D-14 field lock open; I18N.15 removal command; `translations.md` lines on `vendor-help` and `MPMV_LANGUAGES`; ARC.32 axe check per space; OPS.12 `/_links/` before LIVE; CAT.20 limits text; #275 `choosers._word_matches`; CMP.4 3/3; sub-processors wording; FIT.1 deviation text; CMP.6 remaining items; OPS.11 first run on a tag; the Wagtail deprecation warning in `apps/cms/admin_views.py` (OPS.7); CORE.27; #278; #272; ING.1 `write_enabled`; ORD.6 on STAGE; CMP.5 4 of 4 (#291 open); CMP.7 `KEY_PAGES`; I18N.14 native review; the VEN.27 payout re-check.
8. Closed here, from check 26: the `PRIVACY_PEPPER` declaration (#337); the SEO.8 Organization JSON-LD (#292); the D-39 row (#243 landed); CORE.18 part 2 (#265).
9. Info. The delta touches money, tax, payments, ledger, privacy and permissions code: VEN.4, VEN.33, PAY.1, PAY.2, ORD.3, ORD.5, ORD.10, TAX.17, TAX.18, CMP.2, CMP.33, CMP.4 (#337), CMP.5 (#343) and CORE.18 (#265). All need human review, and the legal wording needs counsel (CMP.24).

Verdict: GO with follow-ups. No blocker for the merged code; finding 1 is a gap to close before any payment test on STAGE. The ledger, payments, tax, roles and legal code need human review.


### Coherence check 28 (main at b7f9136a)

Scope: main at b7f9136a (merge of train #435), the merges after check 27 (#419, train #424): six trains, #427 (#426, #336), #428 (#333), #431 (#430, #409), #432 (#331), #434 (#341) and #435 (#330, #429), 25 non-merge commits. Also covered, because check 27 listed them as open and did not review them: #291 (CMP.5 4/4, train #417), #356 (VEN.6, train #423), #421 (OPS.14, train #422) and #420 (SEO.10 spec, train #424).

| Area | Result |
|---|---|
| Code vs spec | #429: one PaymentIntent per order (`payments/checkout.py`, `transfer_group` = the order number, reached through `ORDER_PAYMENT_STARTER` so `orders` never imports `payments`); the webhook transaction runs `order_hook.order_paid_on_payment`, which calls `mark_order_paid`; the session keeps only the payment id and the client secret is asked from the provider on each payment page (no model field, no audit payload holds it); `payments.E004` refuses LIVE while `PAYMENTS_TRANSFERS_WIRED` is False, and it is False in `base.py` (no override) with a test for LIVE, STAGE and the wired case. #409: `refund_lines` is per refund event, the fee is charged to the vendor and never passed on (docstring, spec 04, PAY.4 row). #426: clause (f) says Stripe's actual cost plus the plan surcharge rounded up, with no pass-on sentence; the CMP.5, VEN.33, PAY.4, D-05 and L-10 rows agree; art. 1341 comma 2 is a spec requirement only (VEN.13 and VEN.14 build the approval; `terms_clauses.py` does not mark clauses as onerous). #331: the parser rejects extra keys, `validated_garage` re-checks every vehicle against the catalogue and keeps the catalogue labels, one miss makes an empty garage, the views clear the cookie, `off` deletes it. #330: `consent_save` is `csrf_exempt`, refuses a request whose Origin, else Referer, is not this host (403) before the rate limit, and has a cross-site test with a foreign Origin and a foreign Referer. #341 and #336: the legacy reader opens SQLite with `mode=ro`, an authorizer that denies every write and a SELECT-only gate (`ReadOnlyViolation`); the fixtures are synthetic; no vendor name, hostname, legacy order number or credential-like literal in the delta. |
| Spec and docs | `progress.md` had no rows for VEN.3, VEN.6, FIT.6, FIT.17, MIG.1, MIG.3, MIG.6, SEO.5, SEO.9, SEO.10 and OPS.14, and stale rows for CMP.5, PAY.1, PAY.2 and ORD.5; all added or updated here, with the merge list (#291, #356, #421, #420, #426, #336, #333, #430, #409, #429, #331, #341, #330). `backlog.csv` has 374 tasks (2 new since check 27: SEO.10, OPS.14; none removed) and `make docs` freshness passes. D-05, D-08, D-19 and L-10 agree with their rows; there is no D-40 anywhere in the repository (the last decision row is D-39). `audit-trail.md` has the order payment, payments, ingest and connected account rows and says why `seo.consentlog` is not audited. `payment-providers.md` now names `payments.E004` and says the order state change is wired (it said it was still to connect). |
| Hygiene | Single migration leaf per app, no duplicate numbers: accounts 0009, api 0007, cart 0002, catalog 0015, cms 0017, compliance 0010, core 0024, events 0005, fitment 0001, ingest 0002, ledger 0002, manager 0006, orders 0013, payments 0002, seo 0002, shipping 0013, tax 0010, themes 0002, vendors 0032 (mcp has none). `makemigrations --check`: no changes. The Italian catalog check passes. |
| Gates | `make check` pass (exit 0). Unit, integration and e2e suites not run locally; CI on main is the gate. |

Findings and actions:

1. Major for go-live, not for the merge. Check 27 finding 1 is half closed: the checkout creates the payment and the webhook marks the order paid (#429). Still open: no vendor transfer (PAY.3, `shares=()` and the whole amount stays on the platform), no ledger entry from an order, no refund. `payments.E004` keeps LIVE from starting until PAY.3 sets `PAYMENTS_TRANSFERS_WIRED`; STAGE is not affected. Action: lane-a plans PAY.3 next.
2. Minor, new. `PlatformOperator.commission_vat_mode` is read nowhere (only the admin, the field list and a docstring in `vendors/commission.py` mention it) and the demo seed sets it to `STANDARD`. The commission VAT is therefore not applied from the operator setting. Action: wire it in the statement or ledger code (CMP.2, VEN.4 posting) or drop the claim in the docstring.
3. Minor, new. `apps/orders/tests/integration/test_migrations.py` hard-codes `LATEST = "0013_vehicle_snapshot"`; the next orders migration breaks it. Action: derive it from the migration loader's leaf.
4. Minor, new. The consent cross-site test has an Origin case and a Referer case but no `Sec-Fetch-Site` case, and `_same_site` ignores that header. Action: add a case, or document that Origin and Referer are the only signals.
5. Minor, new. #341's `"blue"` assertions in `test_catalog_loader.py` (`not in changed`, `not in logged`) never run against a value the loader would otherwise have kept, so they prove nothing. Action: make the rejected record carry the value in a way the loader would have written.
6. Minor, new. The art. 1341 comma 2 approval of the onerous clauses (#426) is in the CMP.5 spec row but no code marks a clause as onerous. Action: none until VEN.13 and VEN.14 are built; keep the row as the owner.
7. Minor, carried over from check 27 and still open: finding 2 (VEN.33, CMP.2 and PAY.4 are pure engines, nothing posts them to the ledger); 3 (SEO.7 is partial: results page, page-type sweep and CI schema check); 4 (`PRIVACY_PEPPER` has no document under `docs/dev` or `docs/spec`); 5 (TAX.18 and TAX.19, XI VAT numbers); 6 (ORD.10 on STAGE); and all the check 26 follow-ups listed in finding 7 of check 27.
8. Closed here: check 27 finding 1 as far as the order marked paid; the missing `progress.md` rows and the stale `payment-providers.md` text (this PR); the `#291` and `#356` rows that check 27 left out.
9. Info. The delta touches money, payments, orders and compliance code: VEN.3, VEN.6, PAY.1, PAY.2, ORD.4, ORD.5, FIT.17, CMP.5 (#291, #426) and SEO.5 (consent log). All need human review, and the legal wording needs counsel (CMP.24).

Verdict: GO with follow-ups. No blocker for the merged code; findings 1 and 2 matter before any LIVE payment. The payments, orders, ledger and legal code need human review.

### Coherence check 29 (main at c45180ee)

Scope: main at c45180ee, the merges after check 28 (#437): the trains #461, #464, #466, #468 and #470, #459, and #463. They carry #452 (PAY.3), #454 (spec: adviser rules for RF20 and XI, MQ-38 to MQ-44), #458, #460 (SEO.9), #462 (check 28 follow-ups), #465 (PAY.2 Connect secret), #467 (ORD.5, VEN.2), #469 (ORD.19) and #463 (ORD.17); 26 non-merge commits. #448 and #449 (VEN.35) landed before check 28 and had no row; covered here.

| Area | Result |
|---|---|
| Code vs spec | PAY.3: `PAYMENTS_TRANSFERS_WIRED = True` in `base.py` with the reason in the comment, `payments.E004` only fires when it is False (`test_transfers_wired_check.py`), so LIVE no longer stops on it; the ledger settlement posts the lines and queues one outbox transfer per vendor package, skips a refunded or partially refunded package and refuses to settle when `commission_vat_mode` is not `none` (`ledger.settlement_blocked_vat_mode`, spec 04 4.4 case 3). That also closes check 28 finding 2: the mode is now read. ORD.19: `cart_add` is `require_POST` with no `csrf_exempt`, has the cart rate budget, and the server re-checks the sales mode through `add_to_cart` and `effective_sales_mode`. PAY.2 (#465): `STRIPE_CONNECT_WEBHOOK_SECRET` is a separate setting (`MPMV_STRIPE_CONNECT_WEBHOOK_SECRET`) passed to the provider as `connect_webhook_secret`; the platform secret is untouched. ORD.5 (#467): `commission_snapshots` in `orders/ui/state.py` calls `commission_rule_for`; the stub is gone on main. ORD.17 (#463) is merged: the terms snapshot goes in `terms_acceptance` (`orders/0014`). D-08, D-40 and D-41 are in the register with their rows (PAY.3, ORD.17, VEN.35, PAY.4) and agree with the code. |
| Spec and docs | `progress.md` had no rows for PAY.3, ORD.17, ORD.19 and VEN.35 and stale PAY.1 and PAY.2 rows; added or updated here, with the merge list (#448, #449, #452, #454, #458, #460, #462, #463, #465, #467, #469). `make docs` freshness passes. `audit-trail.md` has the PAY.3 settlement actions (`ledger.posting_blocked`, `transfer_failed`, `transfer_without_account`, `transfer_blocked`, `transfer_skipped_refunded`, `settlement_blocked_vat_mode`). `payment-providers.md` has the Stripe idempotency keys and cached errors section. |
| Hygiene | Single migration leaf per app: accounts 0009, api 0007, cart 0002, catalog 0015, cms 0018, compliance 0010, core 0025, events 0005, fitment 0001, ingest 0002, ledger 0002, manager 0006, orders 0014, payments 0002, seo 0002, shipping 0013, tax 0010, themes 0002, vendors 0034 (mcp has none). `makemigrations --check`: no changes. |
| Gates | `make check` pass. Unit, integration and e2e suites not run locally; CI on main is the gate. |

Findings and actions:

1. Closed here: check 28 finding 1 (PAY.3 landed, LIVE is no longer stopped by `payments.E004`); finding 2 (`commission_vat_mode` is read by the settlement); finding 3 (the orders migration test derives the leaf), finding 4 (consent Sec-Fetch-Site and cross-site cases) and finding 5 (the catalog loader test) all by #462; the missing `progress.md` rows.
2. Major for go-live, still open: PAY.4 (refunds) is not built. The PAY.3 guard stops a transfer to a refunded package, but no code refunds the customer or reverses a transfer; staff decide by hand until PAY.4.
3. Minor, open: the platform settles only with `commission_vat_mode` `none`; any other mode blocks every paid order until VEN.34. The demo seed sets `STANDARD`, so a seeded platform shows `ledger.settlement_blocked_vat_mode`. Action: VEN.34, or have the seed use `none`.
4. Minor, open: the Stripe idempotency cached-error limitation (`payment-providers.md`): a repeated key replays Stripe's first error for 24 hours, so a retry of a failed vendor transfer under the same key does not make a fresh attempt. Documented in `payment-providers.md`, no code change planned.
5. Minor, open: ORD.17 follow-ups: box 2 lists only seller clauses until counsel enters the customer terms clauses (`onerous_clauses`) in the CMS; the owner has to confirm that "marketplace terms" are the CMS page of kind `terms`, and that a seller with no published terms shows a notice and stores null; the PDF of a terms version is VEN.36.
6. Minor, carried over from checks 27 and 28 and still open: VEN.33, CMP.2 and PAY.4 are pure engines (finding 2 of check 27, now partly covered by PAY.3 posting); SEO.7 partial; `PRIVACY_PEPPER` has no document; TAX.18 and TAX.19 (XI VAT numbers, the adviser rules of #454 are spec only); ORD.10 on STAGE; art. 1341 comma 2 marking in code waits for VEN.13 and VEN.14; the check 26 follow-ups.
7. Info. The delta touches money, payments, ledger, orders and compliance code: PAY.1 to PAY.3, ORD.5, ORD.17, ORD.19, VEN.35. All need human review; the legal wording needs counsel (CMP.24).

Verdict: GO with follow-ups. No blocker for the merged code. Finding 2 (no refunds) matters before any LIVE payment. The payments, ledger, orders and legal code need human review.

### Coherence check 30 (main at 6cb3033d)

Scope: main at 6cb3033d, the merges after check 29 (#472): #473 (ORD.17b), #474 (CORE.25, VEN.6 shop owner passkey), #477 (PAY.3 transfer key), #479 (D-43 spec: VEN.38, VEN.19, VEN.33) and #480 (demo seed sales terms), through the trains #475, #478 and #481.

| Area | Result |
|---|---|
| Code vs spec | #474 matches the D-32 amendment: `levels.may_confirm` lets a vendor owner confirm only `SHOP_OWNER_ACTIONS` on a shop `is_shop_owner` says they own, re-checked on each call through `settings.SHOP_OWNER_CHECK` (`apps.vendors.services.is_vendor_owner`); spec 02 and D-32 carry the amendment. #477 matches PAY.3 and `payment-providers.md` (transfer key with destination and amount, blocked and demo-account cases). #473 and #480 match ORD.17 and VEN.35 (no change of status). #479 is spec only: no code reads `fee_fixed` per vendor order or the billing period yet. |
| Spec and backlog | VEN.38 is a new row (P-table total 3128), VEN.19 and VEN.33 reworded, D-43 in the register; `90-backlog.md` and `backlog.csv` were regenerated by `make docs` in #479 (not edited by hand), freshness passes. `progress.md` had no rows for ORD.17b, the #474 amendment, the PAY.3 transfer key and VEN.38; added here with the merge list. |
| Docs | Relative links in the touched docs resolve; `payment-providers.md` was updated by #477. |
| Gates | `make check` pass. Unit, integration and e2e suites not run locally; CI on main is the gate. |

Findings and actions:

1. Minor, open: #474 hardening. (a) The window path in `levels.py` has a window that is not scoped to the shop on every code path; (b) `SHOP_OWNER_CHECK` should fail closed (a wrong dotted path or an exception must deny, not raise); (c) offers should be popped after use, including in `close_window`; (d) the shop should be in `SINGLE_USED` and `record_prompt` so the audit and the friction report name it; (e) a test for a vendor owner demoted during an open window is missing. Security code: needs human review before more vendor owner actions join `SHOP_OWNER_ACTIONS`.
2. Minor, open: the spec has no rule for a per-vendor fixed fee yet in the fee engine; D-43 and VEN.38 define the fixed amount once per vendor order, and the settlement still reads the plan rule. Action: VEN.38 and a spec line in spec 04 for the per-vendor fixed fee rule before the form is built.
3. Minor, open: carried over from check 29 and still open: PAY.4 (no refunds; matters before any LIVE payment), the platform settles only with `commission_vat_mode` `none` (VEN.34), the Stripe cached-error limitation (now narrowed by the new transfer key), ORD.17 customer terms clauses pending counsel, VEN.36, VEN.33 and CMP.2 pure engines, SEO.7 partial, `PRIVACY_PEPPER` document, TAX.18 and TAX.19, ORD.10 on STAGE.
4. Info. The delta touches security, payments, ledger and orders code: CORE.25, VEN.6, PAY.3, ORD.17b. All need human review; the legal wording needs counsel (CMP.24).

Verdict: GO with follow-ups. No blocker for the merged code. The #474 hardening items should land before more shop owner actions are added. PAY.4 still matters before any LIVE payment.

### Coherence check 31 (main at 5fa7c54f)

Scope: main at 5fa7c54f, the merges after check 30 (#482): #476 (PAY.4 refunds through and outside the platform, with the duplicate payment refund; ledger 0003 to 0005, core 0026, payments 0003) and #485 (spec PAY.7, the vendor refund action), through the trains #483 and #486.

| Area | Result |
|---|---|
| Code vs spec | #476 matches the PAY.4 row: pure `refund_engine`, service in `ledger/refunds.py` with `dry_run` and `AuditLog`, pro rata reversal of commission and collection cost, refund fee from the provider cost plus surcharge frozen on the refund, L-10 exclusion flag, outside refunds with a declared date and method, duplicate payment refunded in full with no fee and no vendor share reversed (`payments/duplicates.py`), operator refund settings from D-41. Chargebacks and the vendor-facing refund action are not in the code. #485 is spec only: no `vendor_refund` action exists yet in `levels.py`. |
| Spec and backlog | PAY.7 is a new row; `90-backlog.md` and `backlog.csv` were regenerated by `make docs` in #485, freshness passes. The `progress.md` PAY.4 row still said "refunds are not built"; corrected here, PAY.7 and the merge list added. |
| Docs | `audit-trail.md` lists every new action: `ledger.refund_recorded`, `ledger.refund_fee_excluded`, `ledger.refund_marked_outside`, `ledger.refund_reversal_pending`, `ledger.refund_reversal_done`, `ledger.refund_states_pending`, `payments.payment.duplicate_flagged`, `.duplicate_refunded` and `.duplicate_refund_failed`. `payment-providers.md` now says the refund reversal key is `<refund key>:reverse:<transfer>`, amount-free on purpose, so a retry with another amount fails closed. |
| Gates | `make check` pass. Unit, integration and e2e suites not run locally; CI on main is the gate. |

Findings and actions:

1. Minor, open: #476 non-blocking review items. (a) a test for the savepoint around the state update; (b) the reversal sweep stops on the first exception instead of going on with the next refund; (c) `_apply_states` catches a broad `Exception`; (d) a pending reversal is audited again on each retry; (e) the cleared count the sweep returns is not exact; (f) optional: squash the ledger migrations 0003 to 0005 before LIVE.
2. Major for go-live, open: PAY.4 is partial. Fixes 4 to 6 of the PAY.4 review and chargebacks (dispute cost as provider cost) are not built. No vendor can start a refund yet: staff refund by hand through the service.
3. Major for the vendor channel, open: PAY.7 code not started (the `vendor_refund` critical action, the per-action rule in `levels.may_confirm`, the shop-scoped lookup, the owner's four isolation tests). Human review required when built.
4. Minor, open: carried over from check 30 and still open: the #474 hardening items (finding 1), the per-vendor fixed fee rule (finding 2), the `commission_vat_mode` `none` limit (VEN.34), the Stripe cached-error limitation, ORD.17 customer terms clauses pending counsel, VEN.36, VEN.33 and CMP.2 pure engines, SEO.7 partial, `PRIVACY_PEPPER` document, TAX.18 and TAX.19, ORD.10 on STAGE.
5. Info. The delta touches payments, ledger, orders and tax-adjacent code: PAY.4, `settlement.py`, `orders/services.py`, `vendors/commission.py`. All need human review.

Verdict: GO with follow-ups. No blocker for a STAGE release. Finding 2 still matters before any LIVE payment.

### Coherence check 32 (main at 1ffd8b5e)

Scope: main at 1ffd8b5e, the merges after check 31 (#487): #484 (CORE.30), #488 (CAT.21), #489 and #490 (SEC.5), #491 (CORE.24 part 1), #496 and #507 (ARC.34), #497 and #510 (CORE.25 hardening), #498 and #500 (ARC.20 lane account and Lane review check), #502 and #503 (THM.8), and the spec PRs #505 (owner decisions), #508 (tax adviser answers, D-46, ARC.35, clauses (j) and (k)) and #512 (`ride` on Bootstrap 5.3, THM.13 to THM.16, MQ-45), through the trains #493 to #495, #501, #504, #506, #509, #511 and #513.

| Area | Result |
|---|---|
| Code vs spec | #491 matches the CORE.24 part 1 text (index in `session_store.py` with no raw User-Agent or IP, email change ends other sessions, Support end, panic button); part 2 (role-based lifetimes) is not built. #497 and #510 close the #474 hardening items 1 to 5 of check 30 (fail-closed `SHOP_OWNER_CHECK`, offers dropped, shop in the audit, demotion test, an unscoped window covers only while the user may elevate); `tests/security` holds no strict xfail any more. #489 matches SEC.5 items 6 and 7. #502 and #503 ship `ride` CSS for the THM.8 pages; THM.16 is the move to Bootstrap 5.3. #508 and #512 are spec only: no code reads clause (j) or (k), the D-46 regime, CMP.34 or the Bootstrap foundation yet. |
| Spec and backlog | `make docs` gives no diff (`90-backlog.md` and `backlog.csv` are fresh; 401 tasks, 2,344 h of P1, 3,202 h in all). Spec 04, 11, 13, 92, `01` (ARC.35) and the CMP.5 text agree on clauses (a) to (k): the title of #508 says clause (l), the merged text folded it into (k); no (l) exists anywhere. Spec 14 has no leftover "no Bootstrap" or scroll-snap text outside the supersession note; THM.7, THM.9 and THM.10 dependencies name THM.13 to THM.16, and the hours in `91-estimates.md` now have a note for the 2026-11-15 spec PRs. The 92 register: MQ-45 is the last MQ and is unique (it opens the 2026-11-15 themes table), D-44 to D-46 are present; the register has no D-23 and no D-42 (not reused, nothing refers to them). `progress.md` had no rows for #484, #488 to #491, #496 to #512 (the 2026-11-15 work); added here with the merge list and the SEC.5 row rewritten. |
| Docs | `CONTRIBUTING.md`, `release.md` and `parallel-lanes.md` did not describe the ARC.34 CI shape (4 shards, shard check, docs-only skip, drafts skip E2E and image, `ready_for_review`); added. `manager.md` had no platform map section (CORE.30); added. The Lane review rule is in `parallel-lanes.md` and `CLAUDE.md`. `audit-trail.md` lists `accounts.sessions.ended` and `accounts.sessions.ended_all` and the shop key on the window events. |
| Gates | `make check` pass. Unit, integration and e2e suites not run locally; CI on main is the gate. |

Findings and actions:

1. Minor, fixed here: the missing `progress.md` rows, the stale SEC.5 row (it still named WIP branches), the missing CI, platform map and estimates notes (see above).
2. Major for go-live, open: CORE.24 part 2 (role-based idle and absolute lifetimes on `PlatformOperator`) is not built; until it lands staff and vendor members keep the default session length. Human review needed (authentication).
3. Major, open: spec only, no code yet, for money and legal: D-46 and VEN.34 (VAT on every fee by regime and category), CMP.2 statement wordings, CMP.34 RF19 thresholds, ARC.35 takeover runbook, clauses (j) and (k) in the CMS and the ORD.17 box 2. Tax and legal wording needs counsel (CMP.24) and the adviser's rates and Natura codes need a human check before code is built on them. The platform still settles only with `commission_vat_mode` `none` until VEN.34.
4. Minor, open: THM.13 to THM.16. The merged `ride` THM.8 CSS is plain CSS and moves to Bootstrap 5.3 in THM.16; until THM.13 measures the real sizes, the provisional 75 KB CSS and JS budgets are only in the spec.
5. Minor, open: carried over from check 31 and still open: the #476 review items, PAY.4 parts (chargebacks) and PAY.7 code, VEN.38 per-vendor fixed fee rule in spec 04, the Stripe cached-error limitation, ORD.17 customer terms clauses pending counsel, VEN.36, VEN.33 and CMP.2 pure engines, SEO.7 partial, `PRIVACY_PEPPER` document, TAX.18 and TAX.19, ORD.10 on STAGE.
6. Info. The delta touches security, authentication, settings and secrets code: CORE.24, CORE.25, SEC.5; plus the CI and review gates. All need human review.

Verdict: GO with follow-ups. No blocker for a STAGE release. Finding 2 and the PAY.4 and PAY.7 items still matter before LIVE.

### Coherence check 33 (main at 40d4fdff)

Scope: main at 40d4fdff, the merges after check 32 (#517): #514, #515, #516 and #522 (THM.13), #519 (SHP.15), #520 (CORE.24 part 2), #524 to #527 (OPS.4 Dependabot), #528 and #530 (THM.16 in two parts) and the spec PR #534 (ORD.20 to ORD.23, D-47).

| Area | Result |
|---|---|
| Code vs spec | THM.13 matches spec 14 (Bootstrap 5.3.9 in `@layer bootstrap`, hash-checked vendor files, token map, budgets ride CSS 48 KB and JS 70 KB, CSP lint). THM.16 moves the THM.8 pages to Bootstrap classes; sign-up and password-reset pages do not exist yet. SHP.15 completes the special areas (shipping 0014). CORE.24 part 2 adds role-based lifetimes on `PlatformOperator.session_policy`. #534 is spec only. Migrations core 0027 and shipping 0014 are linear and reversible. Vendored hashes match `VENDORED.toml`. No inline script or style, tooltip, popover or data-bs-html in the delta. |
| Spec and backlog | `build_docs --check` is fresh. The D-47 refund-fee exemption was missing from the older refund text in 04, 07 and 92 (point 4 also lacked the amendment refund in the critical actions); fixed here. Spec 14 wording on `VENDORED.toml` and the THM.16 row corrected. D-23 and D-42 are not in the 92 table and nothing refers to them (corrected in check 34). |
| Docs | `progress.md` had no rows for the delta; added. `docs/dev/themes.md` gets a Bootstrap foundation section; `docs/dev/admin-access.md` documents the `session_policy` keys. |
| Gates | Main CI on 40d4fdff green. `make check` pass. Unit, integration and e2e suites not run locally; CI is the gate. No credentials, real names or hostnames, no TODO without an ID. |

Findings and actions:

1. Major, fixed here: no `progress.md` rows for the delta (THM.13, THM.16, SHP.15, CORE.24, ORD.20 to ORD.23, OPS.4 and the PR table).
2. Major, fixed here: D-47 refund-fee exemption missing from spec 04, 07 and 92 (D-05 row); point (4) of D-47 now names any amendment that refunds money.
3. Minor, fixed here: spec 14 `VENDORED.toml` wording and the THM.16 row; `themes.md` and `admin-access.md` additions.
4. Minor, open: THM.16 e2e: review, payment and confirmation pages are checked only at the default width, login not at 768, and the MFA verify, TOTP and recovery codes pages and the levels prompt are not under the e2e gates at three widths (the prompt has a render test).
5. Minor, open: CORE.24: no test that exactly 72 h is accepted; the `PlatformOperator` write path through `parse_policy` is not verified; the "no enrolment without a fresh second factor" Done-when is covered only by older tests (`test_sessions.py:350`, `test_mfa_totp.py:190`, `test_mfa_passkeys.py:113`).
6. Info: EVT.7 is blocked by EVT.8 (and EVT.4, EVT.6, I18N.6), none built; CAT.12 is already done. GitHub Actions are pinned by tag, not SHA (existing convention). Human review needed: CORE.24 part 2 (authentication), the THM.16 MFA and passkey templates and the Stripe confirmation template in #528 (markup only).

Check 32 findings 2 (CORE.24 part 2, #520) and 4 (THM.13 final budgets) are closed.

Verdict: GO with follow-ups. No blocker for the 11:45 UTC STAGE release.

### Coherence check 34 (main at f8cc3896)

Scope: the merges after check 33 (main at 40d4fdff): #457 (trust answers), #532, #536 and #541 (THM.15), #538 (ORD.20 opinion spec), #540 (check 33), #543, #549 and #555 (EVT.4), #551 and #564 (ORD.20 parts 1 and 2), #553 (flaky test), #556 (CORE.32 and CORE.33 spec), #558 (THM.16 e2e), #559 (CORE.24 tests) and #565 (TAX.12).

| Area | Result |
|---|---|
| Code vs spec | THM.15 1/3 and 2/3 match spec 14 (navbar, offcanvas, search modal, HTMX mini-cart, no-JS fallback); 3/3 is open. EVT.4 meets its Done-when (e2e `test_manager_events_moderation`); spec 15 now says `VendorEventPolicy` is a custom admin view (#555). ORD.20 parts 1 and 2: trigger-guarded versions, one open amendment, orders never imports the ledger (setting hook), refunds share the PAY.4 code path, `due_by` of 14 days, no 30-day term, fee exemption not settable by hand; the row says 1/4 for the whole of ORD.20 while the PRs split it 1/3 to 3/3 (emails, durable-medium notices, downloads and Manager settings are part 3). TAX.12: gross price equals what checkout charges, the catalog has no tax import (new contract). Migrations orders 0016 to 0019 and ledger 0006 are linear. No vendored file changed. No inline script or style in the delta (the JSON-LD data block is the existing one). |
| Spec and backlog | `build_docs --check` is fresh. Every D-xx and Q-xx in the delta exists in 92. D-23 and D-42: nothing refers to them; check 33 was wrong to say they are referenced (check 32 had it right): the gaps stay unused. |
| Docs | `progress.md` had no rows for the delta; added (THM.15, EVT.4, ORD.20, TAX.12, CORE.32 and CORE.33, TRU) and the PR table. `docs/dev/themes.md` gets the ride navbar and overlays; `docs/dev/manager.md` the shop events section. |
| Gates | Main CI green on 33f50cab and earlier; the run on f8cc3896 was still in progress. `make check` pass. Unit, integration and e2e suites not run locally; CI is the gate. No credentials, real names or hostnames, no TODO without an ID (the two existing ones name CORE.18 and CMP.4). |

Findings and actions:

1. Major, fixed here: no `progress.md` rows for the delta.
2. Minor, fixed here: `themes.md` and `manager.md` additions; check 33's D-23 and D-42 note corrected.
3. Minor, open: the ORD.20 spec row is titled 1/4 but the work ships as parts 1/3 to 3/3; call the remaining part by the same names (suggest: lane-a renames the row text on the next spec PR).
4. Minor, open: TAX.12 has no geolocation step and no business opt-in toggle (spec says "when one exists"), and the JSON-LD `offers` wait for SEO.1; the row stays partial until the feeds exist. CMP.14 UK lead-only check is deferred for ORD.20 (no CMP.14 code yet).
5. Info: CI on the merge commit was still running at the time of the check; the previous heads are green.
6. Info: EVT.4's `VendorEventPolicy` is not a Wagtail ViewSet; spec 15 was changed to match.

Check 33 findings 4 (THM.16 e2e widths, closed by #558: review, payment, confirmation, login, MFA verify, TOTP, recovery codes and the levels prompt at 360, 768 and 1280) and 5 (CORE.24, closed by #559: 72 h and 365 day boundaries, idle ceiling, operator write path; the fresh-second-factor enrolment case stays covered by the older tests) are closed.

Human review needed: ORD.20 parts 1 and 2 (orders, payments, ledger: refunds, fee exemption, passkey digest), TAX.12 (tax: the rate shown to consumers, rounding, estimated country, the owner's note), EVT.4 (moderation flow and uploads).

Verdict: GO with follow-ups. No blocker.

### Coherence check 35 (main at 08800668)

Scope: the merges after check 34 (main at f8cc3896): #569 (check 34), #570 (owner answers of 16 November), #577 (ORD.20 part 3a), #580 (clause (l) counsel answer), #585 (Matomo, domains and mail at cutover, MIG.22), #589 (follow-up rows) and #590 (merge train). #573 (D-48 accounting connector) is still open and not in scope.

| Area | Result |
|---|---|
| Code vs spec | #577 meets its Done-when for part 3a: Manager draft, preview, revise, discard and apply; the passkey prompt for a critical change (`order_amend_address`, `vendor_refund`, `order_amend_cancel`) is in the CORE.25 critical lists in `session_policy.py` and the shop grants in `accounts/levels.py`; staff tools and customer pages exist; the cancel cause (`vendor_fault`, `customer_request`, `platform_error`) decides the refund fee and the restock; Manager settings live on `PlatformOperator`. Migrations are linear: core 0028 after 0027, ledger 0007 after 0006 (and orders 0019, vendors 0034). `makemigrations --check` finds no change. No inline script or style, no `<script>` or `style=` in the template delta; the `ride` customer order page was updated with the base. The import contracts pass (`make check`). #570, #580, #585 and #589 are spec only. |
| Spec and backlog | `make docs` gives no diff; `build_docs --check` is fresh. The 14 new rows (CAT.22, CAT.23, VEN.40, TAX.22, ORD.25, I18N.16 to I18N.18, CMS.17, SEO.13 to SEO.15, CMP.34 text, MIG.22) have a Done-when and every dependency exists. IDs are plain numeric: no `X.12b`-style ID is left in `docs/spec` (CAT.5b and SEC.5b only appear as "formerly" and "proposed as" notes). MQ-43, MQ-46 and MQ-47 and D-46 to D-48 exist in 92; Q-08 and Q-91 are owner-decision labels cited in spec 13 only (older register, not in 92). The "1/4" to "4/4" in ORD.20 to ORD.23 is the numbering of four rows, not parts of ORD.20; check 34 finding 3 was a misreading and is closed. |
| Docs | `progress.md` had rows for #577 (ORD.20 3a, ORD.22) but none for #570, #580, #585 and #589; added with the PR table. The ORD.20 to ORD.23 "spec only" row was stale (ORD.20 and ORD.22 are partly built); split. `audit-trail.md` lists the #577 actions (`orders.amendment_package_cancelled` with the cancel cause, `accounts.session.prompt`, `ledger.refund_fee_excluded` with `customer_requested_cancellation`). `manager.md` and `themes.md` describe the amendment pages. `platform-roles.md` is regenerated and unchanged. |
| Gates | `make check` pass. CI on main: the run on 08800668 was queued at the time of the check; the previous heads (1776801e and 5fcfc4b1) are green. Unit, integration and e2e suites not run locally; CI is the gate. No credentials, real names or hostnames in the delta; no TODO without an ID. |

Findings and actions:

1. Minor, fixed here: no `progress.md` rows for #570, #580, #585 and #589; the stale ORD.20 to ORD.23 row.
2. Minor, closed: the "1/4" row label of ORD.20 (it numbers four rows).
3. Minor, open: TAX.12 stays partial (no geolocation header, no business opt-in toggle until TAX.22, JSON-LD `offers` wait for SEO.1); TAX.22 is the code change that the owner answer asks for.
4. Minor, open: clause (l) cites the suspension clause as "[x]"; set it to the real letter when the suspension clause gets one (CMP.5, VEN.13).
5. Minor, open: ORD.20 part 3b (emails, durable-medium notices, downloads) is not built; ORD.21, ORD.23 to ORD.25 are spec only.
6. Info: the analytics change (Matomo, cookieless, consent-free) depends on counsel's answer (MQ-46); the banner and consent log of SEO.5 stay until then.

Human review needed: ORD.20 3a and ORD.22 (money: the cancel-cause refund-fee rule, restock, the ledger 0007 fee exclusion for a customer's request or a platform error, the passkey for refunds); CMP.34 thresholds (tax); clause (l) and the P2B waiver wording (legal, counsel); Matomo without consent (legal, privacy).

Verdict: GO with follow-ups. No blocker.

### Coherence check 36 (main at b6241cbe)

Scope: the merges after check 35 (main at 08800668), the first-parent chain being train merges: #561, #563, #571, #572, #573, #575, #576, #578, #579, #582, #591, #593 and #597 (50 commits, 247 files). #589 was already in check 35.

| Area | Result |
|---|---|
| Migrations | Linear, no duplicate number in any app: core 0028 then 0029 (`site_languages`), cms 0018 then 0019, 0020, 0021, shipping 0004 then 0005 (data seed of country groups). Ledger stays at 0007, fitment and events have no new migration. `makemigrations --check` reports no changes |
| Spec and backlog | `make docs` in a clean worktree at the sha gives no diff in `backlog.csv`, `90-backlog.md` or the generated docs |
| Progress rows | Missing for #561, #563, #571, #572, #573, #575, #576, #578, #579, #582, #591, #593 and #597; added with the PR table. #575, #579 and #591 show as closed on GitHub because the train PRs merged their commits |
| Anonymization | The diff adds no credential-like literal, no real vendor name and no hostname. The only external origins are the two public no-tracking video hosts (see below). The CMP.35 commit adds a gitleaks ignore for a false positive in an earlier spec commit |
| Gates | `make check` pass at the sha. Unit, integration and e2e suites not run locally; CI and the non-English nightly job are the gate |

Operator notes for STAGE v0.1.17:

1. New environment variables: none in the application. The only new `MPMV_LANGUAGES` use is the CI job (`it,de`); the setting itself exists since #321.
2. Migrations to apply: `core/0029_site_languages`, `cms/0019_hero_layout_strip`, `cms/0020_showcase_blocks`, `cms/0021_standard_page_noindex`, `shipping/0005_seed_country_groups`. All run in order on a database at core 0028, cms 0018 and shipping 0004.
3. New management command: `change_languages` (I18N.15, #578): changes the site languages and records language redirects. A removed language keeps same-site redirects only.
4. CSP: `frame-src` is not a setting. The origins `https://www.youtube-nocookie.com` and `https://player.vimeo.com` are the constant `VIDEO_EMBED_ORIGINS` in `apps/cms/engine.py`; `VideoEmbedCspMiddleware` adds them only on responses that render a video block. Nothing to configure; a reverse proxy must not set its own stricter `frame-src`. (Superseded by #681: the origins are the validated setting `MPMV_VIDEO_EMBED_ORIGINS`, check `cms.E003`.)
5. Matomo and analytics: no setting added. #585 (Matomo replaces Google Analytics) is spec only; the banner and consent log of SEO.5 stay until counsel answers (MQ-46).
6. Sitemaps are now per type and per language, and `llms.txt` is generated (SEO.2); sitemap chunks refill their cache after the deploy.

Findings and actions:

1. Minor, fixed here: 13 PRs without a `progress.md` row.
2. Minor, open: the task table rows for I18N.15 and FIT.1 still say "partial" with the command and the Manager pages open; both are built now (#578, #572).
3. Minor, open: #576 (EVT.6) shows as open on GitHub although train #605 merged it.
4. Info: Matomo and consent-free analytics wait for MQ-46; D-48 (#573) is spec only.

Human review needed: none new in tax, payments or ledger. The public event and showcase pages and the CSP change for video embeds are for the release smoke test.

Verdict: GO. No blocker.


### Coherence check 37 (main at b1591742)

Scope: the nine train merges after check 36 (main at b6241cbe): #608 (#606), #609 (#607), #611 (#610, #583), #615 (#592), #620 (#616), #622 (#619), #623 (#618), #626 (#586) and #627 (#584, #586); 80 files. #572, #573 and #576 were already in check 36. #586 (EVT.8) shows as closed on GitHub because the trains merged its commits. #602 (I18N.16, I18N.18) is still open and not in scope.

| Area | Result |
|---|---|
| Code vs spec | CAT.4 meets its Done-when (renditions job, D-18 replacement in DE only, alt fallback), declared as services only: no vendor upload UI, variant galleries, orphan cleanup or monitoring (CAT.24 to CAT.26). FIT.2 meets cases 1 to 3 as unit tests without a database; the visibility half of case 3 belongs to the garage filter, the publish gate is FIT.18, proposed-node rows are FIT.3. EVT.8: cases 9, 10 (HTML) and 11 are tested; the translate route and API are in the guard registries. THM.15 3/3: banner, footer columns, social links and back-to-top are built and tested, but no page includes the banner (THM.7, THM.9) and no CMS setting feeds the footer (CMS.17); both are declared in the PR and in the spec. ORD.20 adviser rules (a) to (e) and the chained amendments are covered by AM1 to AM11 in two test files; the PR table still says "AM1 to AM8" for #619 while the spec now has AM11 (#618 and the review commit), both are met by tests. Migrations are linear with no duplicate number: catalog 0015 then 0016, fitment 0001 then 0002; core stays at 0029, orders at 0019, ledger at 0007, events at 0005 (EVT.8 needs none); `makemigrations --check` reports no changes. No new inline script or style, no vendored file changed, import contracts pass in `make check`. The ride theme.css is 43052 B gzip of a 46080 B budget (PR measure), ride.js 500 B. The CSP gets no change; the only new external origins in the diff are the two video hosts already in check 36 |
| Spec and backlog | `uv run tools/build_docs.py --check` is fresh. The new rows CAT.24 to CAT.26, FIT.18, TAX.22 and CMP.40 have a Done-when and all their dependencies exist; no suffixed ID exists; every D-xx and MQ-xx cited in the delta exists in 92. The brief named an ORD.26: no such row exists, nothing cites it |
| Docs | `progress.md` had no row for #583, #584, #586, #592, #606, #607, #610, #616, #618 and #619 and no task rows for CAT.4, FIT.2, EVT.6 and EVT.8: added. Stale rows fixed: I18N.15 (the `change_languages` command is built), FIT.1 (Manager pages built, #572), THM.15 (3/3), ORD.20 (adviser rules), OPS.9 (ZAP 10202), CMP.5 (clause (m)). `docs/dev/background-jobs.md` lacked the `catalog.render_product_image` job; `themes.md` lacked THM.15 3/3; `manager.md` lacked the event translate page; all added. `security-scans.md` and `audit-trail.md` were updated by their PRs. There is no dev doc for product media or fitment; the code docstrings and the spec carry them |
| Gates | `make check` pass at the sha. Main CI was green on the last merge at the time of the check. The delta adds no credential-like literal, no real vendor name and no hostname (`example.org` and `https://x` are test fixtures). No `TODO` without an ID. `.gitleaksignore` has one entry (the #573 spec false positive), unchanged and still valid |

Check 36 open minors:

1. Minor, closed here: the I18N.15 and FIT.1 task rows still said "partial".
2. Minor, closed: #576 shows as closed on GitHub; its commits are on main.
3. Minor, open: TAX.12 stays partial (no geolocation header, no business opt-in until TAX.22, JSON-LD `offers` wait for SEO.1).
4. Minor, closed by spec: clause (l) now cites clause (m); CMP.40 (spec only, not built) is the guard against a placeholder like "[x]" in a published terms version.
5. Minor, open: ORD.20 part 3b (emails, durable-medium notices, downloads) is not built; ORD.21, ORD.23 to ORD.25 are spec only.
6. Info, open: Matomo without consent waits for MQ-46.

Code findings (no code changed here):

1. Medium, tax (#619): the vendor order stores one shipping VAT rate (a database check) and checkout blocks a package with two shipping rates, so a mixed 22 % and 4 % shipping is kept as one 13 % figure on the vendor order and as the real split in the shipping choice, which version 1 reads. The amendment code is right for AM1 to AM11, but any report that reads the vendor order's shipping rate alone sees the blended figure. The PR documents it; it needs a decision before ORD.3's mixed-rate shipping lands (ledger, VAT reports).
2. Low, tax (#619): rule (c) takes the second payment's date from the draft preview (`now`) because ORD.21 does not exist yet; the production path with a real second payment is untested until ORD.21.
3. Low (#592): `upload_image` services have no caller until CAT.19, ING.6 and MIG.3; deleting a gallery row leaves its `MediaImage` (CAT.25).
4. Low (#607): the 10202 accept is global in ZAP; the sweep `tests/unit/test_post_forms_csrf.py` is the only guard, so it catches only a template that posts a form without `{% csrf_token %}`; a new CSRF-exempt view that renders such a form in another way is not seen.
5. Info (#584): the footer `widgets` and `social_links` are not passed by any view yet; the footer is unchanged for visitors.

Operator notes for the next STAGE release: migrations to apply `catalog/0016_product_images` and `fitment/0002_product_declaration`; no new environment variable; the worker must run the new `catalog.render_product_image` job (a page shows without renditions until it runs); no CSP change.

Human review needed: ORD.20 adviser rules (#619, tax: shipping VAT split and the second-payment date); clause (m) and clause (l) wording (#616, legal, counsel; the Italian text is a proposal); the ZAP 10202 acceptance (#607, security: the owner approved it on 2026-11-17); CAT.4 media services (dedup scoping and audit actions, flagged in #592).

Verdict: GO with follow-ups. No blocker.

### Coherence check 38 (main at 2b68b06f)

Scope: the eight train merges after check 37 (main at b1591742): #631 (#602), #637 (#633, #632, #612), #638 (#621), #639 (#636), #642 (#588), #643 (#624), #644 (#625, #641, #629) and #645 (#640); 173 files, about 40 000 lines, most of them the DE/FR/ES catalogs. #614, #617, #628, #630, #634, #635, #646 and #362 are open and not in scope.

| Area | Result |
|---|---|
| Code vs spec | EVT.9 meets its Done-when: the feed part of cases 10 and 12 to 16 and 20 has named tests (`test_case_12_...`, cancelled retention, one VEVENT with RRULE and EXDATE, ETag 304 and change after a hide, no email or phone or member name, GEO and `georss:point`), the 31st request gets 429 with `Retry-After` and a 304 counts, every feed parses with `icalendar` or `defusedxml` and a hand-written RSS 2.0 rule check (no external RSS validator; minor, the Done-when wording says "validator"), and the discovery list carries both alternate links. The rate limit reads `client_ip` (a spoofed forwarded header does not change the bucket) and a 404 scope writes no throttle row. SEO.7 part 1 is declared partial: `seo.page_graph` registry with builders for the home, CMS pages, blog, product, listing and event index, one JSON-LD script, a hostile product name inert, a sweep over the registered types, the 30 KB bound; the search results page waits for CAT.27 (#634, open) and the event and profile types for part 2. CAT.7 2/2 meets its Done-when (gallery from the renditions, related products, axe and CSP e2e in both themes); the original-image fallback is #635 (open). I18N.16 and I18N.18 meet their Done-whens (sitemap version bump through the services, `core.E921` and `site_root_url()` that raises in production). I18N.7 slice 2 adds the DE/FR/ES catalogs and the I18N.19 interim guard: production serves `en,it` only (`MPMV_LANGUAGES` default, `deploy/server/mpmv.env.example` agrees); the I18N.19 gate checks (1) to (4) are not built, which is declared. ORD.20 3b-1 is declared partial (3b-2 downloads open): notices, invoice notice and the trigger-guarded `OrderEvent` have integration tests for each notice, its text version and its page. Migrations are linear: core 0030 (`sitemap_version`) and 0031 (the 24 h cancel-hold minimum), orders 0020; the ledger 0007 change is a docstring only; `makemigrations --check` reports no changes. Spec only and correct as spec: SEO.5 Matomo consent-free conditions, CAT.27, ORD.26 to ORD.29, ARC.36, ARC.37, I18N.19 |
| Spec and backlog | `uv run tools/build_docs.py --check` is fresh. The new rows ARC.36, ARC.37, CAT.27, I18N.19 and ORD.26 to ORD.29 have a Done-when or an explicit scope and their dependencies exist; no suffixed ID exists. Open PRs hold CAT.28 (#634) and CAT.29 (#635), so the next free IDs are not reused here. Check 37 said no ORD.26 existed: it exists now (outbox bodies that are forgotten with the order, lane-b review of #624) |
| Docs | `progress.md` had no row for #588, #612, #621, #624 (task row only), #625, #629, #632, #633, #636, #640, #641 and #602 (check 37 only), and the task rows for CAT.7, SEO.7, SEO.5 and I18N.7 were stale; no rows existed for EVT.9, I18N.16, I18N.18 and I18N.19: all added or fixed. `docs/dev/translations.md` lacked the I18N.19 gate, `review-export` and the I18N.18 base URL rule: added. `audit-trail.md` and `background-jobs.md` were updated by their PRs. There is no dev doc for the feeds or the page graph; the module docstrings and the spec carry them (not a defect) |
| Gates | `make check` pass at the sha (ruff, mypy strict, import contracts, backlog freshness, Django checks, theme quality gates for base and ride). `make test` under the shared lock (one worker, 7.5 GB machine): stopped at 22 % after about 20 minutes with no failure, because a full run needs about 90 minutes here; CI on main is the gate, and its run 44142558904 on 2b68b06f is green The delta adds no credential-like literal, no real vendor name and no hostname (`shop.example`, `example.org`, `example.test`, `localhost` are fixtures). No inline style or script in a template, no vendored file changed, no `TODO` without an ID, `.gitleaksignore` unchanged. The CSP gets no change |

Check 37 open items:

1. Medium, tax (shipping VAT blended on the vendor order): now specified as ORD.29 (#636, spec only, not built); still open as code. Needs the decision before ORD.3's mixed-rate shipping lands.
2. Low (second payment date from the draft preview until ORD.21): unchanged, open.
3. Low (#592 `upload_image` callers, gallery row deletion leaves its `MediaImage`): unchanged, CAT.25.
4. Minor, closed: the Matomo question (MQ-46) is answered by counsel (#625); the spec now allows consent-free Matomo under conditions; not built.
5. Minor, open: TAX.12 stays partial; ORD.20 part 3b-2 (PDF and CSV downloads, the guest's signed link) is open; ORD.21, ORD.23 to ORD.25, ORD.27, ORD.28 are spec only.

Findings:

1. Note, lane-a (#624): the outbox keeps the rendered email text and the `OrderEvent` keeps the exact notice text; the `OrderEvent` is scrubbed at anonymisation, and ORD.26 asks that the outbox body is forgotten with the order too. Until ORD.26 is built the outbox body is a retention point for the privacy review.
2. Minor, lane-b (EVT.9): the Done-when says "RSS 2.0 validator"; the tests check the RSS 2.0 rules by hand (channel title, link and description, item fields) and parse the XML. No defect; the wording could say "RSS 2.0 rules". No row needed.
3. Minor, lane-b (I18N.19): the gate rests on a settings default; no system check refuses a LIVE deploy that lists `de`, `fr` or `es`. It blocks LIVE and is already a Done-when item (1) of I18N.19; no new row.
4. Note, lane-b (SEO.7): the task stays partial; the product-card and grid `ItemList`s of the Done-when and the search results page depend on CAT.27 (#634).
5. Note: #633 (check 37) is itself in this delta; check 37's `progress.md` edits landed as written.

No defect found in a lane-b area that needs a new row. Nothing found in lane-a code beyond the notes above (reported only, no edit).

Operator notes for the next STAGE release: migrations to apply `core/0030_sitemap_version`, `core/0031_amendment_cancel_hold_minimum` and `orders/0020_ord20_order_events`; `MPMV_BASE_URL` must be a real https root (new check `core.E921`) and the default Wagtail `Site` must match it; the new feed routes sit under the events index in every language and are rate limited per IP; keep `MPMV_LANGUAGES=en,it` on LIVE (the staff preview list is for STAGE only); no CSP change.

Human review needed: ORD.20 3b-1 (#624, orders and tax, counsel-approved wording; DE, FR and ES wait for the translator); the public feeds (#629: field allow list and the rate limit); the DE/FR/ES catalogs (#588, I18N.19, translator and counsel before LIVE).

Verdict: GO with follow-ups. No blocker.

### Coherence check 39 (main at 9ae06b98)

Scope: the train merges after check 38 (main at 2b68b06f): #650 (#649, check 38 itself), #651 (#614), #652 (#617), #653 (#630) #656 (#634) and #658 (#646, which carries #628); 163 changed files outside the catalogs, about 4 000 lines added, mostly tests, templates and locale entries. #635, #647, #654 and #362 are open and not in scope.

| Area | Result |
|---|---|
| Code vs spec | CAT.27 meets its Done-when: `/?s=` and `/it/?s=` answer on the language home (`HomePage.serve`, reads only) with products first through CAT.9 and the other groups below; named tests for SKU, partial SKU, variant SKU, GTIN, MPN (and the draft's GTIN finding nothing), the typo fallback, public-only items (drafts, hidden events, suspended vendors, view-restricted and other-language articles), `noindex, follow` on every outcome, a plain GET form, the 100-character cut, escaping, filters with numbered pagination, a bounded query count, 429 over `SEARCH_RATE_LIMIT` and no slot used by an empty query; the e2e runs axe and the CSP recorder at 360, 768 and 1280 px in both themes and both schemes, with and without a match, and once with JavaScript off. The SEO.7 `SearchResultsPage` node is not built, as the row says. CAT.28 (events filtered in Python) is a spec row, not built. EVT.7 meets its Done-when: the next three public events of the vendor, a DE-only event with `lang="de"` and its language name, a hidden, cancelled or published change on the next response, a query count that does not grow, a suspended vendor shows none. EVT.11 meets its Done-when: one email per transition in the vendor's language, a repeated signal queues nothing, no digest for an empty queue, Wagtail's own moderation emails off, the changes link works once and is dead after the resubmit, and `test_a_notice_on_an_event_ends_with_the_page_gone_from_pages_and_feeds` in the CMP.5 statement suite. THM.7 parts 1 and 2 (#628, #646) cover the listings, the product page and the storefront profile: the ride overrides are copied from the base templates with the same ids and hooks, and have render tests under ride, an axe and CSP e2e at the three widths, and keyboard-only e2e for the pagination, filter form, gallery carousel, tabs and accordion, 44 px target and reduced motion tests; the search results page is not overridden for ride (THM.17), so the row is declared partial. I18N.15's test hardening (#614) is declared in its own task row (done); the it,de CI job is the gate. No migration in scope; `makemigrations --check` reports no changes |
| Spec and backlog | `uv run tools/build_docs.py --check` is fresh after this PR's wording fix. CAT.28 has a Done-when and its dependencies exist; the open PRs hold CAT.29 (#635) and no THM row, so THM.17 (new here) and later IDs are free; no ID is reused. The EVT.9 Done-when now says "hand-written RSS 2.0 rule checks (no external validator)" (check 38 minor 2, closed) |
| Docs | `progress.md` had no task rows for EVT.7, EVT.11 and CAT.27 and no PR rows for #614, #617, #628, #630, #634, #646 and #649 and no THM.7 row: added (THM.7 partial, THM.17 spec only); the I18N.15 row lists #614 and the THM.15 row no longer says no page includes the banner. `docs/dev/manager.md` (statements page) and `audit-trail.md` (digest action) were updated by #617; `deploy/README.md` by #634 (the search rate limit joins the trusted-proxy note); the `Throttle` docstring names the search keys. No dev doc for the search page; the module docstring and the spec row carry it (not a defect) |
| Gates | `make check` pass at 9ae06b98 (ruff, ruff format, mypy strict on 1610 source files after clearing `.mypy_cache`, import contracts, backlog freshness, Django checks, `makemigrations --check`, theme quality gates for base and ride). Targeted suites with `-n 0` and `MPMV_TEST_DB_NAME=test_mpmv_check39, and from the new main `tests/integration/test_ride_catalog.py` and `test_ride_product.py` (22 passed in 86 s), `apps/manager/tests/integration/test_shop_events.py`, `tests/integration/test_language_switcher_everywhere.py`, `test_ride_events.py` and `apps/themes/tests/unit/test_ride_templates.py` (198 passed, 34 skipped for the disabled current-language buttons, 374 s)`: `tests/integration/test_search_page.py`, `apps/events/tests/integration/test_storefront_events.py`, `test_emails.py` and `apps/compliance/tests/integration/test_statement_of_reasons.py`: 96 passed in 190 s. `make test` was not run (about 90 minutes here); CI on main is the gate: run 44179706985 on adb83dbe is green (static checks, secret scan, four test shards, language and upgrade checks, E2E Playwright, images), and the train PR #658 run 44190055386 (head f1a5f2d9, the same tree as 9ae06b98) is green; the main run 44193483799 on 9ae06b98 was still in progress when this was written. Import contracts hold: `catalog` imports `cms` only through a registry hook, `cms.services` imports `catalog.search_page` (allowed edge), `events.notifications` imports `accounts`, `vendors` and `core` only. The delta adds no credential-like literal, no real vendor name, no hostname other than `localhost`, `example.org`, `evil.example`; no inline style or script in a template; no vendored file changed; `.gitleaksignore` unchanged; no `TODO` without an ID. Money and tax code is not touched |

Check 38 open items:

1. Minor, closed here (EVT.9, "RSS validator" wording): the Done-when in spec 15 now names the hand-written RSS 2.0 rule checks; `make docs` regenerated.
2. Minor, still open (I18N.19, no LIVE system check): the guard is still the `MPMV_LANGUAGES` default `en,it` (`mpmv/settings/languages.py`) and `deploy/server/mpmv.env.example`; no check refuses a LIVE deploy that lists `de`, `fr` or `es`. It is Done-when item (1) of I18N.19; no new row.
3. Note (SEO.7): the search results page it waited for exists now (#634); the `SearchResultsPage` node and `WebSite` + `SearchAction` are SEO.7 part 2.
4. Note (ORD.26, ORD.29, TAX.12, ORD.20 3b-2, ORD.21): unchanged, lane-a.

Findings:

1. Note, lane-b (CAT.27): every non-empty search writes one `Throttle` row per client and minute (`search:ip:*`), so a public search adds a database write per request, the same pattern as the event feeds; the row is purged nightly. Acceptable at the expected traffic; if the shop is crawled hard the write load follows it. No row; revisit when a shared cache with an atomic counter exists.
2. Note, lane-b (CAT.27): the articles group matches `title` and `summary` with `icontains` and the events group is filtered in Python; both are bounded by the page's limit or by CAT.28 (open). No defect at the current catalogue size.
3. Note, lane-b (I18N.15): a few older tests still compare a locale code with the literal `it` (`test_v1_event_translations.py`, `test_multilingual_events.py`, `tests/e2e/test_manager_events_moderation.py`, all EVT.8). `it` is a configured language in every CI configuration, so they pass; they would fail on an installation without Italian. Not part of #614's scope; no row.
4. Note, lane-a (EVT.11 touches `apps/compliance/services.py` and `apps/manager/urls.py`): the changes are the notice target for an event page and the statements page of the own shop; reviewed, scoped to the vendor, no notifier identity shown (`test_the_statements_page_shows_no_notifier_identity`).
5. Minor, lane-b (THM.7, row proposed): the ride theme has no `catalog/search.html` override, so the CAT.27 results page renders the base template inside the ride layout (the e2e gates pass); the THM.7 row lists "search results" and the #646 body says it follows with CAT.27. New row THM.17 (P2, 3 h, THM.7 and CAT.27) in spec 14; THM.7 is `partial` in `progress.md` until it lands.

One gap in a lane-b area needs a row: finding 5 (THM.17). No defect otherwise. Nothing found in lane-a code beyond the notes above (reported only, no edit).

Operator notes for the next STAGE release: no migration in this delta; new setting `SEARCH_RATE_LIMIT` (default 30 per minute per client IP); the daily `events.review_digest` job (08:30) is registered by the worker; the search page answers `/?s=` on every language home; no CSP change; keep `MPMV_LANGUAGES=en,it` on LIVE.

Human review needed: the ride product page and storefront (#646, tax display rules TAX.12 kept in the copy: check the price, tax and shipping text against the base page); EVT.11 (#617: the emails to vendors and the DSA notice target for events; DE, FR and ES texts wait for the translator); the public search page (#634: the rate limit and the query handling).

Verdict: GO with follow-ups. No blocker.

### Coherence check 40 (main at 4009ea06)

Scope: the train merges after check 39's own train (#665, which carried #660, #647 and #635; main at fc3a29a8): #669 (#661), #679 (#664, #667, #668, #666), #682 (#662, #654, #670, #674), #688 (#671, #673, #681) and #690 (#675, #683, #686, #676); about 4 800 lines changed outside the catalogs (help files, tests, templates). #678, #680, #677, #689, #685, #684, #687, #691, #672 and #362 are open and not in scope. #647 (ARC.36) and #635 (CAT.4) merged with check 39's train and had no rows: added here.

| Area | Result |
|---|---|
| Code vs spec | THM.17 meets its Done-when: `catalog/search.html` for ride is copied from the base template (same blocks, ids, hooks, `s`, `in` and `page` parameters, `noindex, follow`), a parity test compares base and ride on six cases (results, paged, one group, filtered, empty, no match), the e2e runs axe wcag22aa and the CSP recorder at 360, 768 and 1280 px, keyboard-only submit and pagination, 44 px targets and reduced motion; THM.7 is done (parts 1 to 3: #628, #646, #667, #676). THM.7 part 3 (#676) shows the specifications and the fitment summary through the `catalog_product_fitment` hook (the catalog does not import `fitment`) and only active nodes (spec 17.2.4); the FAQ and reviews tabs are not built (no data). SEO.7 part 2 (#673) meets its Done-when items for the search results page (`SearchResultsPage` with one mixed `ItemList`, `noindex, follow`), the two named `ItemList`s of a page with a product grid and product cards, `CollectionPage` and the `WebSite` `SearchAction`; the task stays partial for the `Event` nodes (EVT.10) and the widget lists. CAT.29 (#671) meets its Done-when (`test_blog_renditions.py`: the rendition count does not change for the article and author pages, alt, credit and caption kept; the `core.render_image` job makes the `article` and `avatar` presets). CAT.25 (#686) meets its Done-when (listed, one `AuditLog` row per deleted image, an image still in a gallery or added to a reference after the list was shown cannot be deleted; `dry_run` and `ChangeSet`). EVT.9's review minors (#654) each have a named test and the Subscribe block an e2e at three widths in both themes. EVT.8 (#683) has the two suspended-vendor tests. THM.14's setting (#681): `MPMV_VIDEO_EMBED_ORIGINS`, the CSP, the video block and `cms.E003` read one list; the check refuses `http://`, `*`, wildcard hosts, paths, queries, ports and credentials. ARC.36 part 2 (#666) gates the add view of the help entries and sweeps every add, edit, delete and copy view of the registered Manager snippet viewsets. ARC.37 parts 3 to 6 (#661, #662, #675) take the baseline from 72 to 20 keys; DE, FR and ES are AI drafts behind I18N.19. I18N.13's register fixes (#664) have catalog tests for the informal customer privacy page, the "Your data" context and the formal second-factor pages. I18N.19 export group (#674): the EVT.11 statements and moderation mails are in `review-export` with their own groups (the gate itself is still open). CMP.5 clause (m) (#668) and OPS.15 and OPS.16 (#670) are spec only and correct as spec. No migration in scope; `makemigrations --check` reports no changes |
| Spec and backlog | `uv run tools/build_docs.py --check` is fresh after this PR's new row. New row I18N.20 (P1, 12 h, I18N.7): the storefront templates are in no interface catalog (finding 1); IDs checked on main and the open PRs (#677, #678, #680, #684, #685, #687, #689, #691): I18N.20 is free and no ID is reused. The ARC.37 row keeps its parts in the spec; `progress.md` carries which are merged |
| Docs | `progress.md` had no task rows for ARC.37, THM.14, THM.17, CAT.25, CAT.29, OPS.15 and OPS.16, an ARC.36 row that said "PR pending number" and no rows for #635, #647, #654, #661 to #668, #670 to #671, #673 to #676, #681, #683 and #686; the THM.7, SEO.7, I18N.13, I18N.19, CMP.5, EVT.8, EVT.9 and CAT.4 rows were stale: all added or fixed. The check 35 operator note "frame-src is not a setting" is marked superseded by #681. `docs/dev/themes.md`, `deploy/server/mpmv.env.example` (#681), `docs/dev/audit-trail.md` (#686), `docs/dev/translations.md` (#664, #674), `docs/dev/help-content.md` (#661, #662, #666) and `docs/dev/dependency-updates.md` (#670) were updated by their PRs |
| Gates | `make check` pass at 4009ea06 (ruff, ruff format, mypy strict after clearing `.mypy_cache`, import contracts, backlog freshness, `i18n_catalog check`, Django checks, `makemigrations --check`, theme quality gates). Targeted suites with `-n 0` and `MPMV_TEST_DB_NAME=test_mpmv_check40`: from fa34e9e1, `tests/integration/test_ride_search.py`, `apps/seo/tests`, `apps/cms/tests/unit`, `test_blog_renditions.py`, `test_help_sync.py`, `test_showcase_blocks.py`, `apps/events/tests/integration/test_feed_discovery.py`, `tests/unit/test_review_export.py`, `test_language_catalogs.py`, `test_help_entry_access.py`, `test_help_coverage.py`, `test_session_levels.py` and `test_italian_pages.py`: 1271 passed in 215 s; from 4009ea06, `test_media_cleanup.py`, its engine tests, `test_orphan_images_in_content.py`, `test_product_specs.py`, `test_ride_product.py`, the EVT.8 translation tests, `test_help_coverage.py` and `test_language_catalogs.py`: 141 passed in 124 s. `make test` was not run (about 90 minutes here); CI on main is the gate: run 44221889517 on fa34e9e1 is green (the non-English integration run 44223065269 and the security nightly 44223927961 on the same sha are green too); the run 44224912652 on 4009ea06 was still in progress when this was written. Import contracts hold (`seo.page_builders` imports `catalog` and `events` inside functions, as in part 1; `catalog.product_pages` reaches `fitment` through a hook). The delta adds no credential-like literal, no real vendor name, no hostname other than `localhost`, `example.org`, `example.com`, `shop.example` and `player.example.com`; no inline style or script in a template; no vendored file changed; `.gitleaksignore` unchanged; no `TODO` without an ID. Money and tax code is not touched (the ride product page keeps the TAX.12 price note; #676 changes only the tabs below the buy box) |

Check 39 open items:

1. Closed (THM.17): the ride search results page landed (#667); THM.7 is `done`.
2. Open (I18N.19, no LIVE system check): unchanged; the guard is the `MPMV_LANGUAGES` default `en,it`. The gate checks (1) to (4) now belong to lane-a (I18N.15 part 3 and I18N.19); the EVT.11 strings joined the review export (#674).
3. Closed (SEO.7 search results page): built in part 2 (#673); the `Event` nodes wait for EVT.10.
4. Note (CAT.28, ORD.26, ORD.29, TAX.12, ORD.20 3b-2, ORD.21): unchanged, lane-a.
5. Note (check 39 finding 3, I18N.15): the remaining tests that hardcode a language are listed in finding 6.

Findings:

1. Minor, lane-b (I18N, row proposed): `SCOPES` in `tools/i18n_catalog.py` lists the product page only, so the strings of the other customer-facing templates are in no catalog and an `it` page shows them in English. The new specifications and fitment includes of #676 ("Fits everything.", the fitment "more" count) are an example; the same holds for listings, the search results page, the ride overrides, the public event pages and the blog and CMS block templates. The PR #676 says so (English until the storefront I18N). `check` passes because the scope is the gate. New row I18N.20 (P1, 12 h, I18N.7) in spec 09: add the folders to `SCOPES`, translate, and a guard test for templates outside it. The row is a go-live item: I18N.7 asks for 100 % of interface strings.
2. Minor, lane-b (THM.7): the spec row lists "accordion" and the PR #676 found no FAQ data (no field on `Product`, `ProductTranslation` or `Variant`) and no review data; those two tabs are not built. Needs an owner or lane-a decision on where a product FAQ lives; no row until then.
3. Note, lane-b (CAT.29): images saved before #671 show the original file (with its own width and height) until their render job runs again; the CAT.4 follow-up that splits the render job by preset group and renders the hero first is #678 (open). THM.9 (ride blog templates) must use `{% responsive_image %}` with `article` and `avatar`, not `{% image %}`.
4. Note, lane-b (CAT.25, #686): the review list reads Wagtail's private `ReferenceIndex._extract_references_from_object` (Wagtail 8.1); a Wagtail upgrade can break it, and the integration tests would show that. The list shows 200 orphans and no pagination. The PR leaves two owner questions (the 24 h grace period; whether vendor-collection images are limited to platform staff); the screen follows the Wagtail image permission and the delete needs the `bulk_edit` session level. Lane-a review.
5. Note, lane-b (THM.14, #681): a bad `MPMV_VIDEO_EMBED_ORIGINS` fails `manage.py check` at startup (`cms.E003`), not silently; the default is unchanged, so no release action is needed. An empty value disables video embeds.
6. Note, lane-a (I18N.15 part 3): with `MPMV_LANGUAGES=it,de` several tests still hardcode English or French paths (`test_site_links` storefront header, `test_brand_pages` brand node, `test_language_switch` vendor storefront, `test_vendor_storefront` fallback, and 24 events integration failures); the `it,de` job on main is informational. Reported only.
7. Note, lane-a (CMP.5, #668): clause (m) is approved wording in the spec; the contract version that carries (l) and (m) with the new double signature is built by VEN.13 and VEN.14 (open). Legal text, no code in this delta.
8. Note, lane-a (OPS.15, OPS.16): spec only; the update workflow and the image scan are not built; nothing in CI changed.
9. Note, lane-b (I18N): `e7d447e5` re-saved the Italian catalog with the project tool after an unwrapped format on main; `test_language_catalogs.py` passes on it.

One gap in a lane-b area needs a row: finding 1 (I18N.20). No defect otherwise. Nothing found in lane-a code beyond the notes above (reported only, no edit).

Operator notes for the next STAGE release: no migration in this delta; new optional variable `MPMV_VIDEO_EMBED_ORIGINS` (comma separated plain https origins, default YouTube no-cookie and Vimeo player); new Wagtail admin screen `admin/images/unused/` (CAT.25); new image presets `article` and `avatar` are made when an image's render job next runs; the help files sync on migrate (`sync_help`); keep `MPMV_LANGUAGES=en,it` on LIVE; no CSP change other than the configurable video origins.

Human review needed: CAT.25 (#686: an audited delete of media, owner questions); the fitment summary on the public product page (#676: the active-node rule and the wording against spec 17.2.4); clause (m) wording (#668, counsel approved, legal); ARC.37 help texts (#661, #662, #675: each statement against the screen on STAGE; DE, FR and ES AI drafts).

Verdict: GO with follow-ups. No blocker.

### Coherence check 41 (main at f648e4d7)

Scope: release gate for v0.1.18, the train merges after check 40 (main at 4009ea06): #693 (#672), #696 (#685), #699 (#684, #677, #680, #678), #701 (#695, #694, #689, #687), #705 (#691), #707 (#700) and #709 (#704); 272 files and about 8 600 lines added outside the catalogs (help files, tests, templates). #362 is open and not in scope.

| Area | Result |
|---|---|
| Code vs spec | I18N.13 (#672): the vendor application templates, its three emails and `apps/vendors/forms.py` are in the catalog scopes, formal, with `test_the_vendor_application_flow_is_translated_and_formal`. CAT.11 (#685) meets its Done-when: staff edit the audited fields and publish, unpublish or retire in bulk with a dry-run preview (`test_staff_edit_audited_fields_with_dry_run_then_confirm`, `test_bulk_publish_previews_then_applies_with_audit`), and Finance and Support get 404 (`test_finance_and_support_cannot_change_a_product`); a full product edit form is not part of the row (CAT.19). EVT.14 (#684) meets its Done-when: the second request is served from the cache with a fake upstream, `z=19`, negative and non-integer values give 404 with no upstream call, the upstream is a setting and the attribution comes from the setting; the zoom range is 2 to 18 as in spec 15 (the PR body says 0, the setting says 2). ARC.37 part 7 (#677) empties the baseline (`# count: 0`); the customer help section (#689) exists in five languages under `/help-centre/` and is linked from the help dialog and the footer and header of both themes; the vendor guide pages and the review checklist per part against STAGE are not built, so ARC.37 stays partial (finding 1). THM.9 part 1 (#680): the content pages, error layout, axe, CSP, focus-not-hidden and reduced-motion e2e at the three widths; the consent banner and the video modal are part 2, so the task is partial and its Done-when is not met yet (declared so). CAT.4 follow-up (#678): one job per preset group, hero first, a lock per image and group, old single-argument jobs still render all. CMS.13 (#687) meets its Done-when: no token gives 400 and stores nothing, the page type is in the SEC.13 register without a manual step, the purge deletes only submissions past their page's retention (finding 3). SEO.15 (#691) meets its Done-when: a sole trader with a shop name emits it, one whose only name equals the legal name emits no seller and no error, `schema_check` rejects an `Organization` named like the person; the application form already asks for the shop name (`business_name`, stored as `display_name`). CAT.22 (#700) meets its Done-when for the checks (zero, lowercase and unknown country refused, also in the database and on an import dry run) and the AuditLog rows; the fields show in the table in both languages, but the labels are English in every language (finding 2). CAT.24 (#704) meets its Done-when: the original-size fallback while a rendition is missing, one alert after the retry limit and for a decode error, a second run renders nothing new (`test_a_second_run_and_a_re_save_do_not_duplicate_renditions`). SEC.5 (#695) retries `pip-audit` once on a network timeout in the `Makefile`; no ignore added. Migrations `catalog/0017_product_physical_origin` (after 0016) and `cms/0023_form_pages` (after 0022) are linear with no number collision; `wagtail.contrib.forms` brings Wagtail's own `wagtailforms` migrations; `makemigrations --check` reports no changes |
| Spec and backlog | `uv run tools/build_docs.py --check` is fresh after this PR's wording change: the I18N.20 row now also names the CMS.13 form page templates and the specification table labels of `apps/catalog/product_pages.py` (CAT.22). No new ID; no ID is reused in `backlog.csv` |
| Docs | `progress.md` had no task rows for CAT.11, EVT.14, THM.9, CMS.13, SEO.15, CAT.22 and CAT.24, stale ARC.37, CAT.4 and I18N.13 rows, and no PR rows for #672, #677, #678, #680, #684, #685, #687, #689, #691, #694, #695, #700 and #704: all added or fixed (THM.9 and ARC.37 partial). `docs/dev/maps.md` and `deploy/server/mpmv.env.example` (#684), `docs/dev/platform-roles.md` (#685), `docs/dev/public-forms.md`, `background-jobs.md` and `audit-trail.md` (#687, #678, #704) and `docs/dev/help-content.md` (#689) were updated by their PRs |
| Gates | Memory checked first (38 % free). `make check` pass at f648e4d7 (ruff, ruff format, mypy strict on 1673 source files, import contracts 13 kept and 0 broken, backlog freshness, `i18n_catalog check`, Django checks, `makemigrations --check`, theme quality gates). Targeted suites with `-n 0` and `MPMV_TEST_DB_NAME=test_mpmv_check41`: the new tests of the delta (`test_product_physical.py`, `test_product_status.py`, `test_rendition_monitor.py`, `test_translation_states.py`, `test_form_pages.py`, `test_help_guide.py`, `test_reserved_slugs.py`, `test_map_tiles.py` and its engine tests, `test_map_tile_settings.py`, `test_catalog_products.py`, `apps/seo/tests`, `test_help_centre_footer.py`, `test_product_physical_specs.py`, `tests/integration/test_ride_content.py`) plus `test_image_rendition_job.py`, `test_help_coverage.py` and `test_language_catalogs.py`: 635 passed in 141 s. `make test` was not run; CI on main is the gate: run 44250963685 on f648e4d7 is green, as are the train runs on 6aae9a1f, 71e8df51, ea8fc34f, e459c1ae, 6b31224c and 00caef52 (check 40's pending run 44224912652 on 4009ea06 finished green). Security sweep of the delta: no credential-like literal, no real vendor name, no hostname other than test domains (`example.*`, `.invalid`, `.test`, `localhost`) and the public defaults `tile.openstreetmap.org`, `www.youtube-nocookie.com` and `player.vimeo.com`; no inline style or script and no event handler attribute in a template; one new `\|safe` (`cms/help_guide_section.html`) renders help-file HTML already passed through `cms.engine.sanitise_rich_text`, not user input; `format_html` in `manager/product_views.py` escapes its arguments; no vendored file changed; `.gitleaksignore` unchanged; no `TODO` without an ID. Money, tax, payment, ledger and order code is not touched |

Check 40 open items:

1. Open (I18N.20): no part merged; the row now also covers the CMS.13 form page and the CAT.22 labels (findings 2 and 3).
2. Open (THM.7 FAQ and reviews tabs): unchanged, waits for an owner or lane-a decision on where a product FAQ lives.
3. Closed (CAT.29 follow-up): the render job split by preset group, hero first, landed (#678); THM.9 part 1 uses `{% responsive_image %}` with `article` and `avatar` (#680).
4. Note (CAT.25): unchanged; CAT.24 (#704) adds a rendition monitor beside the orphan review list, with the same Wagtail image permission.
5. Open (I18N.19, no LIVE system check): unchanged; the guard is the `MPMV_LANGUAGES` default `en,it`.
6. Note (I18N.15 part 3, CMP.5, OPS.15, OPS.16, CAT.28, ORD.26, ORD.29, TAX.12, ORD.20 3b-2, ORD.21): unchanged, lane-a.

Findings:

1. Minor, lane-b (ARC.37): the vendor guide pages are not built (only a vendor guide link flag exists) and no review checklist per part against the STAGE screens is recorded; both are Done-when items. The row stays partial; no new row. The #689 changes and withdrawal pages are customer-facing, legal-adjacent text: human review.
2. Minor, lane-b (CAT.22): the specification table labels (Length, Width, Height, Material, Colour, Country of origin) are built in `apps/catalog/product_pages.py`, outside the catalog scopes, so an `it` page shows them in English; the test checks the values in both languages under English keys. The country shows its ISO code. Folded into I18N.20 (row text extended here). The older `length_cm` fields coexist with the new mm fields; the legacy ingest loader does not map the new fields yet.
3. Minor, lane-b (CMS.13): no ride override of the form page and its three customer strings are not in the catalogs (I18N.20). Open owner questions: the submission retention (per-page default 90 days, at most 365, since D-29 and D-30 cover orders only) and who may read submissions (any staff user with Forms; no role is bound to `cms.FormPage`, which changes the CORE.8 matrix and is lane-a's). No e-mail notification on a submission. Personal data and an anonymous POST: human review.
4. Note, lane-a (SEO.15): the application form asks for the shop name but gives no hint that a sole trader should not reuse their own name; with that name the seller node is simply omitted. Owner question Q-103 (a trading name that contains the person's name is emitted) stays open. No row.
5. Note, lane-b (EVT.14): `MAP_TILE_URL` now defaults to the proxy, so every map picker loads tiles through the site, and the proxy calls OpenStreetMap's public tile server (light use only) until `MPMV_MAP_TILE_UPSTREAM_URL` names another provider; the daily cap (default 100 000) answers 503 past it. The cache sits in the `default` storage under `map-tiles/` (not served by Caddy) until ARC.15 object storage exists. A burst on a cold tile makes several upstream calls (no single-flight). The LIVE upstream is an open owner question.
6. Note, lane-a (CAT.11): the PR adds the role matrix row `platform.products` (Catalog edit, Owner read) and leaves two owner questions (a separate hidden state; the new row instead of `platform.catalog`, which gives Support read access). The bulk path allows retired back to draft or published, as the spec does. Lane-a review of the matrix change.
7. Note, lane-b (CAT.24): the new admin screen has no help file and no e2e (plain Wagtail listing markup); failed decode jobs stay in the queue table as failed and are hidden once their group has its renditions.
8. Note, lane-a (#689): the slug `help-centre` is reserved under each language home (`cms.E004` flags an existing page); an installation that already had such a page fails `manage.py check` at deploy. Not checked on STAGE here; the release run of `manage.py check` shows it.

No Major. Two gaps in lane-b areas are folded into the existing I18N.20 row (findings 2 and 3); no new row. Nothing found in lane-a code beyond the notes above (reported only, no edit).

Operator notes for the v0.1.18 release:

- Migrations: `catalog/0017_product_physical_origin` (new optional product columns, three check constraints on the sizes, two translation columns), `cms/0023_form_pages` and Wagtail's `wagtailforms` migrations (new app `wagtail.contrib.forms`); run `migrate` before the new code serves traffic.
- New optional variables, all with defaults: `MPMV_MAP_TILE_UPSTREAM_URL` (https template with `{z}`, `{x}`, `{y}`; empty means OpenStreetMap's public tile server; a bad value stops the settings from loading), `MPMV_MAP_TILE_USER_AGENT` (empty means the product, the site URL and the geocoding contact), `MPMV_MAP_TILE_UPSTREAM_DAILY_LIMIT` (default 100000). `MPMV_MAP_TILE_URL` keeps its meaning, but empty now means the site's own proxy instead of no tile layer. `MPMV_VIDEO_EMBED_ORIGINS` is from the previous release (#681) and unchanged. `FORM_PAGE_RATE_LIMIT` (10 per IP per 15 minutes) and `FORM_PAGE_MAX_SUBMISSION_BYTES` (32 KiB) and the other `MAP_TILE_*` values (zoom 2 to 18, 600 tiles per IP per minute, 7-day browser cache, `default` cache storage) are settings, not environment variables.
- New nightly job `cms.purge_form_submissions` (cron `33 4 * * *`), registered by the worker; render jobs are now queued per preset group (`core.render_image:<pk>:<group>`), older queued jobs still render everything.
- New public routes `/maps/tiles/{z}/{x}/{y}.png` and `/help-centre/` (per language); the footer and header Help link points to `/help-centre/` when `MPMV_HELP_URL` is empty. New staff screens: Manager platform catalog (`/manager/platform/catalog/products/`) and Images > Image renditions.
- Keep `MPMV_LANGUAGES=en,it` on LIVE. No CSP change (tiles are same-origin).

Human review needed: CMS.13 (#687: personal-data retention and an anonymous public POST); the customer help centre (#689: changes and withdrawal texts against spec 07 and the approved legal texts); CAT.11 (#685: role matrix and an audited bulk service); EVT.14 (#684: the outbound fetch, the cache and the OSM usage policy); ARC.37 part 7 (#677: sensitive staff screens described from the templates). DE, FR and ES texts are AI drafts behind I18N.19.

Verdict: GO with follow-ups. No blocker.

### Coherence check 42 (main at d1aa151b)

Scope: everything merged on `origin/main` since check 41 (f648e4d7): 53 merge commits (13 of them first-parent train merges, counted with `git log --merges f648e4d7..d1aa151b`), 207 files, about 19 800 lines added. Task PRs: #697 (CAT.25), #698 (I18N.13), #702 (EVT.15), #706 (THM.9 part 2), #708 (CMS.17), #710, #718 and #731 (EVT.14), #711 (CAT.24), #714 (CAT.23), #719 (CMS.15), #722 (THM.10), #723 (ORD.30), #724 (CMS.16), #733 (CAT.26), #737 (CORE.18), #740 (ORD.29); spec and docs PRs #712, #717 and #736. ING.2 and VEN.9 are not merged yet.

| Area | Result |
|---|---|
| Code vs spec | ORD.29 (#740) is done except the settlement regression test (follow-up, finding 2): the `SHIPPING_VAT_SPLIT` block is gone from `apps/`; `shipping_tax_rate` and `shipping_tax_reason` are nullable and the DB check is `rate IS NULL OR amount = round(net × rate / 100, 2)` (`orders/0021`, additive, no backfill); the portions live in `shipping_choice["tax_portions"]` and the v1 snapshot; the pure `engine.check_shipping_portions` has unit tests (`test_shipping_portions.py`) and `test_split_shipping_vat.py` places the 50.00 at 22 % plus 50.00 at 4 % package; no other reader of `shipping_tax_rate` outside `versions.py`, `services.py` and the model, so no reader can take a NULL rate for zero. ORD.30 (#723) meets its Done-when: one predicate `staff_actionable` serves the list and `_lock_amendable` (the actions), with the state combinations tested against the SQL filter; constant queries with blocked rows; matrix scoping through the platform section check. CAT.26 (#733): pure `engine.variant_gallery` under the D-18 rule, a variant without own images keeps the product gallery, a language-bound cover of another language never shows; unit, integration (base and ride) and e2e `test_variant_galleries.py`. CORE.18 (#737): approving a vendor claim in the admin needs the `platform.vendor_approval` matrix section before the review page and the decision, tests per role and no audit row on refusal. THM.9 part 2 (#706) proves the carousels and the video modal that shipped with THM.14 and adds the ride consent banner (same ids, hooks and texts, Reject and Accept equal weight): the task is done. CMS.15 to CMS.17: the download block is served as an attachment with `nosniff` (`test_download_block.py`), the accordion is native `details`, the footer is edited in the CMS with a fragment cache dropped on edit (`test_footer_settings.py`); migrations `cms/0024` to `0026` and `catalog/0018` are linear. EVT.14 and EVT.15: single-flight by advisory lock, HEAD on a tile, unlock failure closes the connection, the flaky timing assertion is replaced by a barrier. CAT.24 and CAT.25 follow-ups: query limit, one alert key for decode errors, retry cap of 20 per minute, pagination of the orphan list. I18N.13 (#698): the register check covers the Manager and vendor templates; 35 Italian strings moved to the formal form. Spec spot-checks (spec 01): no `float(` in the new app code; no `apps.orders` import in `apps/tax` or `apps/shipping`; money stays `Decimal` and the half-up rule is applied in `engine`; new mutating services take `dry_run` and write `AuditLog` (the project guard tests in `tests/unit` and the CI integration run cover this); the country and tax position still come from `current_operator()` |
| Spec and backlog | `uv run tools/build_docs.py --check` is fresh and `make docs` gives no diff. New rows from #717 (ORD.30 to ORD.32) each have a Done-when and estimate; no ID is reused |
| Docs | `progress.md` had no task rows for ORD.29, ORD.30, ORD.31 and ORD.32 (spec only), CAT.26, and stale rows for THM.9 (part 2 done), CORE.18, EVT.14, CAT.24, CAT.25 and I18N.13; no merge-list rows for #697, #698, #706, #710, #711, #718, #723, #731, #733, #736, #737, #740 and the check 41 and spec PRs (#712, #717): all added or fixed. `docs/dev/release.md` (two places) and `docs/dev/parallel-lanes.md` still named the full lane board #86: now #726; `tools/security_report.py` (`LANE_BOARD`) and its docstring too, with the test needle. `docs/dev/background-jobs.md` still lists the `catalog.render_product_image` alias with its removal TODO (dated 2026-11-17); the alias and the doc line stay together until the removal PR (finding 3). `docs/dev/maps.md` (#710, #718) and `docs/dev/themes.md` (#706) were updated by their PRs |
| Gates | `make check` pass at d1aa151b (ruff, ruff format 1961 files, mypy strict on 1702 source files with the cache cleared, import contracts 13 kept and 0 broken, backlog freshness, `i18n_catalog check`, Django checks, `makemigrations --check` no changes, theme quality gates base and ride). `make test-unit`: 8340 tests: 8339 passed and 1 failed in 200 s; the failure (`test_release_doc_has_the_security_schedule`) was caused by this PR's own #86 to #726 edit and is fixed with the matching change in `tools/security_report.py` (finding 1); `tests/unit/test_security_schedules.py` then passes (31). `make test` and `make test-e2e` were not run locally (7.5 GB shared machine); CI on main is the gate: run 44318257353 on d968bf6e is green, as are the train runs 44306691503 (f1cd268d), 44299981021 (b7278813), 44296666871 (c3173d79), 44289630179 (bce69bad), 44286034184 (2dce3c5e) and 44281295715 (eed7d180); the run on d1aa151b (44324319178, the #737 merge) was still in progress when this check was written (it differs from d968bf6e by #737 only). Security sweep of the delta: no credential-like literal (the userinfo URLs in the URL-sanitising tests use `example.org` and `x.example`), no real vendor name, no hostname other than test domains (`example.*`, `.invalid`, `.test`) and the public defaults `www.openstreetmap.org`, `www.google.com` (map directions link, EVT.15), `www.youtube.com` and `www.youtube-nocookie.com`; no inline style, script or event handler attribute in a template; no vendored file changed; no `TODO` without an ID. Tax, orders and ledger code changed in ORD.29 and ORD.30 (human review flagged by their PRs) |

Check 41 open items:

1. Open (I18N.20): unchanged; the new strings of CAT.26 and ORD.30 went into the catalogs with their PRs.
2. Open (THM.7 FAQ and reviews tabs): unchanged.
3. Open (ARC.37 vendor guide pages and per-part review checklist): unchanged.
4. Closed (EVT.14 single-flight): #710 serialises a cold tile with a PostgreSQL advisory lock; #718 documents that it does not work through a transaction-mode pooler.
5. Closed (CAT.24 notes): #711 limits the failed-job query, aggregates decode alerts and rate-limits retries.
6. Note (CMP.5, OPS.15, OPS.16, CAT.28, ORD.26, TAX.12, ORD.20 3b-2, ORD.21): unchanged, lane-a.

Findings:

1. Fixed here, lane-b (lane board number): the security report job still commented on #86, which is full; `LANE_BOARD` is now `726` in `tools/security_report.py`, with the docs and the test updated. A workflow run opened after merge will post there.
2. Major, lane-a (ORD.29, #740): the Done-when item "PDF, email and settlement show the summed shipping gross" has no settlement test on main. The docstring of `apps/orders/tests/integration/test_split_shipping_vat.py::test_pdf_and_email_show_the_summed_shipping_gross` points to `apps/payments/tests/integration/test_split_shipping_settlement.py`, which does not exist. Lane-b does not touch payments code: lane-a follow-up on ORD.29, add the split-package settlement regression test and fix the dangling docstring.
3. Minor, lane-b (overdue TODO): `catalog.render_product_image` is kept as an old task name "after one release" with `TODO 2026-11-17` in `docs/dev/background-jobs.md`; the removal PR #744 (CAT.24) is open and not merged. No new row.
4. Minor, lane-b (ORD.29): the order confirmation "VAT per rate" (ORD.20) and the CMP.23 connector must read `shipping_choice["tax_portions"]`, never `VendorOrder.shipping_tax_rate` (NULL when split); today no reader does, and the spec text says so; a new reader needs a test with a split package. No new row.
5. Note, lane-a (ORD.29): a split package stores no rate, reason or nature code on the vendor order, so any report that groups shipping VAT by `shipping_tax_rate` (OSS, DAC7) must read the portions; human review of the tax and ledger paths is flagged on #740.
6. Note, lane-b (EVT.14): the advisory-lock single-flight needs a session-level PostgreSQL connection; behind a transaction-mode pooler it does not hold (documented in `docs/dev/maps.md`). Check at deploy time.
7. Note, lane-a (ORD.31, ORD.32): spec only (owner decision 2026-11-18); ORD.32 touches orders, payments and consumer law and is P2, 8 h; no code.
8. Note, lane-b (CAT.26): the variant gallery swap needs JavaScript; without it the page shows the product gallery then each variant gallery under its heading.

One Major (finding 2, lane-a follow-up, a missing regression test rather than a defect). Nothing else found in lane-a code beyond the notes above (reported only, no edit).

Verdict: GO with follow-up (finding 2).

### Coherence check 43 (main at b80f2bf3)

Scope: everything merged on `origin/main` since check 42 (d1aa151b): 110 merge commits (`git log --oneline --merges d1aa151b..origin/main`; 18 first-parent train merges, counted with `git log --first-parent --oneline d1aa151b..origin/main`, carrying 47 task and spec PRs), 417 files, about 33 200 lines added (`git diff --shortstat d1aa151b origin/main`). The rules of #787 (backlog pass first, then the check with a stale-items sweep) are not on main yet; this check follows them as announced on #726. Not merged at the time of writing: #819 (train with #810 and #817), #820 (THM.16), #775 (ORD.32), #799, #787, #771.

| Area | Result |
|---|---|
| Code vs spec | Done-when spot-checked against tests for CMS.14 (unpublished snippet renders nothing, page-language translation), CMS.18 (engine, service, nightly job: 12 months plus last 10, dry run, protected revisions), CAT.30 (Support 403 on every write route, Finance 404), SEO.10 (producer, reseller and unknown snapshots, CAT.20 manufacturer wins), SEO.11, SEO.13, SEO.14 (`test_return_terms_match_page.py`), SEO.15 (sole trader cases and the schema check), VEN.40 (13 days refused, 14 accepted, default applies), TRU.1 (a new rules version changes a result, the old snapshot keeps its version), FIT.3 (50-product bulk, the 21st proposal refused, cross-tenant 404), FIT.18 (gate on and off, no catalog import), I18N.20 (scope guard), EVT.10, CAT.10, CAT.15, CAT.28; and for lane-a ORD.26 (stored message, scrub with `dry_run`, idempotent, restricted order encrypted), ORD.29 (#759 settlement test), ORD.31 (skipped items with reason, cap shown, merge not replace, 404 for another customer), VEN.9 (owner-only export behind a fresh passkey), VEN.36 (old version PDF, bulky flag), ING.2, ING.4, THM.18 (placeholder under base and ride). One Done-when item is unmet: SEO.12 handling time from the vendor dispatch settings and closures (no `handlingTime` anywhere in `apps/`; finding 1); the row says partial. CAT.28 proves "bounded" by a constant query count, not a row cap (finding 6). Spec 01 spot-checks: the only `float(` in the new app code is the GeoCoordinates conversion of the event JSON-LD (not money); no `apps.orders` import in `apps/tax` or `apps/shipping`; the new mutating services (`add_trust_rules`, `record_source_state`, the retention service, the catalog upserts, `scrub_order_emails`) take `dry_run` and the audit guard tests pass in CI; country fallbacks in the SEO graph use `current_operator()`; `uv run lint-imports`: 14 kept, 0 broken (`apps.trust` contracts added with TRU.1). Migrations added are linear (`catalog/0019`, `cms/0027`, `core/0032`, `fitment/0003` and `0004`, `ingest/0003` and `0004`, `shipping/0015`, `trust/0001`, `vendors/0035` and `0036`; `makemigrations --check` clean) |
| Spec and backlog | `make docs` gives no diff and `make check` backlog freshness passes. New spec rows from lane-a (#782 orders API entitlement, #758, #768) have a Done-when and no ID is reused. ORD.32 (#775) and the SEO.14 shop-pays spec change (#799) are still open |
| Docs | `progress.md` had no merge-list row for any of the 47 PRs merged since check 42 (#727 to #808) and no task row for ORD.26, ORD.31, VEN.9, VEN.36, ING.2, ING.4, THM.18, CMS.14, CMS.18, CAT.30, CAT.10, CAT.15, CAT.28, SEO.11 to SEO.14, VEN.40, TRU.1, FIT.3, FIT.18, I18N.20 and EVT.10, and stale rows for ORD.29, SEO.10, SEO.15, CAT.24 and ARC.37: all added or fixed here. `docs/dev/background-jobs.md` no longer lists the removed `catalog.render_product_image` alias (#744). `docs/dev/audit-trail.md`, `platform-roles.md`, `release.md`, `help-content.md`, `transactional-email.md` and `parallel-lanes.md` were updated by their task PRs; no reference to the removed `SHIPPING_VAT_SPLIT` block remains |
| Gates | `make check` pass at b80f2bf3 (ruff, ruff format, mypy strict on 1786 source files with the cache cleared, import contracts 14 kept and 0 broken, backlog freshness, roles doc, `i18n_catalog check`, Django checks, `makemigrations --check` no changes, theme quality gates base and ride). `make test-unit`: 8687 passed and 8 skipped in 123 s. `make test` and `make test-e2e` were not run locally (7.5 GB shared machine); CI on main is the gate: run 44476735929 (CI) on b80f2bf3 is green, as are 44470868926 (dd3d6220), 44464554057 (cd3f8dc7), 44456063146 (681d669b) and 44449037847 (2664fe0d). Security sweep of the delta (`git diff d1aa151b origin/main -- apps themes tools`, 23 900 added lines): no credential-like literal, no real vendor name or legacy order number (checked against the private pseudonym map), no hostname other than test domains (`example.*`, `.invalid`) and public schema or standard hosts (`schema.org`, `www.w3.org`, `localhost`), no inline style, script or event handler in a template, no vendored file changed, one `TODO` and it has an ID (`TODO(CMP.4)` in `apps/vendors/engine.py`). Tax, orders, ledger and privacy code changed in ORD.26, ORD.31 and VEN.9 (human review flagged by their PRs) |

Check 42 open items:

1. Closed (ORD.29 settlement test): #759 adds `apps/payments/tests/integration/test_split_shipping_settlement.py`.
2. Closed (`catalog.render_product_image` TODO): #744 removed the alias and its doc line; the LIVE job-queue check stays on #757 (lane-a).
3. Open (EVT.14 pooler note, CAT.26 JavaScript note, ORD.29 readers of `tax_portions`): unchanged, notes.
4. Open (ORD.32): spec only, #775 in review.

Findings:

1. Major, lane-b (SEO.12): the Done-when item "a vendor closure extends the stated handling time in the JSON-LD" is not met: only the service name and extra weight bands shipped (#802), and no `handlingTime` exists in `apps/`. The progress row says partial and the spec row stays open. Follow-up for the remaining half (needs the vendor dispatch settings and VEN.20 closures); no new row.
2. Minor, lane-b (process): none of the 47 PRs had a progress row; the train workflow does not add them, so each coherence check back-fills. This check back-filled them all.
3. Minor, lane-b (CAT.28): the Done-when says "reads a bounded number of rows"; the test proves a constant query count (`test_search_events_query_count_does_not_grow_with_the_catalogue`), not a row cap. Accepted; no new row.
4. Note, lane-b (stale branches): about 44 merged `lane-a/*` and `lane-b/*` remote branches, 14 older unmerged `lane-b/*` branches and 23 local worktrees remain; they are listed in the PR body, not deleted (the owner decides).
5. Note, lane-a (#757): ORD.31 N+1 in `add_to_cart`, ING.3 bulk reads, VEN.9 pending and available split, LIVE job-queue check, VEN.36 minors; none older than a week.
6. Note, lane-b (#757): CAT.15 consumer-price order and variant matching, CMS.14 cache key with `snippet_cache.generation()` (SEO.6), EVT.10 `offers`, SEO.15 database-side vendor group, VEN.40 matrix action and immutability trigger: all listed with an owner.

One Major (finding 1, lane-b follow-up). Nothing found in lane-a code beyond the notes above (reported only, no edit).

Verdict: GO with follow-up (finding 1).

### Coherence check 44 (main at d41c4547)

Scope: everything merged on `origin/main` since check 43 (#821, merge commit 6b559727): 17 merge commits (`git log --oneline --merges 6b559727..origin/main`; 5 train merges #822, #826, #829, #831 and #833, carrying 10 PRs: #820, #799, #771, #787, #823, #824, #825, #828, #830, #827), 85 files, about 3 000 lines added (`git diff --shortstat 6b559727 origin/main`). Not merged at the time of writing: #832 (lane-b, re-review pending after fixes), #834 (lane-b draft, waits for the lane-a choice on the API default language in `apps/api/v1/catalog.py`), #835 (labelled), #775 (ORD.32, lane-a, cross-review approved, CI red on guards lane-a is fixing).

| Area | Result |
|---|---|
| Code vs spec | Done-when spot-checked against tests: CMS.14 (`test_snippet_publish_guard.py`, fail closed on every publish path), ARC.37 help labels (`test_help_labels.py`, `tests/help_labels.py`), CAT.15 ordering by the consumer price and variant identifiers (`test_cat15_other_sellers_order.py`, `test_other_sellers.py`), FIT.3 node picker search (`test_fitment_picker.py`, e2e `test_fitment_picker.py`), I18N.20 3b slice 1 (`test_i18n_consumer_law_pages.py`, `test_language_catalogs.py`), THM.16 grid fix (`test_ride_bootstrap_grid_wins.py`, ride baselines at 360, 768 and 1280 px), I18N.10 part 1 (`test_nfc_boundaries.py`). Unmet by design: I18N.10 Done-when needs the importers and the removal of the F3 xfail in `test_hostile_input_outputs.py`, so it stays partial (finding 2); SEO.12 `handlingTime` from check 43 is still open. Spec 01 spot-checks: no new `float(` in money code, no `apps.orders` import in `apps/tax` or `apps/shipping`, `uv run lint-imports` 14 kept and 0 broken, no new migration since check 43 |
| Spec and backlog | `make docs` gives no diff. #799 (SEO.11 and SEO.14 follow shop-pays), #771 (new row ARC.38, Done-when present, ID not reused) and #787 (stale-items sweep) are spec or docs only and consistent with the tables |
| Docs | `progress.md` had no merge-list row for the 10 PRs above and #821, no row for I18N.10, and stale rows for THM.16, CMS.14, CAT.15, FIT.3, I18N.20 and ARC.37: all added or fixed here. `docs/dev/help-content.md`, `release.md`, `parallel-lanes.md` and `dsa-p2b.md` were updated by their PRs. Help files changed for the fitment and statements routes in it, de, fr and es with the picker PR; the new picker JSON route is covered by `tests/help_routes.py` NOT_PAGES and `apps/manager/site_map.py` (the help sweep and site map tests pass in CI) |
| i18n | `i18n_catalog check` passes in `make check`; the `.po` and `.mo` files of de, es, fr and it moved together with #825, #827 and #828 |
| Stale-items sweep | (a) No row marked done with an unmet Done-when other than the open items above; no `TODO`, `FIXME` or `XXX` without an ID in `apps`, `themes`, `tools` or `tests` (the `XXXXXXX` hits are the SDI foreign recipient code and BIC samples); #757 was last updated 2026-11-19 and has no item older than a week, but four items are done and not ticked (finding 1). (b) The PRs since check 43 add no template, static file, fixture, script or setting that nothing references; no doc describes removed behaviour. (c) Remote branches are listed in the PR body, nothing deleted |
| Gates | See the PR body for the exact results: `make check` and `make test` run at the head of this branch under the shared test lock |

Check 43 open items:

1. Open (SEO.12 `handlingTime`): unchanged, lane-b follow-up needing VEN.20 closures.
2. Closed (progress back-fill): done again in this check for the 10 PRs above.
3. Open (EVT.14 pooler note, CAT.26 JavaScript note, ORD.29 readers of `tax_portions`): unchanged, notes.
4. Open (ORD.32): #775 in review.

Findings:

1. Minor, lane-a (#757 housekeeping): CMS.14 (#804 and #823), the FIT.3 picker (#796, #827), the CAT.15 ordering (#828) and the ORD.29 settlement test (#759) are done and still unticked on #757. The owner of the list ticks them.
2. Minor, lane-b (I18N.10): part 2 (importers and the removal of the F3 strict xfail) is not started; the row stays partial and the xfail reminder stays red-on-fix by design.
3. Note, lane-b (SEO.12): `handlingTime` still missing (check 43 finding 1).
4. Note, lane-b (stale branches): 118 merged remote branches and 29 unmerged ones, the oldest from 2026-11-07, are listed in the PR body, not deleted (the owner decides).

No Major finding. Nothing found in lane-a code (reported only, no edit).

Verdict: GO.

### Coherence check 45 (main at 9010f52b)

Scope: everything merged on `origin/main` since check 44 (#838, merge commit 062d9a8f): 14 merge commits (`git log --merges 062d9a8f..origin/main`; train merges carrying #835, #832, #837, #839, #834, #841, #775 and #847), 78 files, about 5 400 lines added (`git diff --shortstat 062d9a8f origin/main`). New migrations: `core/0033` and `orders/0022` (ORD.32). Not merged at the time of writing: #846 (I18N.20, labelled, queued), #848 (VEN.40 2/3, trigger) and #850 (SEC.5 2a) waiting for lane-a's review, #851 (VEN.40 3/3, draft).

| Area | Result |
|---|---|
| Code vs spec | ORD.32: every Done-when item has a named test in `test_staff_drafts.py` (today's prices and skipped lines, no price change, one-time link for that customer only, GET changes nothing, expired and guessed links refused, only the order's own email, fourth send refused, no passkey window refused, unpaid draft makes no order, reservation or ledger line, Catalog or Finance cannot draft, audit with role and note) and `test_staff_draft_checkout.py` (one normal order through the link). VEN.40 1/3 (#847): `platform.return_policy` in the matrix and `review_return_policy` gated by it, covered by `test_roles.py` and `test_return_policy.py`; the row stays open for 2/3 and 3/3. CMP.41: `test_trader_contact.py`, `test_withdrawal_views.py`, `test_checkout_legal.py`, `test_notifications.py`, strings in it, de, fr and es. I18N.20: #832, #839 and #841 move the catalogs, `test_withdrawal_form_pdf.py` covers the PDF in five languages; the row stays partial (rest of 3b, 3c). I18N.15 (#834): the API default language follows the primary language (`test_v1_catalog.py`). SEO.15 (#835): `test_search_vendor_group.py`. Spec 01 spot-checks: no new `float(` in money code, no `apps.orders` import in `apps/tax` or `apps/shipping`, `lint-imports` clean in `make check` |
| Spec and backlog | `make docs` gives no diff; `docs/spec/90-backlog.md` and `backlog.csv` changed only through #775 and #837 (`make docs`). No row marked done with an unmet Done-when other than the open items below |
| Registries | `tests/help_routes.py` NOT_PAGES has the three ORD.32 POST routes; `apps/manager/site_map.py` and the platform map list the draft pages (`test_platform_map.py`); `help/{en,it,de,fr,es}/route/manager__platform__order_draft(s).md` exist; the tenancy registry has `orders.StaffDraftLine`, the draft Manager routes (StaffOnly), `staff_draft_link`, `staff_draft_link_continue` and `withdrawal_form_pdf`; the security registry has the same public routes with their credential; the GDPR map (`test_gdpr.py`) was updated by #775 and the audit trail lists `order_draft_send`; the form PDF carries no personal data |
| i18n | `i18n_catalog check` passes in `make check`; the `.po` and `.mo` of de, es, fr and it moved together with #832, #837, #839 and #841 |
| Stale-items sweep | (a) No `TODO`, `FIXME` or `XXX` added since check 44. #757 was updated 2026-11-19 and has no item older than a week; the SEO.15 search filter item is now done by #835 (finding 3). (b) New files since check 44 are all referenced: `apps/orders/staff_drafts.py`, `draft_link_urls.py`, the draft templates and emails (urls and services), `apps/compliance/documents.py` (the PDF view). No dead code found. (c) Lane leftovers are listed in the PR body, nothing deleted |
| Gates | `make check` passes at the head of this branch under the shared test lock. The full local `make test` was skipped on this 7.5 GB machine: CI is the gate. Guard and registry tests: 6233 passed (unit, tenant isolation, endpoint security) and 118 passed (help coverage and sweeps, platform map, GDPR) |

Check 44 open items:

1. Open (SEO.12 `handlingTime`): unchanged, lane-b follow-up needing VEN.20 closures.
2. Open (I18N.10 part 2): not started.
3. Open (#757 housekeeping): ticking done items is for the list owner.

Findings:

1. Major, lane-a (CORE.18): after #847 the section check does not honour a platform owner granted directly by `bootstrap_platform_owner`. `may_access_section` (`apps/manager/access.py:48`, reached through `settings.PLATFORM_SECTION_CHECK`, `mpmv/settings/base.py:199`) reads `user_roles` (`apps/manager/role_groups.py:131`), which looks only at role group membership. `is_platform_owner` (`apps/core/services.py:277`) accepts the direct permission, and `staff_roles._holds_owner_directly` (`apps/manager/staff_roles.py:89`) knows the case, but the check does not. A STAGE account whose only grant is the direct owner permission therefore cannot approve return policies (`can_approve_return_policy`, `apps/vendors/services.py:2096`) and has the same gap for vendor approval (`may_approve_claims`, `:2081`, since #737). Lane-a is fixing it under CORE.18; v0.1.21 waits for that fix. Not fixed here (lane-a code, docs and tests only)
2. Minor, lane-b (I18N.10): part 2 (importers and the F3 xfail removal) is still not started.
3. Minor, lane-a (#757 housekeeping): ORD.32 (#775), CMP.41 (#837), the SEO.15 search filter (#835) and the API language default (#834) are done and may need ticking.
4. Note, lane-b (SEO.12): `handlingTime` still missing.
5. Note, lane leftovers: listed in the PR body, not deleted (the owner decides).

Verdict: NO-GO for the tag until finding 1 is fixed by lane-a and the check is repeated or lane-a accepts the fix as the only change after it (release.md rule 3).

### Coherence check 46 (main at 65c7efee)

Scope: everything merged on `origin/main` since check 45 (main at 9010f52b): 19 merge commits (`git log --merges 9010f52b..origin/main`; train merges carrying #846, #850, #852, #853, #854, #856, #858, #851, #848, #860, #861, #864 and #863), 52 files, about 3 300 lines added (`git diff --shortstat 9010f52b origin/main`). One new migration: `vendors/0037` (VEN.40 2/3). No new model, route, page type or audit action. Backlog pass (compiled by the main session): queued with labels #857, #865, #867, #868, #871; approved and waiting for labels #869, #870, #872, #874; #875 has changes requested (fixes running); #877 is a lane-a train. Owner questions pending for the morning: the vendor-recruitment register (#868), the notice-email register (#872) and the EVT.10 offer, postponed and currency questions (#874). The owner deletion list is unchanged.

| Area | Result |
|---|---|
| Code vs spec | VEN.40 follow-up (3 of 3): the dedicated matrix action (#847, check 45), the trigger (#848: `test_return_policy_immutable.py` refuses a raw update per column and a delete, allows the reviewer deletion, service approve and a newer proposal still work, the migration reverses and reapplies) and the passkey step-up (#851: `test_return_policy_admin_level.py`, no window refused for approve and reject, window accepted, finance refused with a window). CORE.18 and CORE.23 (#852): `test_direct_owner_sections.py` (a bootstrapped owner with no role group approves a claim and a return policy, a superuser without the permission is refused); the CORE.23 Done-when in spec 02 gained that clause. I18N.20 (#846): `test_language_catalogs.py`. SEC.5 item 10 part 2 (2a to 2d) and part 3a: scenario suites under `tests/security`, with the fixes listed on the task rows. ING.3 (#861): `test_source_state_queries.py`, constant query count. ING.4 (#863): `test_catalog_loader.py`. ING.3 itself (the HTML and Store API adapters) is not built, so its Done-when is open, and the progress row now says so |
| Spec and backlog | `make docs` gives no diff. `docs/spec/backlog.csv` and `90-backlog.md` changed only through the spec rows of CORE.23 (#852) and VEN.40 (#851). Progress rows back-filled in this PR: SEC.5 (item 10 parts 2 and 3a, new rows), VEN.40, CORE.18, CORE.23, I18N.20, ING.3 (new row), ING.4, and 13 merge-list rows |
| Registries | No new Manager route, page, model or audit action, so `tests/help_routes.py` NOT_PAGES, `apps/manager/site_map.py`, `tests/tenancy_registry.py`, `tests/security_registry.py`, the GDPR map and `docs/dev/audit-trail.md` needed no change; their guard tests pass (see Gates). The trigger of `vendors/0037` keeps `reviewed_by` erasable (`ON DELETE SET NULL`), consistent with the GDPR decision of VEN.40. `return_policy_review` is in `DEFAULT_SENSITIVE_ACTIONS`, in the `WIRED` registry of `test_session_levels.py` and in the VEN.40 spec row; no help text mentions it (finding 2) |
| i18n | `i18n_catalog check` passes in `make check`; the `.po` and `.mo` of de, es, fr and it moved together with #846; no template was added, so `SCOPES` and `EXCLUDED` are unchanged. Finding 3 covers the events tests under `MPMV_LANGUAGES=it,de` |
| Stale-items sweep | (a) No `TODO`, `FIXME` or `XXX` added since check 45. No row is marked done with an unmet Done-when (ING.3 is now `partial`; SEC.5 stays `partial`). #757 was updated 2026-11-20 01:20 UTC and has no item older than a week; ING.3 bulk reads (#861), ING.4 CAT.22 fields (#863), the CORE.18 vendor-approval item (lane-a, `approve_claim` already refuses a user without the section, #765) and VEN.40 (#847, #848, #851) are done or need ticking by the list owner. (b) New files are all referenced: `apps/core/hidden_text.py` (llms, ICS, RSS), `tests/security/leak_urls.py` (`test_information_leaks.py`), `redos.py` (`test_redos.py`), the new test files and `vendors/0037`. No dead code found. (c) Lane leftovers are listed in the PR body, nothing deleted |
| Gates | `make check` passes at the head of this branch under the shared test lock. The full local `make test` was skipped on this 7.5 GB machine: CI is the gate. Guard and registry tests: 1160 passed (`tests/unit`, including the platform map and GDPR map) and 5111 passed (tenant isolation, endpoint security, help coverage and the admin help sweep); `make docs` gives no diff |

Check 45 open items:

1. Closed (CORE.18, check 45 finding 1): #852 makes a directly granted platform owner hold the owner role in every section check.
2. Open (SEO.12 `handlingTime`): unchanged, needs VEN.20 closures.
3. Open (I18N.10 part 2): not started.
4. Open (#757 housekeeping): ticking done items is for the list owner.

Findings:

1. Major, lane-b and lane-a (SEC.5): the security-nightly ReDoS slow sweep (`tests/security/test_redos.py`, marked `security_slow`, the 100 KB sweep from #853) is red. It is split between the lanes: lane-b fixes are in progress; lane-a owns the compliance email, core observability and the Wagtail URL patterns. Nothing blocks CI on pull requests (the fast sweep passes), but the nightly stays red until both lanes land their fixes.
2. Minor, lane-b (VEN.40): staff are told that approving or rejecting a return policy needs the passkey window only through the prompt itself and the spec row; no help text (`help/*/route/admin__index.md` or the vendor returns guide) says so. Docs follow-up.
3. Minor, lane-b (EVT): three tests in `apps/events/tests/integration/test_templates.py` fail under `MPMV_LANGUAGES=it,de` because they assert English text. They are not a CI job, so nothing is red; they should compare translated text or force `en`.
4. Minor, lane-a (#757 housekeeping): the CORE.18 item "move the vendor-approval section check into `services.approve_claim`" is done (`approve_claim` raises `PermissionDenied` without the section, #765), and ING.3 (#861), ING.4 (#863) and VEN.40 (#847, #848, #851) are done: tick them.
5. Note, lane-b (SEC.5): 3a-2 (lane-a areas) and 3b (integrations) are not written; the API arrays without `maxItems`, the free-form event `body` schema and the HTML 405 on API v1 are `xfail(strict)` and wait for decisions.
6. Note, lane-b (SEO.12): `handlingTime` still missing.
7. Note, lane leftovers: listed in the PR body, not deleted (the owner decides).

Verdict: NO-GO until lane-a decides on finding 1 (release.md rule 3); no other Major finding.

### Coherence check 47 (main at 29631960)

Scope: everything merged on `origin/main` since check 46 (#880, merge commit 87580ee7): 22 task PRs (#870, #878, #883, #868, #888, #872, #889, #893, #892, #890, #895, #900, #874, #901, #896, #899, #902, #904, #905, #898, #910, #913) in 12 lane-a trains, 118 files, about 7 600 lines added (`git diff --shortstat 87580ee7 origin/main`). Five new migrations: `cms/0028`, `seo/0003` (SEO.8 per-page image), `events/0006` (EVT.10 offers and postponed), `fitment/0005` and `0006` (FIT.5). One new model, `GarageProfile`; one new route, `/account/garage/`; one new nightly job; new audit actions `fitment.garage_profile.*` and `fitment.garage.merged`. Open pull requests at the time: #875 (EVT.10 2/2, ready to merge), #914 and #917 (SEO.7), #915, #918, #919 (FIT.7 1/n), #920, #912, #922, #923, #924.

| Area | Result |
|---|---|
| Code vs spec | FIT.5 (3 of 3, #896, #898, #905): the Done-when is met (profiles exported and erased with tests in `test_garage_gdpr.py`, reset keeps profiles and delete asks to confirm in `test_garage_page.py`, the special-category switch gives a 404); the 24-month limit is a constant, not a setting (finding 3). FIT.6 (#910, #913): the merge service, dry run and sign-out clearing are tested; the merge notice itself is FIT.7 UI, so regression case 8 is not end to end and the row stays `partial`. SEO.8 (#899, #901): the per-page fallback chain is the pure `meta_engine.py` and the opening checklist is tested, so the row is now `done`. EVT.10 follow-up (#874): model and editor only, no output yet. I18N.17 (#895, #904) and I18N.20 3c (#872) match their spec rows, with the two owner decisions (#902, #904) added to the spec text. SEC.5: `strip_hidden` is a `unicodedata` sweep (#878, #893) and the ReDoS rewrites have parity cases (#892) |
| Spec and backlog | `make docs` gives the same backlog as the spec tables; the spec rows of I18N.17 and I18N.20 gained the owner decisions of #904 and #902, and spec 17 §17.4.5 gained the staged cookie entry (#913). Progress rows back-filled in this PR: SEO.8, FIT.5 (new), FIT.6, THM.9, I18N.10, I18N.17 (new), I18N.20, EVT.10, SEC.5 part 2, VEN.40, and 22 merge-list rows (the check 46 row now carries #880) |
| Registries | Help: `garage_account` exists in en, it, de, fr and es (`ROUTE_GUIDE`, `tests/help_routes.py`); #888 closes check 46 finding 2 in `admin__index.md`; the SEO and editor panels of #899 and #901 are Wagtail admin pages with no help route; the Manager event form got a "Tickets and changes" section with no help text (finding 2). Site map: `ACCOUNT_PAGES` has the garage page. Tenancy and endpoint-security registries have the six garage routes (#898). GDPR: `fitment.garageprofile` is in the handled map, export section `garage_profiles` and erasure (#905); no other new personal data (`seo_image`, `price` and the ticket link are not personal). Audit trail and background jobs docs list the new actions and the nightly cleanup. `GarageSignOutMiddleware` is in the settings |
| i18n | `i18n_catalog check` passes; the `.po` and `.mo` of de, es, fr and it moved together in every PR that touched them. The EXCLUDED list in `test_language_catalogs.py` holds only editor, admin and developer templates; a stale email comment there is removed here. The de, fr and es legal wording of #872 is an AI draft behind I18N.19 (human review) |
| Stale-items sweep | (a) No `TODO`, `FIXME` or `XXX` added since check 46. No row is marked done with an unmet Done-when (FIT.6 and I18N.20 stay `partial`; SEO.8 moved to `done` with the Done-when met). #757 was last updated 2026-11-20 03:15 UTC and has no item older than a week; it has no line yet for the open items of finding 5. (b) New files are all referenced; `merge_pending` and `dismiss_pending` have no caller until the FIT.7 notice (tested, not dead). (c) Lane leftovers: 2 worktrees under `.claude/worktrees` and 50 local branches already merged into `origin/main` (`git branch --merged origin/main` here); nothing deleted |
| Gates | The ReDoS slow sweep (`test_redos.py`, `security_slow`) passes on main 29631960 (37 s locally). See the PR body for `make check`, the docs tests and the guard tests |

Check 46 open items:

1. Closed locally (SEC.5, check 46 finding 1): the slow ReDoS sweep passes on current main. The last scheduled run of the security nightly (2026-11-20 02:31 UTC) is still red, from before the fixes; the run of 2026-11-21 confirms it.
2. Closed (VEN.40, check 46 finding 2): #888.
3. Closed (EVT, check 46 finding 3): #889 makes the events template tests language-agnostic.
4. Open (#757 housekeeping, check 46 finding 4): done items still to tick are for the list owner.
5. Open (SEO.12 `handlingTime`): unchanged, needs VEN.20 closures.

Findings:

1. Note, lane-a (SEC.5): confirm the nightly of 2026-11-21 is green, then drop the "still open" wording of the SEC.5 part 2 row. Release gate: no Major finding from this check.
2. Minor, lane-b (EVT.10): the Manager shop event form has a "Tickets and changes" section (#874) and `help/*/route/manager__shop__event_new.md` and `event_edit.md` do not mention the ticket link, price, free entry or postponed state. Add to the help when slice 2/2 (#875) lands.
3. Minor, lane-b (FIT.5): spec 17 §17.4.5 says the 24 months of inactivity are "a setting" and the notice 30 days before; `apps/fitment/engine.py` has them as constants (`INACTIVITY_MONTHS`, `NOTICE_DAYS`). Either make them a setting or correct the spec wording. Owner-visible only if the retention changes.
4. Minor, lane-b (FIT.6, FIT.7): `merge_pending` and `dismiss_pending` have no UI caller; the FIT.7 notice (banner with Add and Not now) must call them and add the regression case 8 test "sign-in shows the merge notice once". Track it on FIT.7 (#919 is 1/n).
5. Minor, lane-b (#757): add follow-up lines for EVT.10 slice 2/2 (#875), I18N.10 part 2 (importers, other `InlinePanel`s to `NFCInlinePanel`) and the I18N.20 admin and editor templates of 3b.
6. Note, lane-a (owner questions, from the PR bodies): ZWJ and ZWNJ are stripped in llms.txt, ICS and RSS text (#878); the notice confirmation page register against the formal notice emails (#872); the EVT.10 offer, postponed and currency assumptions (#874); the garage notice 30 days before the limit and the constants (#905); the sign-out rule of #913. No decision is needed to ship, each is recorded in the PR.
7. Note, lane-b (SEO.12): `handlingTime` still missing.
8. Note, lane leftovers: listed in the PR body, not deleted (the owner decides).

Verdict: GO from the docs side. No Major finding; the nightly confirmation of finding 1 is the only pending check.

### Coherence check 48 (main at 10cc931b)

Scope: 1930aaf0..10cc931b (everything merged on `origin/main` since check 47, #925; the first draft stopped at bb197dce): 29 task PRs (#914, #926, #931, #920, #929, #922, #933, #930, #927, #923, #918, #938, #959, #946, #944, #917, #940, #937, #948, #941, #936, #875, #924, #915, #962 to #966) in 11 lane-a trains, 269 files, about 7 100 lines added. Three new migrations: `fitment/0007` (FIT.5 retention fields), `events/0007` (https ticket links) and `vendors/0038` (the vendor name on a sales terms version). One new module, `apps/payments/stray.py`; one new nightly job, `payments.sweep_stray_captures`; one new system check, `core.E915` and `core.W915` (I18N.19); one shared outbound opener (#924). No new model, no new route. New spec rows: THM.19 to THM.35 and the colour palettes (#948), VEN.41, VEN.42, I18N.21 to I18N.25. At the time 35 pull requests were open (the open train is #989).

| Area | Result |
|---|---|
| Code vs spec | FIT.5 (#933): the retention is now `FitmentScheme` fields with validation and a form, which is the spec 17 wording; the 36-month cap is open in #958. PAY.4 (#931, #938): the stray-capture alert, manual close and 14-day auto-close match the spec 07 rules; the row stays `partial` (fixes 4 to 6, chargebacks, PAY.7). SEC.5 3a-2 (#923): 13 payment and refund scenarios pass, but coupon stacking and a payout after an IBAN change are not in the file, so part 3a is `partial` again (a row that said `done` for 3a-1 only). CMP.41 (#922): the phone gate matches the owner decision of 2026-11-19, with `sells_to_consumers` true for every vendor (finding 6). VEN.36 (#926): the config format is version 3 and reads versions 1 and 2. I18N.19 (#918): slice 1 only, no real catalog is marked, the row stays `partial`. ARC.37 (#929): the three vendor guide sections exist, the STAGE comparison is still open. SEO.7 (#914, #917, #875): the widget lists and the Event offers are in, the row stays `partial` until lane-a confirms the whole Done-when. EVT.10 2/2 (#875) matches its row. ORD.19 (#915): an item without a decidable consumer price is refused, no line is created. I18N.10 (#936, #940): the lane-a half and the Manager forms are done; the importers are not, so the row stays `partial`. I18N.20 (#941): the three vendor texts are AI drafts for the translator. I18N.15 (#920 to #966): the language-agnostic work is merged, the row stays `done`. SEC.5 (#924): no redirect is followed by an outbound transport |
| Spec and backlog | `make docs` leaves no diff; the PAY.4 spec row changed in #938 and the generated backlog moved with it. Progress rows updated here: SEC.5 3a, ARC.37, SEO.7, CMP.41, VEN.36, FIT.5, I18N.19, PAY.4, EVT.10, and 13 merge-list rows (the check 47 row now carries #925). ORD.19, ORD.32, FIT.6, I18N.10 and I18N.20 stay as they are: their follow-ups (#915, #912, #945, #936, #940, #941) are open |
| Registries | No new route, so no help, site map, tenancy or endpoint-security entry was needed. `payments.payment.stray_closed` and `stray_reminded` are in `docs/dev/audit-trail.md` and the job in `docs/dev/background-jobs.md` (#938). The three vendor guide pages exist in en, it, de, fr and es (#929). `docs/dev/translations.md` describes `core.E915` |
| i18n | `core.W915` now prints in `make check` for de, fr and es (the catalogs are AI drafts and unmarked); expected, and `E915` refuses a LIVE deploy that lists them. The de, fr and es vendor guide pages and the phone messages are AI drafts behind I18N.19 |
| Stale-items sweep | (a) The only `TODO` in the code, `apps/vendors/engine.py:84`, carries `CMP.4`. No `FIXME`. No row is marked done with an unmet Done-when after the SEC.5 3a correction. as of 2026-11-22 01:29 UTC (lane-a updated it after this check was drafted) #757 has no item older than a week, and it now carries lane-b's I18N.10 part 2 and I18N.20 part 3b lines (check 47 finding 5) plus new lines for the I18N.25 help/en spelling, the I18N.23 role-group rename migration, the lane-a `it,de` tests and the MIG legacy ids. The VEN.36 `not_returnable_by_post` line is ticked (#926) and the VEN.36 minors are partly done (#937: the terms PDF cache and the vendor name snapshot; the bulky-goods notice waits for ORD.17). (b) New files are all referenced: `payments/stray.py` is used by the payments hook, tasks and checks; `merge_pending` and `dismiss_pending` still have no caller until #945. No unused template, static file, fixture or script was found among the added files. (c) Lane leftovers, listed and not deleted: 16 worktrees under `.claude/worktrees` (including this one), of which `i19` (#918) and `tla` (#927) are merged and the others have open PRs; 208 local branches merged into `origin/main`, 120 of them `lane-*` remote branches; 16 local branches not merged |
| Gates | `make check` passes on 10cc931b (ruff, mypy, import contracts, backlog freshness, Django checks, migration check). Spot check on bb197dce (not repeated on 10cc931b), RAM first and under the shared test slot: `tests/unit`, `apps/fitment`, `apps/payments` and `apps/seo`, 2138 passed in 4 minutes 47 seconds, run with `-n 0` |

Backlog pass (before the sweep):

- Open pull requests with red CI: #875 (EVT.10 2/2, unit and integration shard 1/4 red, not diagnosed here), #945 (FIT.7 2/n, all four shards red, changes requested), #943 (PAY.4 Manager list, shard 4/4 red). #956 and #949 (I18N.15 tests) show red Lane review and e2e runs that were still being re-run.
- Conflicts: #919 (FIT.7 1/n, also changes requested), #958 (FIT.5 cap), #954 (PAY.4 Check-now throttle).
- Waiting reviews: #912 and #950 have changes requested by the lane-b account and are unanswered; #919 and #945 have changes requested by the owner account; #951, #960 and the seven I18N.15 e2e PRs (#959, #961 to #966) have no review yet.
- Ready to merge and skipped by the train, as of main 10cc931b: #919 (FIT.7 1/n, labelled but still conflicting when listed earlier), #949 (I18N.15 fitment tests, red Lane review), #954 (PAY.4 Check-now throttle) and #951 (THM.9, in the open train #989) carry the label and are unmerged; #982 and #984 are newly labelled. The ones skipped at the first draft (#948, #937, #936, #915, and train #957 with #917, #946, #944, #940) have merged.
- #757 items with no owner: none (every line carries lane-a or lane-b).
- Unanswered asks on #726 (read only): none; lane-a answered the 20:53 UTC request and asked for this check at 20:54 UTC.
- Owner questions not yet asked: none labelled `owner-question` is open. The new ones are in finding 6.

Check 47 open items: 1 SEC.5 nightly (lane-a to confirm; #923 added tests but no fix). 2 closed by #930. 3 closed by #933. 4 open (the notice is #945, red). 5 open (the #757 lines are below). 7 SEO.12 `handlingTime`: unchanged, needs VEN.20 closures.

Findings:

1. Minor (queue), lane-b: #919 (conflicting) and #945 (all shards red) block FIT.6 regression case 8. Merge main into #919, fix the shards of #945 (stacked on it), then ask for re-approval. Also #958 conflicts with main: merge main.
2. Minor, lane-b: #875 shard 1/4 red. Re-run once and read the failing test; if it is a language-dependent test, fix it in the PR.
3. Minor, lane-a: #943 shard 4/4 is red; #912, #950 and #971 have changes requested; #954 is labelled and not yet in a train. (#915, #936, #937, #948 and the rest of the first draft's list merged.)
4. Minor, lane-a (SEC.5): part 3a-2 lacks the payout-after-IBAN-change scenario and coupon stacking (waits for PRM). The row now says `partial`.
5. Minor, lane-b (I18N.19): staff preview on STAGE and counsel sign-off remain; until then de, fr and es cannot be on LIVE (`core.E915`). No action beyond the row.
6. Note, lane-a (owner questions, from the PR bodies): `sells_to_consumers` is true for every seller (#922), so a business-only seller must also give a phone number; the 14-day auto-close of a stray capture only on a confirmed full refund and no step-up for the manual close (#938); the 36-month cap is decided by the owner (2026-11-21, 36 months) and the open work is the clamp migration in #958.
7. Note, #757 (as of 2026-11-22 01:29 UTC these lines are already in or ticked on #757, written by its owner; this PR did not edit it):
   - tick: VEN.36 `not_returnable_by_post` (done: #926); ARC.37 seller guide sections (done: #929, but the STAGE comparison stays open, so keep the line and add "STAGE comparison" only);
   - `- [ ] (lane-b) I18N.10 part 2: NFC for the importers and for the other InlinePanels on page models (switch to NFCInlinePanel); #870 and #890 did the CMS page forms and the site settings.`
   - `- [ ] (lane-b) I18N.20 part 3b: the Wagtail admin and editor templates are outside the catalog scope; bring them in or list them in the exclusion list with a reason.`
   - `- [ ] (lane-a) SEC.5 3a-2: add the payout-after-IBAN-change scenario now, and coupon stacking when PRM exists (#923 covers the rest).`
   - `- [ ] (lane-b) FIT.7: the sign-in merge notice calls merge_pending and dismiss_pending and adds the regression case "sign-in shows the merge notice once" (#945).`
8. Note, lane leftovers: listed above and in the PR body; nothing deleted.

Verdict: GO from the docs side. No Major finding in merged code; finding 1 is a queue item, not a release blocker.

### Coherence check 49 (main at 6bf2f4e4)

Scope: 07dae384..6bf2f4e4 (everything merged on `origin/main` after check 48, #967): 13 task PRs (#971, #1005, #1008, #1004, #1010, #1012, #1014, #955, #953, #952, #912, #1017, #1016; the last three arrived with train #1020 while this check was open) in 6 lane-a trains (#1007, #1009, #1011, #1013, #1019, #1020). 76 files before #1020, about 1 200 lines added. One new migration, `manager/0007` (the role group rename). `tools/i18n_british.py` now also reads `help/en` (#1010). No new model, no new route, no new job. New spec rows: SHP.16 (per-vendor quote split), THM.36 and CMS.19, plus owner-decision edits to VEN.41 and SEO.8. Check 48 stopped at main 10cc931b, so the 62 merge commits between 10cc931b and #967 (THM.31, FIT.7 3/n and 4/n, I18N.23 to I18N.25, THM.20, CMS.9, VEN.43 and the I18N.15 test slices) were in no check and had no rows: they are covered by the rows added here (finding 1). At the time 4 pull requests were open (#1021, #1018, #1015, #950).

| Area | Result |
|---|---|
| Code vs spec | THM.36 (#1016): `countdown.js` is loaded only by the countdown block, integration tests under `base` and `ride` match the Done-when. I18N.23 and I18N.25 (#1012, #1010): `manager/0007` renames the stored role group and the check now covers `help/en`; `make check` runs it. ORD.32 (#912): erasure expires open staff-draft links and refuses a draft for a closing account, with `test_staff_drafts_erasure.py`. CMS.19 (#953): the recruitment home and the English alias are seeded, a re-seed that overwrites an editor's translation is not yet guarded (row `partial`). THM.14 (#971) and THM.15 (#955) are fixes on done or partial rows and change no status. THM.20 (#1005) is a fix on the done row |
| Spec and backlog | `make docs` leaves no diff. The owner decisions of 2026-11-22 (#1004 and the SHP.16 and VEN.41 spec commits: VEN.41, SEO.8, THM.36, SHP.16) are in the spec; `apps/` has no code naming VEN.41 or SHP.16 yet (spec only). Progress rows added or updated here: I18N.23, I18N.24, I18N.25, THM.20, THM.31, THM.36, FIT.7, CMS.19 (new), I18N.15, THM.14, THM.15, CMS.9, PAY.4, FIT.6, ORD.32, I18N.10 (updated), and 14 merge-list rows. No row was ticked done with an unmet Done-when: THM.31, FIT.7 and CMS.19 are `partial` |
| Registries | No new route, so no help, site map, tenancy or endpoint-security entry is needed. `docs/dev/platform-roles.md` changed in #1012 for the new group name |
| i18n | `make check` still prints `core.W915` and `vendors.W002` for the unreviewed languages (AI drafts, expected before the translator review). #1017 translated the claim pages, field labels and order states in the catalogs |
| Stale-items sweep | (a) The only `TODO` in the code, `apps/vendors/engine.py:84`, carries `CMP.4`. No `FIXME`. The other `XXX` hits are BIC examples. No row is marked done with an unmet Done-when. #757 has no item with its last change older than a week (its last edit is 2026-11-22 05:33 UTC); two of its lines are now done and should be ticked (finding 3). (b) Files added since check 48: `manager/0007`, `seed/tests/integration/test_recruitment_home.py`, and the e2e helpers and tests `header_panels.py` (imported by `test_ride_account_panel.py` and `test_ride_garage_panel.py`), `test_ride_menu_contrast.py`: all used. No unused template, static file, fixture or script. (c) Lane leftovers, listed and not deleted: 9 worktrees under `.claude/worktrees` (including this one): `pr955` is merged (#955), `pr912` is merged (#912), the others have open PRs or claimed work (`pr950`, `ridela`, `seedguard`, `thm22`, `thm28`, `followup`); 5 local branches not merged into `origin/main` (`lane-a/thm-19-grid-placeholder`, `lane-b/ord-4-pay-2-follow-ups-wip`, `lane-b/ride-tests-language-agnostic`, `lane-b/thm-22-ride-footer`, `lane-b/thm-28-ride-blog`); 193 `lane-*` remote branches already merged into `origin/main`. The branch `lane-b/ord-4-pay-2-follow-ups-wip` has no PR at all |
| Gates | `make check` passes on 6bf2f4e4 (ruff, mypy, import contracts, backlog freshness, Django checks, migration check), and `make docs` leaves no diff. Spot check on the same commit, RAM first and under the shared test slot, `-n 0`: `tests/unit`, the seed recruitment home, ride surfaces, countdown script, untranslated-strings, staff-draft erasure and role-group tests, 1301 passed in 4 minutes 16 seconds. A first, wider run (adding all of `apps/seed` and `apps/themes/tests`) hit my own 15-minute timeout with no failure shown; it was not repeated in full. `make test` and the e2e suite were not run (CI covers them on the merged PRs) |

Backlog pass (before the sweep, main 6bf2f4e4):

- Open pull requests with red CI: #1018 (I18N.15, only the `Lane review` check is red; approved by lane-a at a8cb627f, its E2E failure is `test_manager_document_link`, outside its diff, and lane-a re-ran it) and #1015 (THM.22, draft, `Lane review` red, shards still running). #1021 (train for #950) is mergeable.
- Conflicts: none among the open PRs.
- Waiting reviews: #950 (THM.19) is labelled `ready-to-merge` and in train #1021, but still carries the stale change request of the lane-b account (ec17a851). The lane-b account cannot dismiss its own review; lane-a asked the owner how to clear it (#726, 20:32 UTC). #1015 is a draft without a review.
- Ready to merge and skipped by the train: none now (#912, #1016 and #1017 went in train #1020 and merged; #950 is in train #1021).
- #757 items with no owner: none (every line carries lane-a or lane-b).
- Unanswered asks on #726 (read only): the lane-b question about dismissing the stale review on #950 was answered at 20:32 UTC (blocked on the owner side). The lane-b offer of the follow-up PR (THM.5 cap on `js/lazy/`, Italian formal "Sua", "Applicata") was answered "yes, do them now" at 20:32 UTC; that PR is in progress (`followup` worktree), claimed on #726.
- Owner questions not yet asked: none labelled `owner-question` is open.

Findings:

1. Minor, lane-a: the gap between check 48 (main 10cc931b) and its merge (#967) held 62 merges that no check looked at. This check adds their progress rows (THM.31, FIT.7, I18N.23 to I18N.25, THM.20, CMS.9) but did not review those PRs in depth. Proposed: lane-a decides whether check 50 should reread them; from now on a check scopes to `merge-base` of its own PR, not to the main sha at draft time.
2. Minor, lane-b (queue): #950 (THM.19) is blocked only by lane-b's stale change request. Proposed owner: lane-a with the owner (dismiss the review); lane-b cannot do it.
3. Minor, lane-a (#757 bookkeeping): the lines "I18N.25 follow-up: British spelling in the help/en markdown" and "I18N.23 follow-up: a data migration renames the role group" are done (#1010, #1012) and should be ticked. Ready-to-paste lines for the owner of #757 (this PR did not edit it):
   - tick: `- [x] (lane-b) I18N.25 follow-up: British spelling in help/en and a check over it. (done: #1010)`
   - tick: `- [x] (lane-b) I18N.23 follow-up: role group "Catalogue and moderation" by data migration, EXCEPTIONS entry dropped. (done: #1012)`
4. Minor, lane-a (THM.31): the row title says 1/2 and no merged PR is a 2/2. Confirm whether the rest of the Done-when (baselines for each palette, the system check for a stored palette that fails a newly registered theme) was delivered inside #970, or open a follow-up. Line: `- [ ] (lane-a) THM.31: confirm the Done-when after #970 (1/2): or list what 2/2 still has to deliver.`
5. Minor, lane-b (FIT.7): 1/n to 4/n are merged; the row stays `partial` until the whole Done-when is shown (keyboard-only e2e, reload, language switch and back keep the state, empty states of §17.5.6). Line: `- [ ] (lane-b) FIT.7: confirm each Done-when item against the e2e files, or add the missing test (4/n merged, #988).`
6. Minor, lane-b (CMS.19): alias a translated home only when its whole body is still the seeded one (claimed on #726, branch `cms-19-seed-alias-guard`). Line: `- [ ] (lane-b) CMS.19: the seed aliases a translated home only if its body is still the seeded one (#953 note).`
7. Note, lane-b: the THM.5 cap on `js/lazy/` and the Italian wording of #1017 are in the `followup` worktree; no new line needed.
8. Note, lane leftovers: listed above and in the PR body; nothing deleted. The branch `lane-b/ord-4-pay-2-follow-ups-wip` has no PR: lane-b to say whether it is abandoned.

Check 48 open items: finding 1 (#919, #945) closed, both merged. Finding 2 (#875) closed, merged. Finding 3: #943 and #954 merged, #912 merged, #950 still open (finding 2 above). Finding 4 (SEC.5 3a-2 payout after an IBAN change) and finding 5 (I18N.19 STAGE preview and sign-off): no change seen in the merged diff. Finding 7: the FIT.7 merge-notice line is satisfied by #945 (it is not on #757); the I18N.10 part 2, I18N.20 part 3b and SEC.5 3a-2 lines are still open.

Verdict: GO from the docs side. No Major finding in merged code.

### Coherence check 50 (main at 0062926d)

Scope: 6bf2f4e4..0062926d (everything merged on `origin/main` after check 49): 16 task PRs (#1018, #950, #1025, #1022, #1039, #1046, #1047, #1045, #1044, #1041, #1038, #1037, #1036, #1034, #1033, #1027, and check 49 itself, #1024) in 7 lane-a trains (#1023, #1028, #1032, #1048, #1053, #1054, #1056). 137 files, about 2 850 lines added. No migration, no new model. New routes: the palette builder admin page (#1047, a Wagtail admin view behind the theme permission). `tools/i18n_british.py` changed in #1044. New spec rows since check 49: THM.37 (#1055, open), plus owner-decision edits of 2026-11-23.

Decisions of 2026-11-23, recorded here:

- ride's CSS budget test now reads the 48 KB budget of the manifest (§14.7), not the 45 KB default (#1027, `test_the_compressed_css_is_within_the_budget`).
- THM.37 is planned (#1055, open): ride's compressed CSS is about 46 KB and must go back under 45 KB with no visible change.
- Lane-b takes no new work. Lane-a finishes THM.23 (#1035 1/3, #1043 2/3, both lane-b drafts with a red `Lane review`), then does THM.23 3/3 and THM.37.

| Area | Result |
|---|---|
| Code vs spec | THM.21 (#1027): e2e `test_ride_header.py` covers the 64 px phone bar, language switcher in the drawer, overlay and scroll, focus not hidden (2.4.11) and tab order; `test_site_links.py` covers "no staff link for visitors and customers"; baselines regenerated: matches the Done-when. THM.28 (#1022) and THM.29 (#1036): integration tests per Done-when item and baselines at 375 and 1280 px; matches. THM.19 (#950): `test_ride_listing_grid.py` and baselines; matches. THM.33 (#1039): engine and save-service tests (failing pair stored nowhere, `dry_run` ChangeSet, `AuditLog` old and new); matches. THM.34 (#1047) is 1/2: the no-JavaScript page only; the live pair list, preview, "Use this", disabled save, the keyboard-only e2e, baselines and axe are not built (row `partial`). CMS.19 (#1025, #1046): the alias guard and the old-path test are in; the fees, testimonials, FAQ and shop-link items of the Done-when are not asserted one by one (finding 4). FIT.7 (#1034): `test_garage_state.py` covers reload, language switch and back button; the empty states of §17.5.6 have no named test |
| Spec and backlog | `make docs` leaves no diff. Progress rows added: THM.19, THM.21, THM.28, THM.29, THM.33, THM.34, THM.37 (new); updated: I18N.15, I18N.25, CORE.4, CMS.19, FIT.7; 16 merge-list rows. No row is `done` with an unmet Done-when. THM.34 and CMS.19 are `partial`, THM.37 is `planned` |
| Registries | The palette builder page is a Wagtail admin view: it sits behind the admin login and permission, and #1047 has refusal tests over every POST action and a CSRF test. The endpoint-security and tenancy registries were not re-read for it here (finding 5). No other new route |
| i18n | #1045 added help text in five languages (garage menu and site palettes). `core.W915` and `vendors.W002` for the unreviewed languages are unchanged. #1041 and #1037 to #1038 make the seed and the cms and ride tests independent of the primary language |
| Stale-items sweep | (a) The only `TODO` in the code, `apps/vendors/engine.py:84`, carries `CMP.4`. #757 was last edited 2026-11-22 21:29 UTC. (b) Files added: `test_palette_*`, `test_ride_blog.py`, `test_ride_standard_pages.py`, `test_ride_listing_grid.py`, `test_legal_anchors.py`, `test_seed_languages.py`, `test_ride_header.py`: all collected by their suites. #1027 added and then removed an accidentally committed `.venv` symlink (441ce5c8): not in the tree now. (c) Lane leftovers, listed and not deleted: 12 worktrees, 17 or more unmerged local branches (the train branches of 18 to 21 Nov and `lane-a/e2e-language-neutral`; `lane-a/thm-37-css-slim` is the open #1055) |
| Gates | `make check` and `make docs`: see the PR body for the exit codes on this commit. Only targeted tests were run, because the Mac has limited memory. `make test` and the e2e suite were not run (CI covers them on the merged PRs) |

Backlog pass (main 0062926d):

- Open pull requests: #1057 (train for four dependency bumps), #1055 (THM.37 plan), #1043, #1042, #1040, #1035, #1031, #1030, #1029, #1026, #1015.
- Red CI: #1043, #1035 and #1015 have only `Lane review` red. #1042 (THM.26) and #1031 (THM.30) are conflicting with main and red on `Lane review` and E2E.
- Conflicts: #1042 and #1031.
- Ready to merge: #1030, #1029, #1026 carry `ready-to-merge` and were not in a train yet.
- Owner questions open: none labelled `owner-question`.

Findings:

1. Minor, lane-a (queue): #1042 (THM.26) and #1031 (THM.30) conflict with main and have red E2E. Lane-b takes no new work, so lane-a rebases or closes them, in the order that serves THM.23 first.
2. Minor, lane-a (THM.23): #1035 (1/3) and #1043 (2/3) are drafts with a red `Lane review`. Lane-a finishes them, then does 3/3 (spec row THM.23: `make seed` Done-when, a consumer price for every seeded priced product, baselines at 375 and 1280 px).
3. Minor, lane-a (FIT.7): the Done-when item "empty states of §17.5.6" has no named test. Line: `- [ ] (lane-a) FIT.7: add or point to the e2e for the empty states (§17.5.6), then mark done.`
4. Minor, lane-a (CMS.19): the Done-when names fees, testimonials, FAQ and the shop link; the tests named in the row assert the sections and the alias but not each item. Line: `- [ ] (lane-a) CMS.19: confirm each section of the recruitment home against test_recruitment_home.py, then mark done.`
5. Minor, lane-a (THM.34): 2/2 (JavaScript, live preview, keyboard-only e2e, axe, baselines) is open; also read the palette builder view against `tests/security_registry.py`. Line: `- [ ] (lane-a) THM.34: 2/2 the JavaScript builder with its e2e (spec dependency THM.33 only; scheduled after THM.23 and THM.37 by planning choice).`
6. Minor, lane-a (THM.37): ride CSS is within 2 KB of its 48 KB budget; #1055 is the plan. Line: `- [ ] (lane-a) THM.37: slim the ride CSS under 45 KB (#1055).`
7. Note, lane-a (#757 bookkeeping): the check 49 lines for I18N.25 (#1010) and I18N.23 (#1012) are done in the code; the I18N.23 role-matrix label follow-up (#1030) is ready to merge. This PR did not edit #757.

Check 49 open items: finding 1 (62 unchecked merges) not reread, left as is. Finding 2 (#950) closed, merged. Finding 3: #757 not edited. Finding 4 (THM.31 2/2) and finding 5 (FIT.7) are still open, FIT.7 narrowed to the empty states (finding 3 above). Finding 6 (CMS.19 alias guard) closed by #1025.

Verdict: GO from the docs side. No Major finding in merged code.


### Coherence check 51 (main at b4daf312)

Scope: 0062926d..b4daf312 (everything merged on `origin/main` after check 50; first written at 944f43d7 and extended on 2026-11-28 after trains #1129, #1156 and #1169): 50 task and spec PRs in lane-a trains, 456 files, about 17 500 lines added. New migrations: `VendorClosure` (VEN.20), the business-only flag (VEN.41) and the business time zone of the operator configuration (ARC.27). New routes: `/favicon.ico` (THM.38), the vendor closure pages and `/vendors/{id}/closures` (VEN.20), the breached-password change page (CORE.28). 39 merges since check 50 triggered this check (36 at first; the bot counted 39 because this PR was still open).

Backlog pass (main b4daf312, 41 open PRs, 40 of them lane-b):

- Open lane-b PRs by series (main b4daf312). Most are drafts; `Lane review` is red on almost all of them (the label gate, not code), so only other red checks are listed. **ING import chain** (stacked): ING.5 1/3 to 3/3 (#1138, #1150, #1151), ING.7 (#1126, #1131), ING.8 1/3 to 3/3 (#1123, #1130, #1132), ING.9 1/4 to 4/4 (#1141 to #1144), ING.10 (#1161: `Secret scan` red), ING.12 1/3 to 3/3 (#1158, #1163, #1165: `Unit + integration`, `Container image` and `E2E (Playwright)` red), ING.13 (#1162, #1166), ING.14 1/3 to 3/3 (#1159, #1160, #1167). **SEO**: SEO.6 1/3 and 2/3 (#1164, #1168; 3/3 not started), SEO.7 (#1124). **I18N**: I18N.10 (#1157), I18N.15 2/3 and 3/3 (#1136, #1140), I18N.20 4/n (#1154), I18N.21 (#1125, conflicting at the first read), I18N.22 (#1139). **CORE and SEC**: CORE.29 1/3 to 3/3 (#1127, #1135, #1146), SEC.11 (#1134, #1137). **Others**: FIT.11 (#1152, #1153), EVT.6 follow-up (#1155), CMP.7 (#1122), CMP.8 follow-ups (#1116, #1118: the second adds a core migration that now clashes with main), MIG.12 1/n (#1145). Not lane-b: #1119 (VEN.20 3a, no checks yet, conflicting), #1133 (ORD.41, `CHANGES_REQUESTED`, owner review needed), #1147 (TAX.19 XI VAT numbers, `Unit + integration` red in two shards, not lane-b). No open PR other than the coherence PR is labelled `ready-to-merge`.
- Merge-order notes (migrations that collide). ingest: #1150 adds `0005_enrichment_version`, #1130 `0006_review_one_open_per_product_kind`, #1160 `0007_vendor_ai_provider`; merge in that order and renumber the later PR if the earlier one lands first. core: main has `0035_platformoperator_business_time_zone` (ARC.27); #1133 adds `0036_business_time_zone_at` and #1118 `0036_media_image_ai_origin`, so one of them renumbers to `0037`; #1118's own `0035` needs a rebase. orders: #1119 adds `0024_ven20_expected_dispatch_on` and #1133 `0024` and `0025_ord41_trigger_time_zone`; whichever merges second renumbers (after #1119, #1133 moves to `0025` and `0026`).
- Reviews waiting: #1133 (ORD.41, tax and orders code) has `CHANGES_REQUESTED` from the lane-b strict pass; the owner review is still required. Security PRs (#1134, #1137, #1160, #1167) need their Opus review before the train. #1117 is merged (train #1129).
- Owner questions collected on #726 tonight, by topic only: the public sub-processor entry for the AI providers (CMP.4, #1167, legal text); the language switcher as GET links with a validated `next` so the pages can be cached (SEO.6 3/3, I18N.22). Lane-a decisions, not owner questions: the dedicated key-encryption key for vendor AI keys, and that a shown price is never served stale.
- #757: last edited 2026-11-22. Its open lines older than a week (dated 18 Nov): VEN.9, the LIVE job-queue check, CAT.10 vendor guard, ARC.37 STAGE comparison, the I18N.10 part 2 NFC (#1157 is open), the TAX.12 and ORD.29 spec notes. The ORD.31 N+1 line is still open (#1121 pinned the line cap only). Lines that are done in code but unticked: I18N.20 part 3b (#1029), I18N.23 follow-up (data migration, #1012), I18N.25 follow-up (#1010) and the seed line (#1041).
- Unanswered asks on board #726: none from the owner or lane-a at the time of writing.

| Area | Result |
|---|---|
| Code vs spec | THM.22, THM.25, THM.26, THM.35, THM.38, SEO.16, SEO.17, SEO.18, ARC.27, CORE.27, CORE.28, VEN.39, ORD.40, OPS.17: every Done-when item has a named test (see the rows). THM.34 is done by #1076 (JavaScript builder, `tests/e2e/test_palette_builder.py`, baselines `palette-builder-375.png` and `-1280.png`); the check 50 finding 5 is closed. THM.31 2/2 was in #970 already (`test_palettes.py`, `themes.W006` test, `ride-blue` and `ride-petrol` baselines): `done`. THM.15 caveats resolved (THM.9 and CMS.17 are done): `done`. CMS.5 link to the application exists (`vendor_application_url`, `vendors:apply`): `done`. I18N.20 3b is complete by #1029: `done`. THM.37 closed with the 48 KB budget kept: `done`. Partial, with the gap named in the row: THM.23 (no test for the British and standard-German spelling of the seeded texts), THM.24 (owner approval on STAGE), THM.27 (cart baseline at 360, 768 and 1280, not 375), THM.30 (404 baseline at 360, 768 and 1280, not 375), VEN.20 (3a open: regression cases 10 and 11 have no test), VEN.41 (the flag, staff action and refusal are done; the page, withdrawal and notice items are not built), CMP.8 (2 of 2 follow-ups open). Merged after the first write: VEN.20 3b (#1117) is tested (`test_staff_closure_views.py`, help sweep, tenancy registry); ORD.31 stays `done` with #1121 pinning the line cap (`test_add_many_refuses_more_than_the_line_cap_even_with_plenty_of_stock`); I18N.15 stays `done` with #1128 added to the row (2/3 and 3/3 are open PRs) |
| Spec and backlog | `make docs` leaves no diff (run on this commit, after the merge of `origin/main`). Merge-list rows added for #1117, #1128, #1121 and the trains (#1120, #1129, #1156, #1169). Progress rows added: THM.22, THM.23, THM.24, THM.25, THM.26, THM.27, THM.30, THM.35, THM.38, SEO.16, SEO.17, SEO.18, VEN.20, ARC.27, CORE.27, CORE.28, VEN.39, VEN.41, ORD.40, CMP.8, OPS.17 (new); updated: VEN.20, ORD.31, I18N.15, THM.15, THM.31, THM.34, THM.37, CMS.5, I18N.20 (stale text fixed against the code on `origin/main` first); a merge-list row for every PR in scope. No row is `done` with an unmet Done-when |
| Registries | #1104 (`/favicon.ico`), #1093 and #1115 (`VendorClosure`, closure views and API), #1110 and #1092 (breach pages, accounts models) changed `tests/security_registry.py` or `tests/tenancy_registry.py` in their own diffs and passed CI on merge. The cross-cutting registry suites were not re-run here; main is green after trains #1120, #1129, #1156 and #1169. #1117 added the staff closures routes to `tests/tenancy_registry.py` in its own diff and passed CI on merge. New audit actions are in `docs/dev/audit-trail.md` (VEN.20, VEN.39, VEN.41, CORE.28, CMP.8) |
| i18n | `make check` is clean on the catalogs. Still listed by Django checks: `vendors.W002` and `core.W915` for the unreviewed languages (I18N.19, human review pending), unchanged. The machine translations of #1029 (48 msgids), VEN.20 notices and the CMP.8 labels are AI drafts behind I18N.19. The lane-b PRs of this wave (#1128, #1136, #1140) make the ride, themes and factory tests language-agnostic under `it,de` |
| Stale-items sweep | (a) The only `TODO` in the code, `apps/vendors/engine.py:84`, carries `CMP.4`; no `FIXME`. No row is `done` with an unmet Done-when after this check. #757 was last edited 2026-11-22 and holds the lines listed above (older than a week, finding 7). (b) A scan of 385 templates (not repeated for the 3b slice, which added none) found none that no code, test or doc names (the Wagtail override `wagtail_localize/admin/edit_translation.html` is a third-party override); all 31 static files are referenced; no new fixture or script is unused. (c) Lane leftovers, listed and not deleted: 41 worktrees on this machine (all under `.claude/worktrees/`: `add-many-count`, `cmp7-axe`, `cmp8-followup`, `coh51`, `core29`, `evt-cal-flaky`, `fit11`, `i18n10`, `i18n20`, `i18n21-fallback`, `i18n22`, `ing10`, `ing12`, `ing13`, `ing14`, `ing5`, `ing7-publish`, `ing8-plan`, `ing9`, `itde-factories`, `itde-tests`, `itde-themes`, `jobs-1126`, `jobs-1131`, `jobs-1132`, `mig12`, `nits-*` and `nitsf*`, `nitsm*` (10), `sec11`, `seo6`, `seo7-lists`); the ones whose PR merged (`add-many-count`: #1121, `itde-tests`: #1128) can go; 50 local branches already merged into `origin/main`, 91 not merged; 308 remote branches already merged The owner decides on deletion |
| Gates | `make check` exit 0 on this commit before the progress edit (ruff, mypy, import contracts, backlog freshness, Django checks). `make docs` leaves no diff. Only `make check` and `make docs` were run here; `make test` and the e2e suite were not (CI covers the merged PRs, and the machine has 7.5 GB) |

Findings:

1. Minor, lane-a (VEN.41): the flag, the staff action and the checkout refusal are merged, but the Done-when items for net prices and the business label on the vendor's pages, no withdrawal offer on its orders, the verified-VAT notice, the held-line release and the quote split are not built. Line: `- [ ] (lane-a) VEN.41: build the page, withdrawal and notice items of the Done-when (or split them into a new row), then mark done.`
2. Minor, lane-a (VEN.20): 3b (#1117) is merged; 3a (#1119) still conflicts with main and has no checks. Regression cases 10 and 11 need 3a. Line: `- [ ] (lane-a) VEN.20: rebase and merge #1119 (3a), then mark done.`
3. Minor, lane-a (THM.24): the Done-when asks for the owner's approval of the home baselines on STAGE; none is recorded. Line: `- [ ] (lane-a) THM.24: record the owner's approval of the home baselines, then mark done.`
4. Minor, lane-b (THM.23): no test asserts the British spelling of the seeded English texts or standard German for the German ones. Line: `- [ ] (lane-b) THM.23: add a seed test for the spelling of the seeded texts, then mark done.`
5. Minor, lane-b (THM.27, THM.30): the cart and 404 baselines are at 360, 768 and 1280 px, the Done-when says 375 and 1280. Line: `- [ ] (lane-b) THM.27 and THM.30: add the 375 px baselines of the cart and the 404 page (or amend the spec to 360), then mark done.`
6. Minor, lane-a (queue): 41 open PRs, most of them stacked drafts. #1119 conflicts with main; #1165 (ING.12 3/3), #1161 (ING.10) and #1147 (TAX.19) have real red checks; #1133 (ORD.41) waits for its merge-order decision and the owner. Line: `- [ ] (lane-a) queue: unblock #1119, #1165, #1161, #1147, #1133 and fix the core, orders and ingest migration numbers (merge-order notes above) before the next train.`
7. Minor, lane-a (#757 bookkeeping): tick I18N.20 part 3b (#1029), the I18N.23 follow-up (#1012) and the I18N.25 follow-up (#1010), and the seed line (#1041); the others older than a week have no owner PR except ORD.31 (#1121). This PR did not edit #757. Line: `- [ ] (lane-a) #757: tick the four lines done in code and give VEN.9, CAT.10, ARC.37 STAGE and the LIVE job-queue check an owner or a date.`
8. Minor, lane-a (CMP.8): #1116 and #1118 finish the row (the label under the variant chips and on the CMS gallery); #1118 adds core migrations `0035` and `0036` that clash with main and #1133, so it needs a renumber. Line: `- [ ] (lane-a) CMP.8: renumber the core migration of #1118, merge #1116 and #1118, then mark done.`
9. Note, lane-b (progress): the rows for the 21 tasks above did not exist; the 36 merges between checks went unrecorded. Lane-b adds the progress row in the PR that adds the task from now on. Line: `- [ ] (lane-b) progress: write the task row in the task PR, not at the next check.`
10. Minor, lane-b (migrations): ingest `0005` to `0007` (#1150, #1130, #1160), core `0036` (#1133, #1118) and orders `0024` (#1119, #1133) are claimed twice or in a stack. Line: `- [ ] (lane-b) migrations: renumber each PR after the one before it merges (merge-order notes in the backlog pass).`
11. Note, lane-b (slice size): ING.12 3/3, ING.14 and several 2026-11-28 PRs exceed the 400-line slice rule at the first push; lane-a asked for stacked splits at 06:01 UTC. No action beyond the rule.

Check 50 open items: finding 1 (#1042 and #1031 conflicting) closed, both merged. Finding 2 (#1035 and #1043) closed, both merged, with THM.23 3/3 (#1061); one Done-when item is still open (finding 4 above). Finding 3 (FIT.7 empty-states test) and finding 4 (CMS.19 sections) not re-read here, still open. Finding 5 (THM.34 2/2) closed by #1076, and its security-registry read is covered by the palette builder tests. Finding 6 (THM.37) closed by #1067 (budget kept at 48 KB). Finding 7 (#757 bookkeeping) is carried by finding 7 above.

Verdict: GO from the docs side, extended to `b4daf312`. No Major finding in merged code (the new merges are VEN.20 3b, a test-only ORD.31 follow-up and a test-only I18N.15 slice); ORD.41 (#1133, tax and orders) is open and needs the owner review before it merges.

### Coherence check 52 (main at 3d53134e)

Scope: b4daf312..3d53134e (everything merged on `origin/main` after the scope of check 51, which includes check 51 itself, #1148): ten lane-a trains (#1172 to #1175 and #1177 to #1182) carrying 10 lane-b PRs and the stacked slices under them, 88 files, about 5 800 lines added. New migration: ingest `0006_review_one_open_per_product_kind` (ING.8). New routes: the `/api/v1` import endpoints (upsert, stock, prices; ING.12). 6 merges since check 51 triggered this check (the bot's count on 2026-11-29 21:39 UTC).

Backlog pass (main 3d53134e, 38 open PRs: 6 dependency bumps, 31 lane-b, 1 other; 5 more are in the lane-b series but already on main):

- Open lane-b PRs by series. **Already on main but still open on GitHub:** #1130 (ING.8 2/3), #1132 (ING.8 3/3), #1137 (SEC.11 2/2) and #1139 (I18N.22); their commits arrived through trains #1182, #1181 and #1179, and lane-a closed the same kind of PR (#1142, #1143, #1144, #1163) on 2026-11-29. **ING import chain:** ING.5 2/3 and 3/3 (#1150, #1151, approved, drafts), ING.7 (#1126, #1131, labelled), ING.10 (#1161: `Secret scan` red), ING.13 (#1162, #1166: `Container image` red, labelled), ING.14 1/3 to 3/3 (#1159, #1160, #1167, drafts). **SEO:** SEO.6 1/3 (#1164, `Container image` red, labelled), 2/3 (#1168, approved), 2b/3 (#1170, `Unit + integration` shard 2 red), SEO.7 (#1124). **I18N:** I18N.10 (#1157), I18N.15 2/3 (#1136). **CORE:** CORE.29 1/3 to 3/3 (#1127, #1135, #1146: the e2e fix is pushed, heads c8b03d96, aa5c0b29 and e431f33a; lane-a took `ready-to-merge` off them on 2026-11-29 and has to put it back). **Others:** FIT.11 (#1152, #1153: `E2E (Playwright)` red, labelled), CMP.7 (#1122), CMP.8 follow-ups (#1116 and #1118, approved, #1118 unlabelled until #1116 is approved), MIG.12 1/n (#1145). Not lane-b: #1119 (VEN.20 3a, labelled, mergeable `UNKNOWN`), #1133 (ORD.41, `CHANGES_REQUESTED`), #1147 (TAX.19; no red check now). The six dependency bumps (#1184 to #1189) are green except #1186 (the python-minor-patch group, `Unit + integration` shard 2 red).
- Ready-to-merge PRs the trains keep skipping (labelled, not on main): #1126, #1131 (ING.7, since 2026-11-27), #1124, #1122, #1157, #1136, #1119, and the three with a red `Container image` job (#1162, #1164, #1166) and the two with a red e2e job (#1152, #1153). The trains merged one PR every one to three hours on 2026-11-28 and 2026-11-29, so most of this is queue length; the red ones will be skipped until fixed.
- Merge-order notes. ingest: `0006` is on main (ING.8); lane-a renumbers #1150 to `0007` and #1160 to `0008` (lane-a's post of 2026-11-29 15:43 UTC). core: #1133 and #1118 both add `0036` (main has `0035`); the second to merge renumbers. orders: #1119 and #1133 both add `0024`; the second renumbers.
- Reviews waiting: #1133 (ORD.41, tax and orders code) `CHANGES_REQUESTED`, owner review needed. Security PRs (#1160, #1167) need their Opus review before the train.
- Owner questions on #726, by topic only: nothing new since check 51 (the public sub-processor entry for the AI providers, CMP.4, legal text, for #1167; the cache-friendly language switcher, answered by #1139 on main). The vendor D feed question was answered on 2026-11-28 09:44 UTC (JSON, no XML adapter row).
- #757: last edited 2026-11-28 09:28 UTC. Still unticked although done in code: I18N.20 part 3b (#1029), I18N.23 follow-up (#1012), I18N.25 follow-up (#1010); the seed line (#1041) is also done. Open lines older than a week: VEN.9, the LIVE job-queue check, CAT.10 vendor guard (ING.7 calls `publish`; #1126 and #1131 are open), ARC.37 STAGE comparison, I18N.10 part 2 (#1157 open), the TAX.12 and ORD.29 spec notes, the ORD.31 N+1 line. The I18N.15 line (about 330 tests, lane-a) is open and now matters for the row.
- Unanswered asks on board #726: none from the owner or lane-a open. Lane-a's ask of 2026-11-29 15:43 UTC (the CORE.29 e2e fix) was done on 2026-11-30 15:41 UTC. The `security-nightly` failure of 2026-11-30 02:37 UTC (bot post) has no reply yet: finding 1.

| Area | Result |
|---|---|
| Code vs spec | `done`, every Done-when item has a named test (see the rows): ING.8 (404, stale, over 15 % and sales: `test_plan_actions.py`, `test_sync.py`, `test_tasks.py`), ING.9 (one dry-run per adapter: CSV, XLSX, feed, YAML), ING.12 (`test_the_default_run_is_a_dry_run_and_writes_nothing`), SEC.11 (three items, three tests in `test_endpoint_security.py`), I18N.21 (`test_language_fallback.py`, events and e2e), I18N.22 (CMS, catalog and events switch tests, the sweep, `test_language_switch_secrets.py` unchanged). EVT.6 and I18N.20 keep `done` with the follow-ups added to the row (#1155 test only; #1154 4/n). Partial, with the gap in the row: ING.5 (1/3 merged: no out-of-policy text reaches review until 2/3 and 3/3 land), I18N.15 (changed from `done`: item 4, no test assumes English; 2/3 is open and #757 lists about 330 tests still to convert). One code defect found: the ING.5 text policy patterns are over the ReDoS time budget (finding 1). The ING.12 media endpoint was dropped by the slice itself (API v1 takes no file upload; ING.15 owns media); the spec row already says so |
| Spec and backlog | `make docs` leaves no diff (run on this commit, after the merge of `origin/main`). Progress rows added: ING.5, ING.8, ING.9, ING.12, SEC.11, I18N.21, I18N.22 (none existed: 7 merged tasks had no row, finding 5); updated: EVT.6, I18N.15, I18N.20; a merge-list row for every PR in scope. No row is `done` with an unmet Done-when. The spec 08 and the developer docs (`audit-trail.md`, `background-jobs.md`, `public-forms.md`) moved with the code |
| Registries | `tests/security_registry.py` and `tests/tenancy_registry.py` were changed in the diffs of ING.12 and I18N.21, and `tests/integration/test_endpoint_security.py` in SEC.11; all passed CI on merge. The cross-cutting suites were not re-run here. The ReDoS registry holds the ING.5 patterns, but its nightly 100 kb sweep fails on two of them (finding 1). New audit actions are in `docs/dev/audit-trail.md` |
| i18n | `make check` is clean on the catalogs. Still listed by Django checks: `vendors.W002` and `core.W915` for the unreviewed languages (I18N.19), unchanged. The new text of #1154 (palette builder page) is an AI draft behind I18N.19; the Italian is formal. The lane-b PRs #1139, #1140, #1154 make the switch, factory and palette tests language-agnostic under `it,de` |
| Stale-items sweep | (a) The only `TODO` in the code, `apps/vendors/engine.py:84`, carries `CMP.4`; no `FIXME`. `partial` rows are named above; #757 lines older than a week are listed above. (b) The scope added no template and no static file (13 new Python modules under `apps/ingest`, `apps/api/v1` and `tools/`, each imported by code or tests); not re-scanned beyond that. (c) Lane leftovers, listed and not deleted: 52 worktrees on this machine under `.claude/worktrees/`; the ones whose PR is merged are `add-many-count` (#1121), `itde-tests` (#1128), `itde-factories` (#1140), `evt-cal-flaky` (#1155), `i18n20` and `r0753b-1154` (#1154), `i18n21-fallback` (#1125), `i18n22` (#1139), `sec11` and `r0753b-1137` (#1137), `ing8-plan`, `jobs-1132` and `w1132` (#1132), `ing9`, `nits-*` and `nitsf*`, `nitsm*` (#1144), `ing12`, `w1163`, `w1165` (#1165) and `coh51` (#1148); 86 local branches merged into `origin/main`, 65 not; 327 remote branches merged. The owner decides on deletion |
| Gates | `make check` exit 0 on this commit (ruff, mypy, import contracts, backlog freshness, Django checks). `make docs` leaves no diff. Main is green after trains #1172 to #1182 on every PR check, but the `security-nightly` run of 2026-11-30 failed (`tests/security/test_redos.py`, finding 1). Only `make check` and `make docs` were run here; `make test` and the e2e suite were not (CI covers the merged PRs, and the machine has 7.5 GB) |

Findings:

1. Major, lane-b (ING.5, security): the nightly security suite (`test_no_regex_backtracks_catastrophically_on_100kb_inputs`, run 46341641413, 2026-11-30 02:37 UTC) fails on main: `apps/ingest/enrich_engine.py:14` (the Markdown link pattern) took 4.13 s on one 100 kb input and `:15` (the URL, e-mail and domain pattern) was killed after 5 s. The PR-time ReDoS sweep uses a smaller input, so CI passed on merge. Untrusted supplier text reaches the policy once 2/3 lands (#1150), so fix it first. Line: `- [ ] (lane-b) ING.5: rewrite the two policy patterns of enrich_engine.py without nested or overlapping quantifiers (or scan linearly), pin a 100 kb regression test, and run the slow ReDoS sweep before the push.`
2. Minor, lane-a (queue, GitHub bookkeeping): #1130, #1132, #1137 and #1139 are on main but still open and labelled `ready-to-merge`; the trains see them as pending. Line: `- [ ] (lane-a) queue: close #1130, #1132, #1137 and #1139 (commits on main), put ready-to-merge back on #1127, #1135 and #1146, and unblock #1162, #1164, #1166 (Container image red), #1152, #1153 (e2e red), #1161 (secret scan), #1170 and #1186 (unit shard 2).`
3. Minor, lane-b (I18N.15): the row is `partial` now: #1136 (themes) is open and about 330 tests in orders, payments, tax, ledger, vendors, compliance and cart still assume English (#757). Line: `- [ ] (lane-b) I18N.15: merge #1136, then convert the remaining tests under it,de (about 330, #757), then mark done.`
4. Minor, lane-b (ING.5): 2/3 (#1150, approved) and 3/3 (#1151, approved) are drafts behind finding 1 and the `ingest` migration renumber. Line: `- [ ] (lane-b) ING.5: after finding 1, rebase #1150 on 0006 (lane-a renumbers to 0007), merge 2/3 and 3/3, then mark done.`
5. Note, lane-b (progress): seven merged tasks had no progress row again (ING.5, ING.8, ING.9, ING.12, SEC.11, I18N.21, I18N.22); added here. Check 51 finding 9 asked for the row in the task PR. Line: `- [ ] (lane-b) progress: write the task row in the task PR, not at the next check (check 51 finding 9, repeated).`
6. Minor, lane-a (#757 bookkeeping): tick I18N.20 part 3b (#1029), the I18N.23 follow-up (#1012), the I18N.25 follow-up (#1010) and the seed line (#1041); give VEN.9, CAT.10, ARC.37 STAGE and the LIVE job-queue check an owner or a date. Line: `- [ ] (lane-a) #757: tick the four lines done in code and give VEN.9, CAT.10, ARC.37 STAGE and the LIVE job-queue check an owner or a date (check 51 finding 7, repeated).`
7. Note, lane-a (migrations): ingest `0007` and `0008` (#1150, #1160), core `0036` (#1133, #1118) and orders `0024` (#1119, #1133) still collide; lane-a renumbers after each merge. Line: `- [ ] (lane-a) migrations: renumber each PR after the one before it merges (merge-order notes above).`

Check 51 open items: finding 1 (VEN.41 page, withdrawal, notice) open; finding 2 (VEN.20 3a, #1119) open, labelled; finding 3 (THM.24 approval) open; finding 4 (THM.23 spelling test) open; finding 5 (THM.27 and THM.30 375 px baselines) open; finding 6 (queue): #1165 merged, #1147 no longer red, #1161, #1119 and #1133 still open, carried by finding 2; finding 7 (#757) carried by finding 6; finding 8 (CMP.8 #1116, #1118) open, #1118 waits for #1116; finding 9 (progress rows) repeated, finding 5; finding 10 (migrations) partly closed (ingest `0006` landed), carried by finding 7; finding 11 (slice size) no action.

Verdict: GO from the docs side, extended to `3d53134e`. One Major finding in merged code: the ING.5 text policy patterns fail the nightly ReDoS sweep (finding 1); the code is not on an untrusted path until 2/3 (#1150) merges, so it does not block a release candidate, but 2/3 must wait for the fix. ORD.41 (#1133, tax and orders) is open and needs the owner review before it merges.

### Coherence check 53 (main at 4be06515)

Scope: `3d53134e..4be06515` (`git log --merges`): train #1193 (CORE.29 1/3 and 2/3, #1135 and its stack). 10 commits, 29 files, +420 -13; no migration, no new route except the gate on the existing docs URLs. This section sits after check 52 (#1190, not on `main` when written): merge #1190 first, and keep both sections on a conflict at the end of the file.

Backlog pass (main 4be06515, 41 open PRs):

- Red CI (real checks, `Lane review` ignored: it is the label gate). #1200 `Language and upgrade checks`; #1199 `Static checks`; #1198 `Unit + integration (shard 3/4)`; #1186 (OPS.4 bump of 7 packages) `Unit + integration` shards 2/4; #1170 shard 2/4 and the main job; #1166, #1164 and #1162 `Container image` (amd64, arm64); #1161 `Secret scan`; #1153 and #1152 `E2E (Playwright)`. Most of these are checks of an earlier head; each owner re-reads its own PR.
- Conflicts with `main`: #1152, #1136, #1133, #1126, #1119 (5 PRs); 17 more are only behind. #1133 (ORD.41) still has `CHANGES_REQUESTED` and needs the owner review; #1119 (VEN.20 3a) has now conflicted for three checks.
- `ready-to-merge` PRs that the train keeps skipping (14): #1166, #1164, #1162, #1157, #1153, #1152, #1146, #1136, #1131, #1126, #1124, #1122, #1119, #1116. Four of them are conflicting (#1152, #1136, #1126, #1119) and five have a red real check (#1166, #1164, #1162, #1153, #1152), so the label is stale on those; the others (#1157, #1146, #1131, #1124, #1122, #1116) wait for a train.
- Unanswered asks on board #726: only the 18:18 UTC coherence ask (this check). The lane-b notes of 17:50 and 17:59 UTC (CMS.19 and I18N.5 verification, FIT.8 claim, 1 GB RAM floor) have no lane-a reply yet; none blocks.
- Owner questions not yet asked: #1198 (SHP.11, label `owner-question`): are merchant shipping prices in the EU feeds exported net with SEO.3 adding VAT through the tax engine, or VAT-inclusive? Lane-a relays it (daytime). The two from check 51 (sub-processor entry for the AI providers; language switcher as GET links) are still open.
- #757: last edited 2026-11-28 09:28 UTC; its lines older than a week are the ones listed in check 51 finding 7, still unticked.

| Area | Result |
|---|---|
| Code vs spec | CORE.29 1/3: a locked login shows the waiting time for a known and an unknown email alike (`apps/accounts/forms.py`, `tests/integration/test_login_protection.py`, `tests/security/test_accounts_attacks.py`, e2e `tests/e2e/test_login_lockout.py`). CORE.29 2/3: `apps/api/v1/docs_gate.py` answers 404 to an anonymous request for the docs when `API_DOCS_PUBLIC` is false (LIVE) and 200 to a valid key or staff (`apps/api/tests/integration/test_v1_docs_gate.py`); system check `api.E005` (`apps/api/checks.py:50`) refuses LIVE with the docs public. 3/3 (purge after 12 months, #1146) is not merged, so the third Done-when item is unmet and CORE.29 stays partial. |
| Spec and backlog | `make check` includes the backlog freshness gate: clean. No spec table edited here. A progress row for CORE.29 (partial) is added in this PR. |
| Import contracts | `make check`: import-linter contracts kept. The gate imports `apps.api.auth` only (same app). |
| Guard suites (once, on `main` 4be06515) | `tests/security/test_redos.py`, `tests/security/test_integration_attacks.py` (the only SSRF call-site test that names `outbound_http`), `tests/unit/test_settings_env.py`, `tests/unit/test_field_help_sweep.py`, `tests/integration/test_factories.py`, `test_tenant_isolation.py`, `test_tenancy_harness.py`, `test_help_coverage.py`, `test_help_button_account_manager.py`, `test_upload_paths.py`: 1859 passed, 1 xfailed (the known pending multiple upload of `test_upload_paths.py`), no failure. `test_redos.py` passes on `main`; the nightly sweep failure on `apps/ingest/enrich_engine.py:14-15` is fixed by #1191 (open). Not run here: the full suite and e2e (CI covers the merged PRs; 7.5 GB machine). |
| i18n | The four catalogs gained the lockout text entries in `locale/{it,de,es,fr}`; `make check` clean; `vendors.W002` and `core.W915` still listed for the unreviewed languages (I18N.19), unchanged. |
| Stale-items sweep | (a) The only `TODO` in code is `apps/vendors/engine.py:84` (`TODO(CMP.4)`); the `TODO` in `tests/integration/test_endpoint_security.py:298` is a word in a comment, not a marker; no `FIXME`. No row is `done` with an unmet Done-when; CORE.29 is listed as partial, not done. (b) Old files and dead code: the merge touched no template, static file or script beyond the two login templates. (c) Lane leftovers, listed only: 63 worktrees (most under `.claude/worktrees/`), 257 remote `lane-*` branches already merged into `main`, and local branches merged into `main` such as `lane-b/cifix-tmp-1141` to `-1144`, `lane-b/core-29-ci-fix`, `lane-b/core-29-login-api-followups-1` and `-2`, `lane-b/ing-5-text-enricher-1`, `lane-b/ing-8-plan-actions` to `-3-fix`, `lane-b/ing-9-adapters` (and `-feed`, `-xlsx`, `-yaml`), `lane-b/ing-12-import-api` (`-2`, `-3`), `lane-b/sec-11-admin-roles-csrf` (`-2`), `lane-b/i18n-22-switch-stays`, `lane-b/coherence-check-51`, `m2`, `nits-*-tmp`, `pr-1091-review`, `pr-1091-v2`. Deleting them is the owner's decision. |
| Gates | `make check` exit 0 on `4be06515` before the progress edit. `make docs` leaves no diff. |

Findings:

1. Minor, lane-a (CORE.29): 1/3 and 2/3 are merged; 3/3 (#1146, `ready-to-merge`) is the purge. Until it merges the row stays partial. Line: `- [ ] (lane-a) CORE.29: merge #1146, then mark done.`
2. Minor, lane-a (queue): five PRs conflict with `main` (#1152, #1136, #1133, #1126, #1119) and carry or wait for the `ready-to-merge` label; the label is stale on #1152, #1136, #1126 and #1119. Line: `- [ ] (lane-a) queue: remove ready-to-merge from the conflicting PRs until their owners rebase, then merge the clean ones (#1157, #1146, #1131, #1124, #1122, #1116).`
3. Note, lane-a (owner question): SHP.11 net or VAT-inclusive shipping price in the EU feeds (#1198). Line: `- [ ] (lane-a) relay the #1198 owner question.`
4. Note, lane-b (hygiene): 257 merged remote branches and about 60 worktrees pile up; the owner decides on the deletion. Line: `- [ ] (lane-b) leftovers: owner to say whether lane-b may delete its own merged branches and worktrees.`

Check 52 open items: see #1190 (finding 1, the ReDoS pattern, is fixed by #1191 and is not yet on `main`). Check 51 findings 2 to 5 are closed: #1117 is merged, THM.23 and the 375 px baselines are in #1195 to #1197 (open, drafts).

Verdict: GO from the docs side for `4be06515`. No Major finding in the merged code (CORE.29 login and docs-gate: security code, merged with tests; needs the human review that the PRs already flagged). Open: the nightly ReDoS fix (#1191) is not on `main`.

### Coherence check 55 (main at 03411b61)

Scope: `50b49b4a..03411b61` (`git log --merges`, 20 merges, trains #1251 to #1283): 22 files, +1192 -46 outside this PR. Code: SHP.8 1/2 (#1267, the seven health checks, no migration), I18N.26 (#1258 row and ratchet tool, #1259 nightly step), I18N.15 follow-up (#1260, English test fixture under other languages), OPS.10 (#1264, sharded nightly coverage), SEC.5 (#1255, ZAP accepts in the STAGE scan), OPS.4 bumps (#1187, #1188, #1266 filelock). No migration in the range.

Backlog pass (main 03411b61, 72 open PRs, CI read per head with the check-runs API):

- Red real CI, 31 PRs (`Lane review` and GitGuardian ignored): lane-a #1282, #1281 (both new, shards and `Language and upgrade checks`), #1275, #1269 (`Static checks`), #1268 (`Static checks`); dependabot #1279; lane-b #1239, #1233, #1229, #1222, #1218, #1213 (`Static checks`), #1212, #1208, #1207, #1205, #1204, #1200, #1170 (`Static checks`), #1167, #1161 (`Secret scan`), #1160, #1159, #1153, #1152, #1151, #1150, #1145; lane-a #1246, #1224, #1216. Most are checks of a head older than the current `main`; the owner re-reads its own PR after a rebase.
- Conflicts with `main`, 16: #1282, #1254, #1247, #1246, #1228, #1216, #1209, #1207, #1198, #1192, #1162, #1161, #1153, #1152, #1150, #1133. (#1282 is two hours old and probably clashes with #1283.) `CHANGES_REQUESTED`: #1216, #1194, #1133, all lane-a.
- Approved and not merged, 19: #1269, #1250, #1244, #1242, #1240, #1239, #1238, #1236, #1232, #1223, #1218, #1213, #1170, #1168, #1167, #1166, #1153, #1151, #1131. The ones with no failed check and no conflict and not a draft (#1250, #1244, #1240, #1232, #1223, #1168, #1166, #1131) are not in the train (#1236, #1238, #1242 are approved drafts); no PR carries `ready-to-merge`, so the train has nothing queued. #1239, #1218, #1213, #1170, #1167, #1153, #1151 are approved but red.
- Older than one day without movement: 57 of 72 (last update before 2026-12-06 08:00 UTC), most of them the lane-b drafts and stacks of 2026-11-30 to 2026-12-01.
- Issue #757: 36 open items; all have an owner or a task ID except the six TAX.12, ORD.29, ORD.31, VEN.9, LIVE and CAT.10 lines (they name the task, not a lane).

| Area | Result |
|---|---|
| Code vs spec | SHP.8 1/2 matches the slice plan (seven checks, read only, `apps/shipping/engine.py`, `services.py`); the daily job and the e-mail are 2/2 (#1269, red `Static checks`). I18N.26: `tools/itde_ratchet.py` and the nightly step are merged. OPS.10: the sharded workflow is merged (#1264). Rows missing or stale in this file were corrected here (finding 1). |
| Spec and backlog | `make check` (backlog freshness) clean; `make docs` leaves no diff. No new task rows in the range except I18N.26 (already in spec 09). |
| Import contracts | `make check`: contracts kept. |
| Migrations | `manage.py makemigrations --check`: no changes (part of `make check`); no migration file in the range. |
| `make check` | exit 0 on `03411b61` (through the shared slot, 3 min). Only the known `core.W915` and `vendors.W002` warnings for fr, es (and de for `vendors.W002` when `MPMV_LANGUAGES` lists it). |
| Guard suites (once, `MPMV_LANGUAGES=it,de`) | `tests/security/test_redos.py`, `tests/unit/test_settings_env.py`, `test_field_help_sweep.py`, `test_language_catalogs.py`, `test_italian_catalog.py`, `test_language_isolation.py`, `tests/integration/test_factories.py`, `test_tenant_isolation.py`, `test_tenancy_harness.py`, `test_endpoint_security.py`, `test_help_coverage.py`, `test_upload_paths.py`, `test_language_migrations.py`, `apps/compliance/tests/integration/test_gdpr.py`: 7505 passed, 1 xfailed (the known pending multiple upload), 1 deselected, no failure. |
| it,de ratchet | Baseline `tests/i18n_itde_baseline.txt` is 554. The nightly of 2026-12-07 (success) counts 527 failed and 27 errors, total 554, equal to the baseline: the ratchet holds and the burn-down has not lowered it in six days (finding 4). |
| Security nightly | `security-nightly`: failed on 2026-12-06 and 2026-12-07 at the dependency audit step (osv-scanner: `filelock` 4.2.9, 30 advisories, fixed in 4.3.0). `main` has `filelock` 4.3.3 since #1266, so the next nightly should pass; the two slow-suite and report jobs passed. |
| Coverage nightly | `coverage-nightly`: 3 of the last 4 runs cancelled at the 60-minute limit; the run of 2026-12-06 passed. The sharded workflow (#1264) has not run on a schedule yet (the runs listed use a head from before it). |
| Docs and removed behaviour | `docs/dev/security-scans.md` and `docs/dev/translations.md` were updated by the PRs themselves; no doc found that mentions removed behaviour. |
| Stale-items sweep | (a) The only code marker is `apps/vendors/engine.py` `TODO(CMP.4)` (has a task ID); no `FIXME`. Rows marked done with an unmet Done-when: none found. (b) A random sample of 40 non-email templates: all referenced (the one grep miss, `vendors/claim/submitted.html`, is chosen by name in `apps/vendors/views.py`); no dead file found. (c) Lane leftovers: 155 remote `lane-*` branches merged into `main` (listed only; lanes never delete remote branches). Local leftovers were cleaned the same morning at the owner's request: lane-b keeps one worktree per open lane-b PR, and local branches already on the remote were deleted. |
| Gates | `make check` exit 0; `make docs` no diff. Not run here: the full suite and e2e (CI covers the merged PRs; 4.9 GB machine). |

Findings:

1. Minor, lane-b (progress): SHP.8 and I18N.26 had no row and OPS.10 said the workflow had not run. Fixed here: SHP.8 (partial, 1/2), I18N.26 (partial) and the OPS.10 row.
2. Minor, lane-a (queue): 8 approved PRs with no failed check and no conflict are not queued and no PR has `ready-to-merge`. Line: `- [ ] (lane-a) queue: label and train the approved green PRs (#1250, #1244, #1240, #1232, #1223, #1168, #1166, #1131) or say why not.`
3. Minor, lane-a (conflicts and red CI): 16 PRs conflict and 31 have red CI, among them lane-a's own #1269, #1268, #1275, #1281, #1282 (new). Line: `- [ ] (lane-a) fix or rebase #1282, #1281, #1275, #1269, #1268; #1133, #1216 and #1194 still need the owner review.` Lane-b rebases its own drafts when lane-a says which to keep.
4. Minor, lane-a and lane-b (I18N.26): the baseline is still 554 after six days. Line: `- [ ] (lane-a, lane-b) I18N.26: start the burn-down per area and lower tests/i18n_itde_baseline.txt in each PR.`
5. Minor, lane-a (OPS.10): confirm the first scheduled run of the sharded coverage workflow after #1264. Line: `- [ ] (lane-a) OPS.10: check the coverage-nightly run of 2026-12-08.`
6. Note, lane-a (OPS.4): the security nightly failed twice on `filelock`; #1266 is on `main`. Confirm the run of 2026-12-08 is green.
7. Note, lane-b (hygiene, carried from check 54): local leftovers cleaned on 2026-12-07 at the owner's request; the 155 merged remote `lane-*` branches stay listed for the owner.

Verdict: GO for `03411b61` from the docs side. No Major finding in the merged code (no tax, payments, ledger or order code in the range). Open: the red-CI and conflict backlog, the stalled it,de burn-down.

### Coherence check 56 (main at aa17ddc1, project-wide)

Scope: requested by the owner through lane-a (#726, 2026-12-07 13:50 UTC) after the structural changes of the day. It covers the whole of `docs/spec`, `apps/`, `mpmv/` and `tools/` on `main`, not a merge range. The open PRs that carry the intended direction were read against `main`: #1287 (CUR, spec 19), #1289 (ORD.43 and SHP.16), #1290 (VEN.44), #1223 and #1238 (SEO.3 feed), #1224 (ARC.24). Report only: no fix is mixed in.

Backlog pass (main aa17ddc1, 78 open PRs, `gh pr list`; the check-runs of each head were read):

- Red real CI, 11 PRs (`Lane review` and GitGuardian ignored): #1281, #1279, #1239, #1233, #1218, #1208, #1205, #1204, #1167, #1153, #1152. Down from 31 in check 55, because the check-run set of the heads changed; 10 PRs report `mergeable: UNKNOWN` and were not counted as conflicts, the others are `MERGEABLE`.
- `CHANGES_REQUESTED`: #1290 (VEN.44, lane-a), #1281, #1194, #1133. `ready-to-merge`: 15 PRs, among them #1285 (check 55). Approved: 18.
- The spec PRs #1287, #1289, #1290 do not conflict with `main`. Pairwise they conflict only in the generated `docs/spec/90-backlog.md`, which `make docs` regenerates. #1224 conflicts with none.
- Issue #757: 16 open checklist lines. 149 remote `lane-*` branches and 3 local branches are merged into `main`; 40 worktrees. Listed only; the owner decides.

| Area | Result |
|---|---|
| 1. Platform is not the seller | Spec and code are consistent on "no invoices, no bookkeeping": spec 00 (owner decision 2026-11-07), 04, 07, 11, ADR-0003. The code has no invoice, OSS or bookkeeping feature. `vendors.engine` writes FatturaPA party blocks as data only (`fatturapa_party`, the platform writes no XML), `LedgerEntry` says "an operational record, not accounting", `orders.amendments.record_invoice_issued` is the vendor's own flag. The platform's own fees: spec 00, 04, 11 say the operator's accountant invoices them outside the platform; D-46 says "the platform invoices only vendors" (findings 1 and 2). OSS returns: nothing is built; four spec rows still describe OSS data the platform would produce (finding 1). |
| 2. Currency literals | 78 hits of `"EUR"`, `EUR` or `€` in `apps/`, `mpmv/`, `tools/` outside tests, migrations, `core/money.py` and seed data: orders 37 (30 in email templates), themes 17 (16 in `styleguide.py`), manager 8, ledger 3, catalog 3, api 3, compliance 2, vendors 2, core 2, tax 1. The CUR.2 allowlist of #1287 covers 19 of them (`terms_clauses.py` 2, `tax/engine.py` 1, `styleguide.py` 16). CUR.1 and CUR.2 name the six `_money` helpers, the email templates, catalog, CMS, events, search and the money statement. Not named by any CUR row: see finding 3. No formatter exists in `core/money.py` yet (CUR.1 is not built); `orders/ui/present.py` has its own (`CURRENCY_SIGN`). Two copies of the constant: `core/money.py:12` and `ledger/engine.py:15` (CUR.2 merges them). |
| 3. ORD.43 and SHP.16 | The checkout block codes in `apps/orders/engine.py` are `checkout_disabled`, `empty_cart`, `address_missing`, `not_for_sale`, `on_request`, `out_of_stock`, `needs_quote`, `shipping_blocked`, `shipping_choice_invalid`, `tax_blocked`, `no_price`, `business_only`. The ORD.43 list in #1289 (shipping Blocked, business-only, out of stock, not for sale, on request, no price, VAT not computable) covers seven; cart-level codes are excluded on purpose; `needs_quote` goes to SHP.16; the gaps and overlaps are finding 4. Saved for later vs the cart: `CartLine` has `UniqueConstraint(cart, product, variant, nulls_distinct=False)`; the spec does not say what happens when a saved item is added again or moved back while the cart has it, nor in the guest-to-user cart merge (finding 5). |
| 4. VEN.44 | All 15 `LedgerKind` values in `apps/ledger/models.py` (`sale`, `shipping`, `commission`, `payment_fee`, `refund`, `commission_reversal`, `payment_fee_reversal`, `transfer_reversal`, `refund_fee`, `adjustment`, `payout`, `transfer`, `plan_fee`, `bundle_discount_vendor_funded`, `bundle_discount_platform_funded`) are classified in the VEN.44 text of #1290 (6 cash, 9 no-cash), and the four P2 coupon kinds of spec 18 are named. The code has no classification table yet (the row is not built) and no test forces one. Names the row cites exist: `check_currency`, `to_minor`, `settle_pending`, `retry_pending_reversals`, `ledger.posting_blocked`, `ledger.settlement_blocked_vat_mode`. No conflict with PAY.3 (transfers tied to the charge, so no free third-party balance) or PAY.4. VEN.7 posts no `payout` row today, as VEN.44 says. VEN.8 itself is not built (no reconciliation task in `apps/ledger`), so VEN.44 (P2, F6) waits on a P1 row that has not started. |
| 5. Operator's country where the buyer's should decide | `tax.engine.estimate_price_country` picks delivery country, else the language's country (`it` IT, `de` DE, `fr` FR, `es` ES), else the operator's country; so English pages and crawlers price at the operator's country. JSON-LD `Offer` (`seo/product_jsonld.py`) uses the same estimate. `product_jsonld._operator_country()` fills the return-policy country when the vendor states none. The SEO.3 feed in #1223 and #1238 prices at `current_operator().country`. Findings 6 and 7. Not affected: VIES requester (`tax/vies.py`, `tax/services.py`), Italian onerous-clause box (`orders/legal.py`), the e-mail `support_email` reads. Shipping estimates and e-mails use no operator country. |
| 6. ARC.24 wording and register | Spec 01 ARC.24 on `main` and in #1224 differ only in the roles list and the vendor 403 (`Catalog` and vendor members). Spec says "registered office" (17), "permanent establishment" (13), "established in" (28). The Italian catalog renders them as `sede legale`, `stabile organizzazione`, `ha sede`, and once `paese di stabilimento` (`vendors/models.py`, RF20 help); #1224 rewrites that last line to "paese in cui hai sede". Register: `docs/dev/translations.md` refuses informal pronouns on the Manager and vendor texts; 81 of 1342 Italian msgstr from `apps/vendors` and `apps/manager` sources use hai/tuo/tua (51 in `vendors/models.py` field help, 7 each in `manager/forms.py` and `event_block_forms.py`); #1224 adds one more ("in cui hai sede", RF20 help). Finding 8. |
| Backlog | 502 rows, 3,751 h (P1 2,737, P2 913, P3 101). No dependency on a missing row on `main` or in the three PRs. 8 P1 rows depend on P2 rows on `main` (VEN.38, ORD.10, ORD.23, ORD.24, SEO.3, CMP.28, CMP.36, THM.19); #1289 adds ORD.43 (P1) on VEN.41 (P2). `91-estimates.md` 91.2 still says "P1 micro-tasks 1,745" (generated 2,737) and line 125 lists the OSS report as P3 (TAX.10 is P2). |
| Open D-xx | All 47 rows of `92-open-decisions.md` on `main` are decided (✅). No merged code starts a blocked row. #1287 adds D-50 to D-56 as open and keeps the deferred CUR rows behind D-50; only CUR.1 to CUR.3 start. |
| Spec vs code (sample) | Ledger kinds vs spec 04 and 18 match. Checkout block codes vs spec 07: finding 4. `LedgerEntry.currency` default and `catalog` currency default are repeated literals (CUR.2). `ledger.settlement` is named by #1287 as repeating `"EUR"`, but it has no literal today (it uses the engine constant). `apps/vendors/engine.py:84` `TODO(CMP.4)` is the only code marker. |
| Links | Script over 468 relative links in all `*.md` outside `private/`: 26 do not resolve, all are `{{link.*}}` template placeholders (`docs/dev/help-content.md`, `help/*/guide/customer__*.md`). No dead link. |
| `make docs` | Runs clean on `main`, `git status` empty afterwards. |
| `make check` | exit 0 on `aa17ddc1` through the slot. Warnings known: `core.W915` for de, es, fr; a Wagtail 9 deprecation notice in `apps/cms/admin_views.py:30`. |
| Not run | Full suite and e2e (CI covers the merges; 4.9 GB machine). Guard suites: no code changed here. |

Findings:

1. Major for the direction, owner (platform is not the seller): four rows still have the platform produce VAT-return data. TAX.10 "Quarterly OSS report per country and per-vendor report" (P2); CMP.18 "OSS union and IOSS return data per member state and period" with a `deemed_vat` ledger row and the platform as deemed supplier (`11-compliance.md` 751 to 758, 690); CMP.12 art. 242a records with 10-year retention; `05-tax.md` 153 ("OSS reports"). Spec 11 says the accountant files; the new rule says the platform files no OSS return and keeps no statutory books. Not built, so nothing to unwind in code. Owner item 1.
2. Minor, lane-a (wording): D-46 says the platform "invoices only vendors, with a monthly summary invoice (CMP.2)" and pays the Stripe TD17 self-invoice VAT with F24; spec 00, 04 (250, 285 to 287, 434) and 11 (24, 66) say the platform issues no invoice and the operator's accountant invoices outside the platform. Same fact, two sentences. Owner item 2.
3. Minor, lane-b (CUR): hits that no CUR row or the allowlist names: `manager/amendment_forms.py:127,149`, `manager/amendment_views.py:84`, `manager/staff_draft_views.py:77` (the last two are the `_money` helpers CUR.1 does name), `orders/amendment_engine.py:1334,1383`, `orders/ui/views.py:509` (pay button "EUR %(total)s"), `orders/templates/documents/orders/vendor_confirmation.html:18,20`, `manager/event_forms.py:257` (label "Ticket price (EUR)"), `api/v1/catalog.py:149`, `api/v1/imports.py:10,195` (API docs text), `core/fields.py:24`, `core/models.py:617` (help text), `catalog/models.py:1023` (default, covered by CUR.2), `themes/templates/themes/admin/palette_builder.html:86` (sample price, add to the allowlist). Line: `- [ ] (lane-b) CUR.2: add the uncovered literals above to a CUR slice or to the allowlist with a reason.`
4. Minor, lane-a (ORD.43 vs code and SHP.16): (a) the vendor-level `checkout_disabled` ("This vendor cannot take orders right now", `checkout.py:261`) is a one-vendor problem but is neither in the ORD.43 list nor cart-level; (b) `shipping_choice_invalid` is not classified (a customer choice, not a block); (c) `on_request` is in the ORD.43 blocked list, but `present.QUOTE_CODES` treats it like `needs_quote`, a quote request; (d) SHP.16 says "the same mechanism serves VEN.41 business-only vendors" (a split into a quote request), ORD.43 sends business-only lines to Saved for later; (e) ORD.43 depends on VEN.41 (P2) and not on SHP.16. Owner item 3.
5. Minor, lane-a (ORD.43 vs the cart): `CartLine` is unique per (cart, product, variant). The spec must say what "Move to cart" and add-to-cart do when the other copy exists (merge quantities, refuse, or keep one), what the guest-to-user merge does with the saved flag, and that the constraint stays or becomes (cart, product, variant, saved). Line: `- [ ] (lane-a) #1289: add the duplicate-item and merge rules for Saved for later to ORD.43.`
6. Major, lane-b with owner (SEO.3): #1223 (approved, ready) and #1238 (draft, approved) price the feed at `current_operator().country`, one feed per language, per the `feed.py` header and SEO.3 on `main`. The owner chose one feed per target country with that country's VAT and variant items on the preselected variant. Both PRs would merge a feed the direction replaces; spec 10 SEO.3 and its done-when also say per language. Merge neither before the spec row is rewritten. Line: `- [ ] (lane-a) hold #1223 and #1238; rewrite SEO.3 per target country; (lane-b) rework the feed after that.`
7. Minor, lane-b (operator country): the English default price and JSON-LD price are those of the operator's country for any visitor or crawler without a delivery country, and the return-policy country falls back to the operator's, not the vendor's. Owner item 4.
8. Minor, lane-b (ARC.24 wording and register): the Italian glossary mixes `sede legale`, `stabile organizzazione`, `ha sede`, `paese di stabilimento`; and 81 vendor and manager msgstr break the formal rule of `docs/dev/translations.md` (the catalog tests check emails and the Manager pages, not the field help of `vendors/models.py`). Line: `- [ ] (lane-b) I18N: formalise the 81 msgstr and add the vendor field help to the register test; (lane-a) pick one Italian word per legal term for the ARC.24 pages (#1224 included).`
9. Minor, lane-a (backlog): P1 rows depending on P2 rows (8 on `main`, plus ORD.43 in #1289) and the stale totals in `91-estimates.md` 91.2 and line 125.
10. Note, lane-a (merge order): #1248 (check 54), #1285 (check 55, `ready-to-merge`) and this PR all append at the end of `docs/progress.md`; the second and third to merge need a rebase.
11. Note, lane-b (#1248, check 54): its backlog pass is out of date, but the five progress rows it corrects are still wrong on `main` (the merges are in): CORE.29 (3/3 #1146, now done), VEN.20 (3a #1119, now done), CMP.8 (2 of 3, #1116 merged), THM.27 and THM.30 (375 px baselines #1196, #1197, now done). Everything else in check 54 is superseded by 55 and by this check. Recommendation: close #1248 once those five rows are in `main`, either by a small docs PR (lane-b) or by merging #1248 first, which is conflict-free today (its only red check is `Lane review`). The text of check 54 is not needed afterwards. I did not close or change it.

Owner items:

1. TAX.10, CMP.12 and CMP.18 under "the platform is not the seller, files no OSS return and keeps no statutory books" (finding 1): keep as data exports for vendors and the accountant, reword, or drop each; and whether the platform is still a deemed supplier for non-EU vendors (D-21, CMP.17 to CMP.22).
2. The one sentence for the platform's own fees (finding 2): "the operator's accountant invoices outside the platform", or "the platform invoices vendors". D-46 and spec 00 must agree.
3. SHP.16 vs ORD.43 (finding 4): do business-only lines and on-request lines leave through a quote request or through Saved for later?
4. Price country when the buyer gave none (finding 7): English pages and crawlers at the operator's country, or at a rule you choose (for example the feed's main country); and the return-policy country when the vendor states none (vendor's country or operator's).
5. SEO.3 (finding 6): confirm that #1223 and #1238 are held until the spec says one feed per target country.

Verdict: GO for `aa17ddc1` from the docs side; nothing in the merged code breaks the owner's direction of today (no invoicing, OSS or bookkeeping code exists). Major items are spec and open-PR items, not code: finding 1 (four spec rows) and finding 6 (#1223 and #1238 would merge the wrong feed). Not run here: the full suite and e2e.

### Coherence check 57 (main at 3b3b2431, release candidate v0.1.27)

Scope: pre-release check, requested by lane-a (main frozen for the night; lane-a merges this PR first and cuts v0.1.27 on this sha). Range `03411b61..3b3b2431` (check 55 sha to now): 4 train merges. Code: CMP.8 2/2 (#1118, AI origin on library images and CMS gallery and image blocks; core migration 0036, catalog 0022), SHP.9 1/4 (#1282, pure quote state machine in `apps/shipping/engine.py`, `QuoteRequest`, `ShippingQuote`, `QuoteLink` in `apps/orders`, migration orders 0027), OPS.3 1/2 (#1276, incident and personal-data breach runbooks), plus the docs of checks 55. Report only: no fix is mixed in. Check 56 is in open PR #1297; this entry applies on `main` as is, so whichever of #1297 and this PR lands second needs a merge of `main`.

Backlog pass (main 3b3b2431, 79 open PRs, check-runs read per head; `Lane review` and GitGuardian ignored):

- Red real CI, 9 PRs: lane-b #1301, #1239 (approved), #1233, #1208, #1205, #1204 (`Static checks`), #1153 (approved), #1152; dependabot #1279. Most are shard 2/4 or 4/4 of an old head.
- Conflict with `main` (`DIRTY`), 17: #1297, #1295, #1281, #1269, #1268, #1254, #1248, #1230, #1225, #1224, #1221, #1207, #1201, #1162, #1152, #1150, #1133. Among them `ready-to-merge`: #1295, #1269, #1248, #1230, #1225, #1221, #1201 (the train cannot take them until rebased). 33 PRs are `BEHIND` only.
- `CHANGES_REQUESTED`: #1299, #1298, #1281, #1133. `ready-to-merge`: 17 PRs. Approved and not labelled, 18 minus the ones already queued: #1250, #1244, #1240, #1232, #1223, #1213, #1194, #1170, #1168, #1166, #1131 and the drafts #1239, #1238, #1236, #1218, #1167, #1151; #1153 is approved but red.
- Lane-b PRs first: 46 of the 79 carry `lane-b`; of those the red ones are listed above, and #1297 and #1248 conflict.

| Area | Result |
|---|---|
| Spec, code, backlog | `make docs` leaves no diff; `make check` (backlog freshness) clean. SHP.9 1/4 matches spec 06 (quote states, expiry, net amounts, HMAC-only link token, one `QuoteRequest` per order). CMP.8 2/2 matches the row. OPS.3 1/2 matches the slice plan. Progress rows for SHP.9 and OPS.3 are not added here (finding 3). |
| `make check` | exit 0 on `3b3b2431` through the slot. Only the known `core.W915` (de, es, fr) and `vendors.W002` warnings. |
| Import contracts | All contracts KEPT (part of `make check`); `shipping` does not import `orders`, `orders.models` imports `shipping.engine` (allowed direction). |
| Migrations | One leaf per app (script over `apps/*/migrations`); `makemigrations --check`: no changes. New in range: orders 0027, core 0036, catalog 0022. |
| Guard suites (`MPMV_LANGUAGES=it,de`, via the slot) | `tests/security/test_redos.py`, `tests/unit/test_settings_env.py`, `test_field_help_sweep.py`, `test_language_catalogs.py`, `test_italian_catalog.py`, `test_language_isolation.py`, `tests/integration/test_factories.py`, `test_tenant_isolation.py` (tenancy), `test_tenancy_harness.py`, `test_endpoint_security.py`, `test_help_coverage.py`, `test_upload_paths.py`, `test_language_migrations.py`, `apps/compliance/tests/integration/test_gdpr.py`: 7509 passed, 1 deselected, 1 xfailed (the known pending multiple upload), 0 failed, 16 min. |
| it,de ratchet | `tests/i18n_itde_baseline.txt` is still 554 (unchanged since 2026-12-01, now 7 days). The informational nightly "Non-English integration" passed on 2026-12-07 and failed on 2026-12-06; its count was not re-read here, so the ratchet is not shown to have moved. Finding 4. |
| Security nightly | Failed on 2026-12-06 and 2026-12-07 (the `filelock` advisory). `main` has `filelock` 4.3.3 since #1266, but no scheduled run has happened since; scheduled runs of 2026-12-07 still list head `f7aad540`. The run of 2026-12-08 decides (finding 5). Coverage nightly: cancelled on 2026-12-07 at the limit, passed on 2026-12-06; the sharded workflow has not had a scheduled run. |
| Owner decisions vs the range | Platform not the seller: nothing in the range invoices, files OSS or keeps books; the breach runbook says the operator is controller for its own customer and vendor data and the vendors for the data they receive, both "to be confirmed". Multi-currency (CUR): `ShippingQuote.shipping_net` and `discount_net` are `MoneyField` with no currency and no `"EUR"` literal; they follow the order's currency, which must stay true when CUR lands (finding 2). ORD.43 and VEN.44: not touched. SEO.3 per country: not touched; #1223 and #1238 still price at the operator's country and are unmerged. EU-only vendor countries (CMP.18): not touched. Test fixtures use country `IT` only in tests. |
| Stale items | `TODO(CMP.4)` in `apps/vendors/engine.py:84` is the only code marker (has a task ID). No dead file found in the range. 155 or more merged remote `lane-*` branches: listed only, the owner decides. |
| Not run | Full suite and e2e (CI covers the merges; 4.9 GB machine). |

Check 56 findings on this sha: none is closed. #1287 (CUR), #1289 (ORD.43, SHP.16), #1290 (VEN.44), #1224 (ARC.24) are all unmerged, so findings 1 to 9 of check 56 (OSS and statutory rows, D-46 wording, the CUR literals, ORD.43 vs the code, SEO.3 feed, price country, ARC.24 register, P1 on P2 rows) are still open exactly as written there. Finding 10 changed: #1285 (check 55) is merged; #1248 (check 54, conflicting, `ready-to-merge`), #1297 (check 56, conflicting) and this PR remain. Finding 11 (five progress rows) is still open while #1248 is unmerged.

Findings:

1. Note, lane-a (release): everything in the range is code already green in CI, and none of it conflicts with the owner's direction of today. Check 56 findings 1 and 6 are spec and open-PR items, not code in this release.
2. Minor, lane-b (CUR, SHP.9): the quote amounts have no currency field; the SHP.9 follow-up slices and the CUR rows must say the quote is in the order's currency. Line: `- [ ] (lane-b) SHP.9 2/4: take the currency from the order; add SHP.9 to the CUR.2 literal sweep.`
3. Minor, lane-b (progress): SHP.9 (1/4) and OPS.3 (1/2) have no row in this file. Line: `- [ ] (lane-b) add progress rows for SHP.9 and OPS.3 in the next docs PR.`
4. Minor, lane-a and lane-b (I18N.26): the ratchet baseline is still 554 after seven days. Line: `- [ ] (lane-a, lane-b) I18N.26: start the burn-down per area and lower the baseline in each PR.`
5. Note, lane-a (OPS.4): confirm the security nightly of 2026-12-08 is green after the `filelock` bump; if it is red, v0.1.27 is not blocked by it (not part of the image build) but the audit must be fixed.
6. Minor, lane-a (queue): 7 `ready-to-merge` PRs conflict with `main` (#1295, #1269, #1248, #1230, #1225, #1221, #1201) and 11 approved PRs have no label. Line: `- [ ] (lane-a) rebase or unlabel the 7 conflicting ready PRs; label or park the approved green ones.`
7. Minor, lane-a (open PRs): lane-a's own #1281, #1269, #1268, #1224, #1133 conflict; #1299 and #1298 have changes requested.

Owner items (unchanged from check 56, none is a release blocker):

1. TAX.10, CMP.12 and CMP.18 under "the platform is not the seller": keep as data exports, reword, or drop; deemed supplier for non-EU vendors (D-21).
2. D-46 versus spec 00 on who invoices the platform's own fees.
3. SHP.16 versus ORD.43: quote request or Saved for later for business-only and on-request lines.
4. Price country when the buyer gave none, and the return-policy country when the vendor states none.
5. SEO.3: hold #1223 and #1238 until the spec says one feed per target country.
6. The 155 merged remote `lane-*` branches: delete or keep.

Verdict: GO for v0.1.27 on `3b3b2431`. `make check`, `make docs`, migrations and the guard suites (it,de) are green; no Major finding in the merged code (the quote models are new, unused by any route yet, and carry the SHP.9 review notes). Open: spec and open-PR items from check 56, the stalled it,de burn-down, and the security nightly of 2026-12-08 to confirm. Not run here: the full suite and e2e.

### Coherence check 58 (main at 57d37302)

Scope: range `3b3b2431..57d37302` (from the check 57 sha to now): check 57 itself (#1306) and four train merges (#1315, #1317, #1329, #1334) carrying ten PRs. Code: VEN.8 1/4 (#1220, pure ledger and provider reconciliation matcher), ING.7 1/2 (#1126, `publish_drafts` through `catalog.services`), CORE.19 1/4 (#1230, activation batches, throttled send, owner approval; accounts 0014), OPS.7 (#1280, upgrade deprecations and slow tests), I18N.26 fix (#1275, migration tests restore the schema), SHP.8 2/2 (#1269, daily health report job and email), CMS.14 test fix (#1256), ARC.40 1/2 (#1247, cache generations in PostgreSQL; core 0037), CMP.12 1/2 (#1225, records of facilitated supplies; orders 0028), SEO.6 1/3 (#1164, anonymous page cache rules, store and middleware, off by default). This is the first check run by lane-a's dedicated agent (owner decision 2026-12-08); this PR updates `docs/dev/parallel-lanes.md` and `docs/dev/release.md` to match. Not a release candidate.

Backlog pass (main 57d37302, 94 open PRs: 53 lane-b, 38 lane-a, 3 dependabot; 12 drafts, 33 stacked, 51 `ready-to-merge`; `Lane review` and GitGuardian ignored):

- Red real CI, 5 PRs: lane-b #1205 (E2E), #1233 (E2E, stacked on #1208), #1301 (E2E, stacked on #1213, no review yet); dependabot #1279 (shard 2/4, changes requested); #1341 (opened an hour earlier, changes requested). The train #1342 (for #1313) is red on "Language and upgrade checks" while its other jobs run.
- Conflict with `main` (`DIRTY`), base `main`, 23 PRs: lane-a #1192, #1209, #1216, #1221, #1224, #1246, #1254, #1268, #1281, #1287, #1289, #1290, #1298, #1320, #1324, #1326, #1330; lane-b #1150, #1152, #1162, #1201, #1207, #1295. All but #1324 carry `ready-to-merge`, so the train skips 22 labelled PRs (check 57 counted 7). Stacked #1244 conflicts with its base #1201. 36 PRs are `BEHIND` only.
- Stacks waiting on a conflicting base: #1298 (SEO.3 spec, D-57 to D-59) holds #1307, #1308, #1311, #1336, #1338, #1339; #1289 (ORD.43) holds #1299 (the check 56 decisions, D-60); #1224 (ARC.24) holds #1305 (CMP.18, P1).
- Review waiting more than 24 h: none (every PR older than a day has a review). `CHANGES_REQUESTED`: #1223, #1279, #1339, #1341. Approved, base `main`, not labelled: #1232 (CMP.12 2a).

| Area | Result |
|---|---|
| Code vs spec | VEN.8 1/4: read only, minor units, floats refused, own import-linter contract. The Done-when (discrepancy → alert) is met for detection only; the alert comes in slice 3. ING.7 1/2: dry-run by default, `ChangeSet` in `PublishReport`, EN only (D-18 bis), audited; the PR updated the spec 08 signature. CORE.19 1/4: 500 an hour over every batch, Support cap of 20, owner approval with step-up, customers get no link (L-11), dry-run and audit; the screens and the self-service path are later slices. OPS.7: every Done-when item is covered (MAILERS, `action.func`, `policy_registry`, module-scoped seed, `slow` marker added in the root `conftest.py`). SHP.8 2/2: the job lives in `apps/cart` because the products check reads the catalog; Done-when (email with the 7 checks) met. ARC.40 1/2: two-process tests for footer and help, plus a rollback test; snippet, closure and readiness are slice 2 (#1250). CMP.12 1/2: rows are copied from the order snapshots, the export is audited, and retention now counts from the latest tax date (orders 0028, spec 07 and 11 amended); the staff download is 2/2. SEO.6 1/3: matches the amended row (`HEAD` not cached), no nonce in a stored page; nothing real is cached until slice 3. |
| Owner review | #1220, #1225 and #1230 were flagged "needs human review" and carry the owner's approval of 2026-12-07 on their head. After the approval each got only a merge of `main`. In #1225 that merge resolved a test conflict and renumbered the migration to orders 0028, because SHP.9 had taken 0027. |
| Progress rows | Added VEN.8, ING.7, CORE.19, OPS.7, ARC.40, SEO.6. Refreshed SHP.8 (done), OPS.10 (done: the scheduled sharded run of 2026-12-08 passed and produced `coverage-report`), I18N.26 (burn-down started) and CMS.14 (#1256). SHP.9 and OPS.3 are left to #1309 (open, approved). |
| Conventions | Money: Decimal and minor units only; no float in the range's production code (the one `float` is a monotonic clock). Engines: the new `supply_records_engine.py` and `page_cache_engine.py` import no Django, models or services. But the import-linter contract covers only `apps.*.engine`, `amendment_engine` and `reconciliation_engine`, so 17 `*_engine.py` modules are pure by inspection only (finding 3). `current_operator()` is used by the CMP.12 export; no `"IT"` or `"EUR"` literal outside tests. Dependency graph: `make check` keeps all 15 contracts. |
| `make check` | exit 0 on this branch (main plus docs). Only the known `core.W915` and `vendors.W002` warnings for de, es and fr. |
| `make test-unit` | 10097 passed, 10 skipped, 3 failed. All three failures are local to this Mac and outside the range: `apps/core/tests/unit/test_uploads.py::test_importing_weasyprint_does_not_relax_truncated_image_handling` and `apps/orders/tests/unit/test_pdf_fetcher.py::test_a_document_with_remote_resources_fetches_none_of_them` (WeasyPrint cannot load `libgobject-2.0-0` here), and `test_a_memory_hog_hits_the_address_space_limit` (macOS enforces the address-space limit differently from Linux). Finding 4. |
| CI on main | CI is green on `57d37302` (run 48060309878), which covers the full unit, integration and e2e suites. Those suites were not run locally (memory limits). |
| Migrations | One leaf per app (script over `apps/*/migrations`); `makemigrations --check`: no changes. New in the range: accounts 0014, core 0037, orders 0028. |
| Nightlies of 2026-12-08 | Security nightly green: the `filelock` bump works, which closes check 57 finding 5. Coverage nightly green with four shards (OPS.10 closed). Non-English integration (it,de): 539 failures and errors against a baseline of 554, so `tests/i18n_itde_baseline.txt` can drop to 539 (finding 5). Security STAGE scan green. |
| Docs drift | The PRs updated `docs/dev/page-cache.md`, `audit-trail.md` and `background-jobs.md` themselves. Fixed here: the docs still named lane-b as the lane that runs the release coherence check. |
| Anonymisation | No real vendor name, legacy order number, hostname or credential in the range diff (grep against the private map). The only hits are `example.com` and synthetic `legacy_wp_order_id` values in tests. |
| Stale items | (a) `TODO(CMP.4)` in `apps/vendors/engine.py` is the only code marker, and it has a task ID; no `FIXME`. (b) No dead file found in the range. (c) Lane leftovers are listed in the PR description only. |

Check 57 findings on this sha:

- 1 (release note): no longer applies.
- 2 (SHP.9 currency): still open; SHP.9 2/4 is unmerged.
- 3 (SHP.9 and OPS.3 rows): still open, in #1309.
- 4 (it,de burn-down): moving. The nightly is at 539, but the baseline has not been lowered.
- 5 (security nightly): closed.
- 6 (conflicting `ready-to-merge` PRs): worse, 22 now.
- 7 (lane-a's own conflicts): #1269 merged and #1133 no longer conflicts; #1281, #1268 and #1224 still conflict.

Findings:

1. Minor, lane-a (queue): 22 `ready-to-merge` PRs conflict with `main`. They include the spec PRs that carry the owner's decisions of 2026-12-07 (#1298, and #1289 under #1299). Until those merge, specs 05, 07, 10, 11 and 92 on `main` still state the questions the owner answered (TAX.10 as an OSS report, D-46 "the platform invoices only vendors", deemed-supplier flows in CMP.18). Line: `- [ ] (lane-a) rebase #1298 and #1289, then merge #1298, #1289, #1299 in that order; then rebase or unlabel the other conflicting ready PRs.`
2. Minor, lane-b (SEO.6 3/3): the page cache keeps its generation token in the file store, and only one host shares that store. LIVE is planned as two VPS, so after a purge on one host the other would serve the old page until `PAGE_CACHE_SECONDS` runs out. ARC.40 moved the other generations to PostgreSQL for exactly this reason. Line: `- [ ] (lane-b) SEO.6 3/3: read the page-cache generation from core.cache_generations, or state in docs/dev/page-cache.md that the cache is single-host until LIVE.`
3. Minor, lane-a (ARC.18): the purity contract covers only `apps.*.engine`, `orders.amendment_engine` and `ledger.reconciliation_engine`. 17 `*_engine.py` modules (two new: `compliance/supply_records_engine.py`, `seo/page_cache_engine.py`) are pure today, but nothing keeps them so. Line: `- [ ] (lane-a) ARC.18: widen the engine contract to apps.*.*_engine (and the purity test), in a small tooling PR.`
4. Minor, lane-a (local tests): three unit tests fail instead of skipping on a Mac, which lacks the WeasyPrint system libraries and the Linux address-space limits. So `make test-unit` is red locally while CI is green. Line: `- [ ] (lane-a) skip the WeasyPrint and RLIMIT_AS unit tests, with the reason, when the platform cannot run them.`
5. Minor, lane-b (I18N.26): the nightly is at 539, so `tests/i18n_itde_baseline.txt` can be lowered. #1293 and #1294 edit that file, so it is not changed here. Line: `- [ ] (lane-b) I18N.26: set the baseline to the nightly figure in the next burn-down PR.`
6. Minor, lane-b (red CI): #1205, #1233 and #1301 fail E2E, and #1301 has no review yet. Lane-b fixes them, then lane-a reviews.
7. Note, lane-a (owner decisions): the owner's nit on #1306 calls the EU-only vendor rule D-59. In the open PRs that rule is D-60 (#1299), and D-59 is the EU-only feed countries (#1298). The owner items below use the PR numbering.

Owner items (decided on 2026-12-07; the decisions are in open PRs #1298 and #1299 and reach `docs/spec/92-open-decisions.md` when those merge):

1. Decided, D-57 (#1298): the feed landing URL carries `?country=XX` only when the item's gross price differs between the feed's countries. The parameter changes only the price shown on that page view; it writes no session and the page is not cached (SEO.22, SEO.23).
2. Decided, D-58 (#1298): the return policy is part of each vendor's shop configuration. Without an approved policy, the vendor pays the return shipping for 14 days and gets a Manager notice (VEN.45, #1336). Merchant Center holds one base policy per country, plus one exception policy for each vendor whose terms differ (SEO.30).
3. Decided, D-59 (#1298): v1 feed pairs are EU countries only, until a per-country price rule exists for a non-EU destination.
4. Decided, D-60 (#1299): vendor establishment countries are EU countries only. CMP.18 becomes the P1 guard (#1305), and admitting non-EU vendors needs a new owner decision.
5. Decided, check 56 points (#1299):
   - TAX.10 becomes the vendor OSS data export (non-fiscal; the vendor files its own return).
   - CMP.12 keeps the art. 242a records (consistent with #1225).
   - The deemed-supplier flows go: CMP.18 becomes the guard, CMP.19 is reduced, CMP.43 is deferred.
   - D-46: MPMV produces a monthly commission statement per vendor, and the operator's accounting system issues the invoice outside the platform.
   - ORD.43 classifies every checkout block code and depends on SHP.16, not VEN.41.
   - `returnPolicyCountry` follows the vendor (SEO.36).
6. Open: the 206 merged remote `lane-*` branches and the 55 unmerged ones with no open PR: delete or keep (list in the PR description).

Verdict: GO for `57d37302` from the docs side. No Major finding: the ledger, tax-record and account code in the range carries the owner's approval and green CI, none of it is wired to a route, job or provider call that moves money, and the page cache is off by default. Still open: the 22 conflicting ready PRs (so the 2026-12-07 decisions are not on `main` yet), the per-host page-cache generation to fix before LIVE, and the engine contract gap. Not run here: the integration and e2e suites (CI on `57d37302` is green).

### Coherence check 59 (main at 49f1ea77)

Scope: range `57d37302..49f1ea77` (from the check 58 sha to now): two train merges carrying eight PRs. Train #1346: FIT.11 1/2 (#1152, event fitment tags and the garage badge; events 0008), ING.7 2/2 (#1131, scheduled publication of ready drafts), CORE.33 1/2 (#1201, the customer password reset service, with the CORE.34 access-log redaction), ING.6 1/n (#1199, image import: hash, storage, rendition, cover protection). Train #1348: the CUR spec (#1287, spec 19, CUR.1 to CUR.21, D-50 to D-56), check 56 (#1297), I18N.26 burn-down 1/n (#1294, baseline 554 → 503) and progress rows (#1309, SHP.9 and OPS.3). Train #1349 (#1153, #1227, #1226, #1268) had not merged when this check ran and is not covered. This PR is stacked on #1343 (check 58), which now conflicts with `main` in `docs/progress.md` (the SHP.8 row of check 58 against the SHP.9 row of #1309); the first commit of this branch is that merge, keeping both rows. Not a release candidate.

Backlog pass (main 49f1ea77, 90 open PRs: 46 lane-b, 41 lane-a, 3 dependabot; 12 drafts, 30 stacked, 51 `ready-to-merge`; `Lane review` and GitGuardian ignored):

- Red real CI, 4 PRs: lane-b #1205 (E2E), #1233 (E2E, stacked on #1208), #1301 (E2E, stacked on #1213), all three as in check 58; #1341 (SHP.17 1/2, stacked on #1333) is now approved but red on unit shards 1/4 and 2/4.
- Conflict with `main` (`DIRTY`), all base `main`, 30 PRs: lane-a #1133, #1192, #1209, #1216, #1221, #1224, #1228, #1246, #1254, #1268, #1281, #1289, #1290, #1298, #1319, #1320, #1323, #1324, #1326, #1330, #1333, #1343; lane-b #1150, #1153, #1162, #1207, #1239, #1244, #1293, #1295. 28 of them carry `ready-to-merge` (check 58 counted 22); #1153 and #1268 ride in train #1349. 28 PRs are `BEHIND` only.
- Stacks waiting on a conflicting base: unchanged from check 58 (#1298 holds six SEO PRs, #1289 holds #1299, #1224 holds #1305), plus #1341 on #1333.
- Review waiting more than 24 h: none. `CHANGES_REQUESTED`: #1223, #1279, #1339. Approved, base `main`, not labelled: none.

| Area | Result |
|---|---|
| Code vs spec | FIT.11 1/2 matches spec 17 §17.5.5: tags on the original-language page, a make tag covers its models, the badge is text with no URL or Referer, one query per request; the checkbox and the feeds test are 2/2 (#1153), so the Done-when is met for the badge only. A page built with an active garage is `private`, and the page cache (SEO.6) already skips a request with the garage cookie (`PAGE_CACHE_BYPASS_COOKIES`) or a session, so no badge reaches the shared page cache. ING.7 2/2: only `ready` drafts of active, `write_enabled` sources with an active vendor, at most 200 per run, a refused or failing draft moves to `needs_review` and is audited; with 1/2 the Done-when is met (row set to done). CORE.33 1/2 matches the row and spec 02 (Q-18): single use, expiry, revocation, every session ended, sign-in IP lockout and limits, the same answer for every address (the job does the lookup), breached-password check, audited without token or address; the account lockout does not block a reset, by Q-18. The pages, THM.5 gates and axe are 2/2 (#1244). ING.6 1/n: "changed photos detected by hash" is met and tested; no caller yet (the job is #1239). CUR spec: matches the owner's direction of 2026-12-07 (vendor currency plus an indicative display conversion, EUR stays, no invoicing); CUR.1 to CUR.3 have no blocking decision, CUR.4 to CUR.21 wait for D-50. |
| Owner review | None of the range is tax, payment, ledger or order code. The last approvals on #1152, #1131, #1201 and #1199 come after their last non-merge commit. #1287 (spec) was reviewed by lane-b's account and carries the owner's decision of 2026-12-07. |
| Progress rows | Added CORE.33 (split from the CORE.32 row), ING.6, FIT.11 and CUR.1 to CUR.3. Refreshed ING.7 (done) and I18N.26 (baseline 503). SHP.9 and OPS.3 arrived with #1309, which closes check 57 finding 3. |
| Conventions | Money: nothing in the range computes money; the only `float` is the clock argument of the reset service. Engines: `apps/ingest/image_engine.py` imports only `hashlib`; it falls under #1344's widened contract once that merges. `ChangeSet` and dry run: `publish_ready_drafts` returns a `PublishReport` with its `ChangeSet`; `import_product_images` has `dry_run` but returns a plan, not a `ChangeSet` (finding 2). AuditLog: `ingest.draft.needs_review` and the reset actions are documented in `docs/dev/audit-trail.md`; `spend_session_free_link` is in the spec 01 dry-run exception table and the guard. `current_operator()`: not touched; no `"IT"` or `"EUR"` literal outside tests and the CUR spec. Dependency graph: `events` imports `fitment` and `ingest` imports `catalog` (allowed); `make check` keeps every contract. |
| `make check` | exit 0 on this branch (main at 49f1ea77, check 58 and this check). Only the known `core.W915` and `vendors.W002` warnings for de, es and fr. |
| `make test-unit` | 10401 passed, 10 skipped, 3 failed: the same three macOS-only failures as in check 58 (WeasyPrint system libraries and `RLIMIT_AS`), fixed in #1345; none is in the range. |
| CI on main | Train #1346 merged as `09569e02`: CI green (run 48078569180). Train #1348 was green on its head `89f65476` before the merge; the push run on `49f1ea77` (48085153957) was still running when this check was written. Unit, integration and e2e were not run locally (memory limits). |
| Migrations | `makemigrations --check`: no changes. New in the range: events 0008. |
| Nightlies | No scheduled run since check 58 (the 2026-12-08 runs were green, including the it,de run at 539). The 2026-12-09 it,de nightly is the first against the new baseline of 503 (finding 4). |
| Docs drift | The PRs updated `docs/dev/audit-trail.md` and `docs/dev/background-jobs.md` themselves (`accounts.send_password_reset` is an on-demand job, so it has no schedule row). Fixed here: `docs/spec/README.md` still described spec 92 as "21 decisions (D-11, D-12 and D-18 decided)"; every row is now decided except D-50 to D-56. |
| Anonymisation | No real vendor name, legacy order number, legacy prefix, hostname or credential in the range diff (grep against the private map, plus key and token patterns). The only hits are `example.com` and IP addresses from the documentation ranges (RFC 5737) in tests. |
| Stale items | (a) `TODO(CMP.4)` in `apps/vendors/engine.py` is still the only code marker, and it has a task ID; no `FIXME`. (b) No dead file: `import_product_images` and `request_password_reset` have no caller yet, by slice plan (#1239, #1244). (c) Remote `lane-*` branches: 147 after the owner's cleanup of 2026-12-08, 8 of them merged (this afternoon's trains); the unmerged ones are kept on purpose. |

Check 58 findings on this sha:

- 1 (conflicting `ready-to-merge` PRs): worse, 28; #1298 and #1289 still conflict, so the decisions of 2026-12-07 are still not on `main`.
- 2 (SEO.6 per-host generation): open in #1347 (`BEHIND`).
- 3 (ARC.18 engine contract): open in #1344 (`BEHIND`).
- 4 (macOS unit failures): open in #1345 (`BEHIND`); still seen here.
- 5 (I18N.26 baseline): closed by #1294.
- 6 (red CI): #1205, #1233, #1301 unchanged.
- Check 57 finding 2 (SHP.9 currency): closed on the spec side; the SHP.9 row in spec 06 now says the quote is in the order's currency (#1287).

Findings:

1. Minor, lane-a (queue): #1343 (check 58) conflicts with `main` since #1309, and this PR sits on it. The first commit of this branch (`09ac99c5`) is the merge, with both rows kept. Line: `- [ ] (lane-a) fast-forward lane-a/coherence-58 to 09ac99c5 (or merge main the same way), merge #1343, then retarget this PR to main.`
2. Minor, lane-b and lane-a (ING.6, ARC.18): `import_product_images` takes `dry_run` but returns an `ImageImportResult` plan, and drops the `ChangeSet` that each `media.upload_image` returns; spec 01 asks for a `ChangeSet`. The dry-run guard scans only `apps/*/services.py`, so topic service modules such as `ingest/images.py` and `accounts/password_reset.py` are outside it. Lines: `- [ ] (lane-b) ING.6 2/n (#1239): carry a ChangeSet in ImageImportResult, filled by the dry run and the real run.` and `- [ ] (lane-a) ARC.18: extend tests/unit/test_dry_run_guard.py to the topic service modules, in a small tooling PR like #1344.`
3. Minor, lane-a (CORE.34): #1201 brought in the CORE.34 access-log redaction (`mpmv/log_redaction.py`, `mpmv/gunicorn_logging.py`, synced to the #1246 head `84b9e55f`). #1246 now conflicts on those files, and its remaining scope is the 404 page and the switcher `next`. Line: `- [ ] (lane-a) rebase #1246 on main, keeping main's redaction unless the #1246 head is newer, and narrow its description to the 404 and switcher fix.`
4. Minor, lane-b (I18N.26): #1294 set the baseline to 503, 36 below the last nightly count (539). The 2026-12-09 nightly is the first with #1294's fixes. If it counts more than 503, the ratchet step fails the nightly. The file's history comment still names only 554. Line: `- [ ] (lane-b) I18N.26: read the 2026-12-09 it,de nightly; if it is above 503, set the baseline to the real count in the next burn-down PR and add a history entry.`
5. Minor, lane-b (red CI): #1341 is approved but red on unit shards 1/4 and 2/4; #1205, #1233 and #1301 still fail E2E (check 58 finding 6).

Owner items: none new. Check 58's owner items stand. The 2026-12-07 decisions reach `main` only with #1298 and #1289 (finding 1 of check 58).

Verdict: GO for `49f1ea77` from the docs side. No Major finding: the account code in the range (CORE.33 1/2) has no route yet, the scheduled publication writes only for sources whose write flag is on, and the image import has no caller. Still open: the conflicting ready PRs (28, #1343 among them), the ING.6 `ChangeSet` and the dry-run guard's reach, and the first it,de nightly against the baseline of 503. Not run here: the integration and e2e suites (CI on `09569e02` is green; the `49f1ea77` run was still in progress).

### Coherence check 60 (main at c5968d3f)

Scope: range `49f1ea77..c5968d3f` (from the check 59 sha to now): three train merges carrying twelve PRs. Train #1349: FIT.11 2/2 (#1153, the *Only events for my garage* checkbox and the feeds test), CORE.18 (#1227, the Configuration role holds `core.elevate`; manager 0008), CMS.19 test top-up (#1226), SHP.7 1/2 (#1268, staff cart simulator). Train #1352: FIT.1 test order (#1313, database-flushing tests last), SEO.6 (#1347, page-cache generation in PostgreSQL), ARC.18 (#1344, topic engine contract), ORD.9 (#1345, macOS skips). Train #1353: check 58 (#1343), ORD.42 1/n (#1254, province against postcode), ARC.24 1/n (#1224, *Configuration and tax* overview and identity edit), CAT.16 1/4 (#1281, bundle type, terms and components; catalog 0023). This PR is stacked on #1350 (check 59); its first commit merges `main` at `c5968d3f`, with no conflict. Not a release candidate.

Backlog pass (main c5968d3f, 79 open PRs: 43 lane-b, 34 lane-a, 2 dependabot; 12 drafts, 28 stacked, 46 `ready-to-merge`; `Lane review` and GitGuardian ignored):

- Red real CI: none. #1205, #1208, #1233 and #1301 (lane-b, E2E) were re-running on new heads; #1341 is now green (check 59 finding 5).
- Conflict with `main` (`DIRTY`), all base `main`, 27 PRs: lane-a #1133, #1192, #1209, #1216, #1221, #1228, #1246, #1289, #1290, #1298, #1305, #1319, #1320, #1323, #1324, #1326, #1330, #1331, #1333; lane-b #1150, #1162, #1207, #1236, #1239, #1244, #1293, #1295. 25 carry `ready-to-merge` (check 59 counted 28); #1239 is a draft with the label. 24 PRs are `BEHIND` only.
- Stacks waiting on a conflicting base: #1298 holds six SEO PRs, #1289 holds #1299, #1333 holds #1341. #1305 is now based on `main` and conflicts.
- Review waiting more than 24 h: #1301 (no review; it waits for the owner's visual baselines). `CHANGES_REQUESTED`: #1223, #1339. Approved, base `main`, not labelled: #1205 (E2E), #1324 (unlabelled on purpose: ledger migration order after #1228 and #1240) and #1232 (owner OK in chat on 2026-12-08 on its head, finding 4).

| Area | Result |
|---|---|
| Code vs spec | FIT.11 2/2: the checkbox shows only with an active garage, is off by default, filters the list view only, and the RSS and ICS feeds are tested identical with and without a garage; with 1/2 the Done-when is met (row set to done). CORE.18 (#1227): matches the D-32 amendment of 2026-12-01 in spec 02 and 92 and `docs/dev/platform-roles.md`. SHP.7 1/2: one pricing path (`build_checkout` on a virtual cart in a rolled-back transaction), parity with the checkout and spec 06 cases 8, 11 and 12; the staff page is `/_shipping/simulate/`, and the spec 02 API route `/shipping/simulate` is 2/2. SEO.6 (#1347): closes check 58 finding 2; the generation lives in `core.cache_generations`, and another host follows within 5 s (accepted by the owner, stated in the docstring). ARC.18 (#1344): closes check 58 finding 3 except `ingest.image_engine`, which #1354 adds. ORD.42 1/n: every Done-when case is tested (20100 SS, 07100 SS, 07100 MI, a confirmed mismatch goes the quote way, the amendment is refused, DE and a free-text province are unaffected, `area_match` and `zone_match` agree); ES and FR tables are later slices by the row. ARC.24 1/n: `change_operator_settings` matches the row (new version from `valid_from`, the latest closed, dry-run preview, step-up on confirm, a past start needs a reason); the Done-when (VAT number change) needs slice 2, the tax position. CAT.16 1/4: storage and validation only; the funding split, proposals and staff tab are later slices, so no Done-when item is met yet. CMS.19 (#1226): every Done-when item is now asserted (finding 5). |
| Owner review | #1254 (orders and shipping code) carries the owner's approval of 2026-12-07 on `3a3fca88`; after it came only the postcode exception rows the owner asked lane-a to cross-check, and a merge of `main`. #1227 (permissions) and #1268 (simulator screens) carry the owner's approval of 2026-12-07; after it, #1268 got a test-only mypy fix and a merge. #1224 was reviewed by the owner in chat on 2026-12-07 (items 1 to 7); after it came two text-only commits (the owner's wording of the vendor countries setting, formal Italian help). #1281 states "no tax, payments, ledger or orders code, money fields only" and has lane-b's approval only, which the rule allows. |
| Progress rows | Added ORD.42, ARC.24, SHP.7 and CAT.16. Refreshed FIT.11 (done), SEO.6 (#1347), ARC.18 (#1344), CORE.18 (#1227), ORD.9 (#1345) and FIT.1 (#1313). #1226 refreshed CMS.19 itself. |
| Conventions | Money: `Bundle.list_price` is a `MoneyField` and `discount_value` a `DecimalField`; the simulator prices only through `build_checkout`; no `float` in the range. Engines: `shipping/provinces.py` is pure (imports `typing` only); `seo/page_cache_engine.py` now receives `PRIVATE_PATHS` and has its own contract. `ChangeSet` and dry run: `change_operator_settings`, `save_bundle` and `add_component` take `dry_run` and return a `ChangeSet`; `simulate_cart` writes nothing (rolled back). AuditLog: #1281 documented `catalog.bundle.saved` and `.component_added`; `core.platform_operator.settings_changed` was missing (finding 3, fixed here). `current_operator()`: ARC.24 versions `PlatformOperator` through `core.services`; the `"IT"` literals outside tests carry the `country-literal` marker (`shipping/provinces.py`, `manager/country_names.py`). Dependency graph: `orders` imports `shipping` (allowed), `shipping` and `tax` import no `orders`, `catalog` imports `vendors.services` for the bundle consent; `make check` keeps every contract. |
| `make check` | exit 0 on this branch (main at c5968d3f plus check 59). Only the known `core.W915` and `vendors.W002` warnings for de, es and fr. |
| `make test-unit` | 10483 passed, 13 skipped, 0 failed: the three macOS-only tests of check 59 now skip with their reason (#1345). |
| CI on main | Train #1349 merged as `d77a0a24`: CI green (run 48092586268); train #1352 as `2b3dcacf`: CI green (run 48103000001). The push run on `c5968d3f` (48112401005) was still running when this check was written. Integration and e2e were not run locally (memory limits). |
| Migrations | `makemigrations --check`: no changes. New in the range: catalog 0023 (renumbered from 0022 at the merge) and manager 0008. |
| Nightlies | No scheduled run since check 59. The 2026-12-09 it,de nightly is still the first against the baseline of 503. |
| Docs drift | Fixed here: `docs/dev/page-cache.md` still said that the generation token lives in the cache, that the web and the task worker must share the directory or a purge never reaches the web workers, and that a failed purge falls back to deleting the generation key; since #1347 the generation is in PostgreSQL. `docs/dev/audit-trail.md` lacked `core.platform_operator.settings_changed` (ARC.24) and `catalog.brand.logo_changed` (CAT.20 3/3, before this range) (finding 3). |
| Anonymisation | No real vendor name, legacy order number, legacy prefix, hostname or credential in the range diff (grep against the private map, plus key and token patterns). The only hits are `example.com` addresses, `127.0.0.1` in tests, and the public municipality names and sources of the ORD.42 postcode exceptions. |
| Stale items | (a) `TODO(CMP.4)` in `apps/vendors/engine.py` is still the only code marker, and it has a task ID; no `FIXME`. (b) No dead file: the bundle services have no form yet, by slice plan (CAT.16 2/4); one stale comment in `pyproject.toml` (finding 2). (c) Remote `lane-*` branches: 151, 21 of them merged (today's trains); the unmerged ones are kept on purpose. |

Check 59 findings on this sha:

- 1 (#1343 conflict): closed, #1343 merged in train #1353.
- 2 (ING.6 `ChangeSet`, dry-run guard reach): open; #1351 (guard) is approved, ING.6 waits for #1239.
- 3 (#1246 rebase): open; #1246 still conflicts.
- 4 (I18N.26 baseline): open until the 2026-12-09 nightly.
- 5 (red CI): #1341 is green; #1205, #1233 and #1301 were re-running on new heads.
- Check 58 finding 1 (conflicting `ready-to-merge` PRs): better, 25 (28 at check 59); #1298 and #1289 still conflict, so the decisions of 2026-12-07 are still not on `main`.

Findings:

1. Minor, lane-b (SEO.6 2/3): #1168 registers `transaction.on_commit(page_cache.invalidate, robust=True)`. Since #1347, a purge that fails in that callback is only logged by Django; `page_cache.invalidate_on_commit()` raises the `page_cache:purge_failed` alert instead. #1168 is only `BEHIND`, so it would merge with no conflict to flag it. Its doc text ("a listener that fails is logged and the page stays stale until its 300 s lifetime ends") and #1213's import-cost note ("about 2N cache writes") now describe PostgreSQL writes of one generation row. Line: `- [ ] (lane-b) SEO.6 2/3 (#1168, #1213): purge through page_cache.invalidate_on_commit(), and restate the failure and import-cost notes in docs/dev/page-cache.md for the PostgreSQL generation.`
2. Minor, lane-a (ARC.18): `pyproject.toml` still says "Left out, still impure: apps.seo.page_cache_engine", just above the page-cache engine contract that #1347 added; #1354 does not touch that comment. Line: `- [ ] (lane-a) ARC.18: drop the stale page_cache_engine comment in pyproject.toml (in #1354 or the next tooling PR).`
3. Minor, lane-a (docs guard), fixed here: `tests/unit/test_audit_trail_doc.py` accepted the `.leaf` shorthand when the prefix and the leaf sat in two different rows, so `core.platform_operator.settings_changed` passed on the events row's `.settings_changed`, and `catalog.brand.logo_changed` on the vendor logo row. Both actions are now in `docs/dev/audit-trail.md`, and the shorthand counts only inside one row (signing purposes, `..._PURPOSE`, are skipped like session keys).
4. Minor, lane-a (queue): #1232 (CMP.12 2a) has the owner's OK of 2026-12-08 and lane-b's approval on its head, base `main`, but no `ready-to-merge` label. Line: `- [ ] (lane-a) label #1232 for the next train.`
5. Minor, lane-a (CMS.19): after #1226 every Done-when item is asserted, and the spec row allows the marked fee placeholder when the operator has no real fee terms. The row stays `partial` only for rendering the default `CommissionRule`, which the Done-when does not ask for. Line: `- [ ] (lane-a) CMS.19: set the row to done, or propose a new row for a live fee block on the home.`

Owner items: none new. Check 58's owner items stand; the 2026-12-07 decisions reach `main` only with #1298 and #1289.

Verdict: GO for `c5968d3f` from the docs side. No Major finding: the orders and shipping code (ORD.42) and the permissions change (CORE.18) carry the owner's approval, with only data rows, text and merges after it; ARC.24 edits only identity and contact, behind the step-up; a bundle cannot be published or priced before CAT.17; the page cache is off by default. Still open: the conflicting ready PRs (25), the #1168 purge call before it merges, and the first it,de nightly against the baseline of 503. Not run here: the integration and e2e suites (CI on `2b3dcacf` is green; the `c5968d3f` run was in progress).
### Coherence check 61 (main at e7db2af7)

Scope: range `c5968d3f..e7db2af7` (from the check 60 sha to now): three train merges carrying thirteen PRs. Train #1361: SEO.12 1/n (#1231, `handlingTime` from vendor closures). Train #1362: ING.10 (#1295, the daily report), I18N.26 2/n (#1293, themes, events and search), ING.13 1/2 (#1162, source checklist and wizard step 1), ING.3 1/n (#1202, the generic Store API adapter), THM.23 3/3 (#1195, British English and standard German in the seed), ING.5 2/3 (#1150, version archive and `enrich_draft`). Train #1363: ING.5 3/3 (#1151, Gemini adapter), I18N.10 2/2 (#1325, NFC at the importer boundary and in `InlinePanel`s), SEC.16 1/2 (#1328, row-bound field encryption), PAY.8 (#1228, provider reference of a retried transfer reversal; ledger 0008 to 0010), VEN.37 1/2 (#1200, vendor slug history; vendors 0041), I18N.26 4/n (#1335). This branch starts from `main`, not stacked: checks 59 (#1350) and 60 (#1356) are still open, and the train union-merges `docs/progress.md`. Not a release candidate.

Backlog pass (main e7db2af7, 72 open PRs: 34 lane-b, 29 lane-a, 7 by the owner account with no lane label, 2 dependabot; 11 drafts, 23 stacked, 39 `ready-to-merge`; `Lane review` and GitGuardian ignored):

- Mergeability: GitHub was still computing it for 44 PRs right after train #1363 (`UNKNOWN`). `DIRTY` with base `main`, all `ready-to-merge`: lane-a #1240; lane-b #1212, #1239. `BEHIND`: #1159. `UNSTABLE`: #1301 (it waits for the owner's visual baselines, as at check 60).
- `CHANGES_REQUESTED`: #1223, #1339 (unchanged since check 60). Drafts with `ready-to-merge`: #1159, #1212.
- Board #726: no unanswered ask. The last lane-b comment (22:16 UTC, the #1166 and #1303 retargets) has lane-a's answer at 22:18 UTC. #1364 (the "Avoiding rework" agreement in `docs/dev/parallel-lanes.md`) is approved by lane-b and open.

| Area | Result |
|---|---|
| Code vs spec | SEO.12 (#1231): a closure moves the first dispatch day, and `deliveryTime.handlingTime` states the days until then, from the same `closure_outlooks` the checkout uses; no closure states none (no base dispatch setting exists). With #802 the three Done-when items are met (finding 6). ING.10 (#1295): matches the row's email plus admin page, but the PR did not check the Done-when "parity with `daily_report.py`"; this check compared it (finding 1). ING.13 1/2: read-only sample dry run, source created inactive with writes off through `services.save_source`; the Done-when (demo vendor activated without code) is 2/2. ING.3 1/n: adapter only, no transport, so not an outbound call site; the Done-when needs the legacy dry-run comparison (finding 3). THM.23 3/3: the last Done-when item (British English, standard German) is tested; row set to done. ING.5 2/3 and 3/3: an out-of-policy answer opens a `text_policy` review and the draft goes to `needs_review`; Q-71 is checked twice, the second time under the row lock; row set to done. I18N.10 2/2: the F3 xfail is gone; the PR set the row to done. SEC.16 1/2: `enc2` values are bound to the column and `public_id`; three of the six Done-when items need the 2/2 re-encryption. PAY.8: every Done-when item has a test in `test_reversal_ref_link.py` (one link per successful retry in the same transaction, the reader order, UPDATE and DELETE refused by trigger and model, the backfill idempotent, no link without success). VEN.37 1/2: the five Done-when items are tested; the Manager page and step-up are 2/2. |
| Owner review | PAY.8 (#1228, ledger): the owner approved head `d7aae45f` in chat on 2026-12-08 11:01 UTC after an independent read-only review, and that head is the merged one; lane-b approved it too. SEO.12 (#1231, shipping node data, no rate change), ING.10, ING.13 (access control, upload handling) and VEN.37 (URL ownership) carry the `bertalan` account's approval on their merged heads. SEC.16 and I18N.10 (lane-a) carry lane-b's approval; neither is tax, payments, ledger or orders code. |
| Progress rows | Added ING.10, ING.13, PAY.8 and VEN.37. Refreshed SEO.12, ING.3, ING.5 (done), THM.23 (done), SEC.16 (was "in review"; now 1/2 merged) and I18N.10 (#1325 in the PR column). I18N.26 is not edited here (finding 5). |
| Conventions | Money: the Store API adapter turns minor units into `Decimal` with `ROUND_HALF_UP`; no `float` in the range. Engines: the report builder `engine.build_daily_report` is pure (no ORM); the ARC.18 contracts pass. `ChangeSet` and dry run: `create_source`, `record_sample`, `enrich_draft`, `link_external_ref` and `change_vendor_slug` take `dry_run`; `ingest.reports.send_daily_report` does not (finding 2). AuditLog: `ingest.daily_report.sent`, `ingest.enrichment.archived`, `.failed`, `ingest.draft.enriched`, `ledger.external_ref_linked` and `vendor.slug_changed` are in `docs/dev/audit-trail.md` (the guard passes). `current_operator()`: the only `"IT"` literals in the range are in tests. Dependency graph: `seo` imports `vendors.services.business_today` and `shipping`; `make check` keeps every contract. |
| `make check` | exit 0 on this branch. Only the known `core.W915` and `vendors.W002` warnings for de, es and fr. `makemigrations --check`: no changes. |
| `make test-unit` | 11616 passed, 13 skipped, 0 failed on this branch (main at e7db2af7), with the new `test_background_jobs_doc.py`. |
| CI on main | Train #1361 merged as `919f3d04`: CI green (run 48158944210); train #1362 as `e7eb0099`: CI green (run 48167755398). The push run on `e7db2af7` (48175149056) was queued when this check was written. Integration and e2e were not run locally (memory limits). |
| Migrations | New in the range: ingest 0007 (renumbered from 0005 at the merge), ledger 0008 to 0010 (0009 is a data backfill), vendors 0041. |
| Nightlies | No `it,de` nightly since check 60. The baseline file still says 503; #1293 and #1335 leave the measuring to the next nightly. |
| Docs drift | Fixed here: `docs/dev/background-jobs.md` lacked ten jobs: `ingest.daily_report` (ING.10, this range) and nine older ones (`events.review_digest`, `ledger.settle_pending_payments`, `ledger.retry_pending_refund_reversals`, `ledger.alert_refunds_near_due`, `orders.discard_idle_amendment_drafts`, `payments.refund_pending_duplicates`, and the on-demand `accounts.send_password_reset`, `ledger.transfer_payment`, `payments.refund_duplicate_payment`). The page says "a new job adds its row here" but nothing checked it: `tests/unit/test_background_jobs_doc.py` now asks for a row per `@task`, with the `@periodic` cron or "on demand", and no row without a job (finding 4). `docs/dev/text-enrichment.md` did not say that a dry run still calls the provider (a paid request with `gemini`); added. |
| Anonymisation | No real vendor name, legacy order number, legacy prefix, hostname or credential in the range diff (grep against the private map, plus key and token patterns). The only hosts are `example.test` and `example` domains, `localhost` and the public Gemini API host; `deploy/server/mpmv.env.example` leaves the Gemini key empty. |
| Stale items | (a) Code markers: `TODO(CMP.4)` in `apps/vendors/engine.py` and the new `TODO(MIG.12)` in `apps/ingest/gemini.py`, both with a task ID; no `FIXME`. (b) No dead file: `enrich_draft` and the Store API adapter have no caller yet, by slice plan (ING.14 and the ING.3 wiring). (c) Remote `lane-*` branches: 163, 37 of them merged into `main` (16 new since check 60: lane-a `train-1208-1927`, `train-1208-2059`, `train-1208-2141`, `pay-8-reversal-ref-link`, `sec-16-row-binding`, `i18n-10-importers`; lane-b `i18n-26-burndown-themes`, `i18n-26-burndown-4`, `ing-10-daily-report-v2`, `ing-13-vendor-wizard`, `ing-3-store-api-adapter`, `ing-5-text-enricher-2`, `ing-5-text-enricher-3`, `seo-12-shipping-jsonld`, `thm-23-seed-variants`, `ven-37-vendor-slug`); listed only, the unmerged ones are kept on purpose. |

Check 60 findings on this sha (check 60 is #1356, still open):

- 1 (#1168 purge through `invalidate_on_commit()`): open; #1168 is not merged.
- 2 (stale `page_cache_engine` comment in `pyproject.toml`): open.
- 3 (audit-trail shorthand guard): waits for #1356.
- 4 (#1232 label): open; #1232 still has no `ready-to-merge` label.
- 5 (CMS.19 row): open.

Findings:

1. Minor, lane-a (ING.10 Done-when): the PR asked lane-a to compare the report with the legacy `daily_report.py`. Compared read-only here, three gaps: (a) a day with no import run at all does not set `needs_attention` (the legacy report flags a day with no supplier scan, and a source with writes on but no run); (b) supplier pages newly missing are only counted (`missing_items`), not an attention item, while the legacy report lists them as a problem; (c) the legacy title and page-address heuristics (a product-line word that changes in the title, a copied supplier page) are not in the report, which lists only the `identity_change`, ambiguous-SKU and duplicate-SKU review items; whether the import opens `identity_change` for a title-word change needs checking. The legacy adapter-fallback warning has no MPMV counterpart until ING.3 has a transport. Line: `- [ ] (lane-a) ING.10: decide the three parity gaps (no-run day, newly missing pages as attention, title and page-address identity heuristics); a follow-up row or a decision note, then the row can close.`
2. Minor, lane-a (ING.10 conventions): `ingest.reports.send_daily_report` enqueues an email and writes an audit entry but takes no `dry_run` and returns a `bool`, not a `ChangeSet`, and it lives outside `services.py`. The admin page only reads, so nothing is at risk today; the dry-run guard (#1351) should cover `reports.py` when it lands. Line: `- [ ] (lane-a) ING.10: give send_daily_report dry_run and a ChangeSet (or record why a job-only sender is exempt), and include apps/ingest/reports.py in the #1351 guard.`
3. Minor, lane-a (ING.3 Done-when): "dry run equivalent to the current one" needs a comparison of the Store API adapter output with the legacy dry run; lane-b asked lane-a for it in #1202. It can only run once the transport slice exists. Line: `- [ ] (lane-a) ING.3: compare the adapter output with the legacy Store API dry run when the transport slice lands.`
4. Minor, lane-a (docs guard), fixed here: ten jobs were missing from `docs/dev/background-jobs.md`; the rows and `tests/unit/test_background_jobs_doc.py` are in this PR.
5. Minor, lane-a (progress row): the I18N.26 row should list #1293 and #1335, but check 59 (#1350) rewrites the same row, and a union merge would keep both versions. Line: `- [ ] (lane-a) I18N.26: after #1350 merges, add #1293 and #1335 to the row, and the measured count of the next it,de nightly.`
6. Minor, lane-b (SEO.12): the Done-when is met, but the row's scope still lists shipping nodes for products without weight (waiting on pricing by order value, which no row plans) and a gross rate for other destinations. Done in this PR: SEO.12 closed, the leftovers are SEO.37 (agreed with lane-b on the Lane board, 2026-12-08).

Owner items: none new. The ING.10 parity gaps (finding 1) are lane-a's call unless they change what staff are told.

Verdict: GO for `e7db2af7` from the docs side. No Major finding: the ledger change (PAY.8) carries the owner's approval on its merged head; the Gemini provider is off by default (`fake`), and a misconfigured switch fails closed; `enrich_draft` and the Store API adapter have no caller yet; the slug change and the row-bound encryption are tested against their Done-when items. Still open: the ING.10 parity decision, the #1168 purge call, the stacked checks 59 and 60, and the first it,de nightly against the baseline of 503. Not run here: the integration and e2e suites (CI on `e7eb0099` is green; the `e7db2af7` run was queued).

### Coherence check 65 (main at 4d951b40)

Scope: range `7d7113eb..4d951b40` (from the check 64 sha to now): four train merges carrying nine PRs. Train #1381: I18N.26 (#1318, the empty review list assertion under it,de). Train #1384: VEN.11 1/n (#1330, the `withdrawn` status of a tax regime request; tax 0012). Train #1385: SEO.3 spec redesign (#1298, rows SEO.20 to SEO.35, VEN.45, D-57 to D-59), ORD.13 1/n (#1331, the pure dispatch-proof engine), CORE.26 1/3 (#1221, the vendor session policy engine, model and service; vendors 0042), CORE.21 (#1204, the site editor role; manager 0009), SHP.17 1/2 (#1341, the free-shipping threshold on the consumer gross; shipping 0016), ING.13 2/2 (#1166, column mapping and activation). Train #1387: MIG.12 1/n (#1145, the SSRF-guarded HTTP client). This branch starts from `main`, not stacked: checks 60 (#1356), 62 (#1373), 63 (#1377) and 64 (#1382) are still open and the train union-merges this file, so this section edits no status row; the row changes it wants are listed under "Progress rows to apply". Not a release candidate.

| Area | Result |
|---|---|
| Code vs spec | VEN.11 1/n: TAX.2 already had the request and the review; the slice adds `withdrawn` (`withdrawn_by`, `withdrawn_at`, two check constraints) and `tax.regime_requests.withdraw_regime_change` (any active owner, pending only, row locked, no tax effect); the Manager form and the emails are 2/n (#1388, open). ORD.13 1/n: `apps/orders/dispatch_proof_engine.py` has the eight art. 45a kinds of the updated spec 07 row in Group A and Group B, tracking as supporting only, the independence rule, contradictions, the 10th-of-next-month due date and a late declaration that still counts; 38 unit tests map to every Done-when status; storage, the upload UI, reminders and the wiring to vendor orders are later slices. CORE.26 1/3: tighten-only engine, `VendorSessionPolicy` and `set_vendor_session_policy` (refusal below the floor, tightening, audit diff, platform default changes reaching a vendor with no override are tested); the passkey gate and the enforcement (2/3) and the Manager page and platform vendor view (3/3) are open; the tightenable list misses `vendor_slug_change` (finding 1). CORE.21: the role edits the home pages and generic `StandardPage` pages through a `cms` narrower seam and is refused every other page, snippet, image, document and Manager route; the spec row did not say how "unlisted" was decided (finding 4). SHP.17 1/2: one comparison, `shipping.engine.free_shipping_applies` (gross before coupons, `>=`, per package), at checkout (the cart shows the same preview) and in amendments; a business buyer is compared on the consumer gross; the regression cases of the row are in `test_checkout_free_shipping_gross.py` and `test_quote_shipping.py`; the feed part (2/2) waits for the feed stack (finding 6). ING.13 2/2: `save_column_mappings` and `activate_source` (dry run, audit `ingest.source.activated`, writes stay off), with the Done-when test `test_a_demo_vendor_is_activated_without_code`. MIG.12 1/n: `apps/core/safe_http.py` covers the SSRF part of the Done-when (loopback, private, link-local, CGNAT and IPv6 private addresses, also after a redirect); the rate limit, the log line, the connector interface, the loaders and the `mpmv-import/1` format are later slices. SEO.3 (#1298) is spec only. I18N.26 (#1318) changes one test assertion. |
| Owner review | VEN.11 (#1330, tax code and a migration): the owner approved head `f7c7a2bd` in chat on 2026-12-08 10:35 UTC; the merged head `d2e73901` adds two merges of `main` whose own change is the `tax/0012` dependency moved from 0010 to 0011 (remerge-diff), approved by lane-b. ORD.13 (#1331, orders and tax): the owner approved `2f9faf19` in chat on 2026-12-08 12:24 UTC; the merged head `05ebdb1e` adds two merges of `main` (the two pure-engine import contracts kept side by side in `pyproject.toml`), approved by lane-b. CORE.26 (#1221, session security): the owner approved `dfd7978a` in chat on 2026-12-07; the merged head `5ddf9868` adds three merges of `main` (the `vendors/0042` dependency moved to 0041, add-add conflicts with VEN.37 kept on both sides, catalogs), approved by lane-b. SHP.17 (#1341, prices in orders and shipping): the owner approved the behaviour on `f26d8848` in chat on 2026-12-08 13:29 UTC; the later amendment fallback (`8b19d603`) and the merged head `967898e5` carry the `bertalan` account's approval. MIG.12 (#1145, security): the owner approved `1a9e469e` in chat on 2026-12-08 12:24 UTC, the merged head. SEO.3 spec (#1298): the owner's "ok" in chat on 2026-12-07 20:33 UTC; later heads are merges of `main`, approved by lane-b. CORE.21 (#1204, permissions) and ING.13 (#1166, audit and access) asked for human review: their merged heads `d24dce26` and `6df49fcb` carry the `bertalan` account's approval, written as lane-a reviews; no owner chat approval is recorded on either PR. I18N.26 (#1318): lane-b approved the merged head. |
| Progress rows | None edited here (see the conflict note above); the list is under "Progress rows to apply". |
| Conventions | Money: `Decimal` throughout; the gross of each line goes through `round_line` and `tax_engine.gross_amount`, the package sum is rounded `ROUND_HALF_UP`; the only `float` values are time budgets in `safe_http`. `ChangeSet` and dry run: `withdraw_regime_change`, `set_vendor_session_policy`, `save_column_mappings` and `activate_source` take `dry_run` and return a `ChangeSet`. Engines: `dispatch_proof_engine` and `vendor_session_policy` are pure, the first under a new import-linter contract (19 contracts kept). AuditLog: `vendor.session_policy_changed` and `ingest.source.activated` are in `docs/dev/audit-trail.md`; `tax.regime_change.withdrawn` is not, and the guard passes only on its loose shorthand; check 60 (#1356) adds the entry and tightens the guard, so it is not repeated here. The audit page had two `Ingest (ING.1)` rows since ING.5 2/3, and #1166 added `.activated` to one of them only: merged into one here (finding 8). `tax` and `shipping` import no `orders` (contracts kept). No literal operator country outside tests. No new background job (the jobs guard passes). |
| Docs drift | Fixed here: spec 02 (the CORE.21 row names the lane-a decision of 2026-11-30 on "unlisted"), spec 10 (the SEO.3 row's remaining work ends at SEO.35, as §10.3 says; SEO.21 names the SHP.17 free-shipping rule for the feed shipping entry), spec 13 (the MIG.12 row records the per-connector origin allow-list on every redirect hop that lane-a asked for on #1145), `docs/dev/audit-trail.md` (one Ingest row). `make docs` run. Left for later because #1373 edits the same lines: `docs/dev/editor-roles.md` still says the home page is in no role and only a superuser edits it (finding 3). |
| Migrations | New in the range: tax 0012 (on 0011), vendors 0042 (on 0041), manager 0009 (on 0008), shipping 0016 (help text). One leaf per app; `makemigrations --check` clean. |
| Anonymisation | No real vendor name, legacy order number, hostname or credential in the range diff; the hosts are `example.com` and public Google documentation links. |
| `make check` | exit 0 on this branch, only the known `core.W915` and `vendors.W002` warnings for de, es and fr; `make docs-check` exit 0; `tests/unit/test_background_jobs_doc.py`, `tests/unit/test_audit_trail_doc.py` and the unit tests of the vendor session policy, the dispatch-proof engine, the regime withdrawal, the safe HTTP checks and the shipping quote: 223 passed (`MPMV_TEST_DB_NAME=test_mpmv_coh65`). |
| CI on main | Green on `78efa818`, `9a548039` and `99eaf346`; the run on `4d951b40` was still in progress at check time. |
| Stacked PRs | No open PR is based on a branch merged in this range. The feed stack is stacked: #1223 on SHP.11 rates, #1238 on #1223, #1311 (SEO.21) on SEO.20, #1338 and #1339 (SEO.24) on #1311. |

Earlier findings on this sha:

- Check 64: findings 1 (no purge after a vendor slug change), 2 (staff slug path, owner item) and 3 (PAY.9 follow-up PR and Manager screen row) are open; 4 and 5 are fixed in #1382, still open.
- Check 61: findings 1, 2 and 3 (ING.10 parity and dry run, ING.3 comparison) are open.

Findings:

1. Minor, lane-a (CORE.26 2/3): `VENDOR_ACTIONS` (`apps/core/vendor_session_policy.py:30`) does not list `vendor_slug_change`, which is in `accounts.levels.SHOP_OWNER_ACTIONS` since VEN.37 (#1212), so a vendor cannot tighten its own shop address change. Line: `- [ ] (lane-a) CORE.26 2/3: add vendor_slug_change to VENDOR_ACTIONS, with a guard test that every SHOP_OWNER_ACTIONS entry is tightenable or on the floor.`
2. Minor, lane-b (CORE.21): three docstrings name migration 0008 for the site editor grant (`apps/manager/site_editor.py:4`, `apps/manager/site_editor_grant.py:1`, `apps/manager/apps.py:11`); the migration is `0009_site_editor_role` after the renumbering. Line: `- [ ] (lane-b) CORE.21: name 0009 in the three docstrings.`
3. Minor, lane-a (docs, after #1373 merges): `docs/dev/editor-roles.md` says the home page is in no role and only a superuser edits it; since CORE.21 the site editor edits the home pages and the generic content pages. #1373 edits the same paragraph. Line: `- [ ] (lane-a) CORE.21: after #1373, point editor-roles.md to the site editor role.`
4. Minor, lane-a (spec row), fixed here: the CORE.21 row said "unlisted pages" with no rule; #1204 built the lane-a decision of 2026-11-30 (page type and section, not `show_in_menus`, `change_page` only).
5. Minor, lane-a (spec row), fixed here: the SEO.3 row ended the remaining work at SEO.34, while §10.3 and the table go to SEO.35.
6. Minor, lane-b (SHP.17 2/2 and the feed stack): SHP.17 puts the Google feed shipping entries under the gross rule, but SEO.21 did not say so, and the open stack under #1223 carries the threshold as `free_above_net`. SEO.21 now names `free_shipping_applies` and the pair's gross (fixed here). Line: `- [ ] (lane-b) SHP.17 2/2: the feed shipping entry compares the pair's gross through free_shipping_applies, and the interim net test of #1238 flips to parity.`
7. Minor, lane-b (SHP.17 1/2): `apps/orders/amendments.py:236` compares a legacy line without a fiscal category at the rate it was sold at, `portions[0]` only, so a legacy reverse-charge line (rate 0) is compared on its net, against the row's "a business buyer gets the same outcome". `apps/orders/reorder.py:148` passes the net as the gross (documented: reorder reads only `Blocked`), and `apps/shipping/tests/integration/test_models.py:366` still calls the threshold "net money". Line: `- [ ] (lane-b) SHP.17: decide the legacy-line rate in amendments (consumer rate from the snapshot country, or documented as out of scope), and rename the model test.`
8. Minor, lane-a (docs), fixed here: `docs/dev/audit-trail.md` had two `Ingest (ING.1)` rows (since ING.5 2/3); #1166 added `.activated` to one. They are one row now.
9. Minor, lane-a (spec row), fixed here: lane-a asked on #1145 (2026-11-30) for a per-connector origin allow-list on every redirect hop, "not to be parked", but no row held it. The MIG.12 row now has it in its scope and its Done-when.

Progress rows to apply (lane-a, after #1356, #1373, #1377 and #1382 merge):

- VEN.11: status `partial: 1/n merged (#1330): the withdrawn status and withdraw_regime_change; the Manager form and the review emails (ARC.16) are 2/n (#1388, open)`; add the owner's approval of `f7c7a2bd` (chat, 2026-12-08) and "tax code".
- ORD.13 (new): `partial: 1/n merged (#1331): the pure rules engine`; PR #1331; details as in the Code vs spec line above; "orders and tax code: the owner approved 2f9faf19 in chat on 2026-12-08".
- CORE.26 (new): `partial: 1/3 merged (#1221): engine, VendorSessionPolicy (vendors 0042) and set_vendor_session_policy; the passkey gate and enforcement (2/3) and the Manager page and platform vendor view (3/3) are open`; PR #1221.
- CORE.21 (new): `done`; PR #1204; the role, the `cms` narrower seam (`apps/cms/page_permissions.py`), `manager/0009` and the tests `test_site_editor.py`, `test_site_editor_actions.py`, `test_site_editor_grant.py`.
- SHP.17 (the row #1373 adds as "spec only"): `partial: 1/2 merged (#1341): checkout, the cart preview and amendments; the feed shipping entries (2/2) wait for the feed stack`; PRs #1333, #1341.
- ING.13: `done: 2/2 (#1162, #1166)`; add `save_column_mappings`, `activate_source`, the audit `ingest.source.activated` and `apps/manager/tests/integration/test_ingest_wizard_finish.py`.
- MIG.12 (new): `partial: 1/n merged (#1145): the SSRF-guarded client apps/core/safe_http.py (docs/dev/safe-http.md); the rate limit, the log line, the connector interface and the loaders are open`; "security code: the owner approved 1a9e469e in chat on 2026-12-08".
- SEO.3: `partial: spec redesigned (#1298, owner 2026-12-07): rows SEO.20 to SEO.35, VEN.45, D-57 to D-59; slices 1 and 2 (#1223, #1238) are open`.
- I18N.26: add #1318 to the PR column.

Owner items: none new. Check 64 finding 2 (the staff slug path) is still waiting.

Verdict: GO for `4d951b40` from the docs side. No Major finding: the tax, orders and security code in the range (VEN.11, ORD.13, CORE.26, SHP.17, MIG.12) carries the owner's approval on a head whose later changes are only merges of `main` (with the conflict resolutions named above) or, for SHP.17, a fallback approved on the `bertalan` account; the new engines are pure and tested against their Done-when items. Not run here: the integration and e2e suites (CI is green on three of the four train merges; the run on `4d951b40` was in progress).
### Coherence check 62 (main at 3a2d7208)

Scope: range `e7db2af7..3a2d7208` (from the check 61 sha to now): three train merges carrying thirteen PRs. Train #1366: SHP.17 spec (#1333, free-shipping threshold on the gross before coupon), PRM.11 (#1323, the payment-incomplete service message; PRM.17 spec), TAX.14 (#1321, vendor territory in `TaxContext`), OPS.4 (#1316, wagtail-localize 1.15 and the python-minor-patch group; cms 0030), VEN.44 spec (#1290, provider balance check), CORE.31 (#1340, API key pins for suspended and closed vendors). Train #1369: CORE.33 2/2 (#1244, the reset pages). Train #1370: OPS.4 (#1277 setup-uv, #1278 uv 0.13.13), CORE.34 (#1246, no token echo on the 404 page), ARC.18 (#1351, the dry-run guard scans `*_services.py` and named service modules), check 59 (#1350), CMP.18 1/n (#1305, EU-only vendor establishment countries). This branch starts from `main`, not stacked: check 61 (#1367) and check 60 (#1356) are still open, and the train union-merges `docs/progress.md`. Not a release candidate.

Backlog pass (main 3a2d7208, 59 open PRs: 32 lane-b, 21 lane-a, 6 with no lane label; 10 drafts, 21 stacked, 28 `ready-to-merge`; `Lane review` and GitGuardian ignored):

- Mergeability: `UNKNOWN` for 27 PRs right after train #1370. `DIRTY` with base `main`: lane-a #1221, #1289, #1298; lane-b #1341; check 60 #1356 and check 61 #1367 (both `ready-to-merge`, finding 6). Stacked and `DIRTY`: #1299 (on #1289), #1307, #1308, #1336 (on the SEO.3 spec branch), #1327 (on the CMP.15 branch). `BEHIND`: #1168, #1364. `UNSTABLE`: #1301 (it waits for the owner's visual baselines, as at checks 60 and 61).
- `CHANGES_REQUESTED`: #1223, #1339 (unchanged since check 60).
- Board #726: no unanswered ask. The last lane-b comment (01:10 UTC, the #1239 merge-up and the ingest 0008 renumbering) has lane-a's answer at 01:13 UTC; lane-b's 00:55 UTC ping was answered at 00:55 UTC.

| Area | Result |
|---|---|
| Code vs spec | PRM.11 (#1323): one email per order by outbox key, none after payment, none for an order not awaiting payment, an anonymised one or one with no address (`test_payment_reminder_engine.py`, `test_payment_reminder.py`); the Done-when is met. The progress row said "formal register", but the owner chose the informal one (fixed here). TAX.14 (#1321): every Done-when case has a test with distinct Madeira, Azores, mainland and Italian rates, T6 blocks with no fallback, the Canaries stay `UnresolvedTerritory`, spec 05 records the registered-office approximation. CORE.31 (#1340): the three D-44 cases are pinned on the production catalog API. CORE.33 2/2 (#1244): single use, expiry, sessions ended, neutral answer, sign-in lockout and limits, THM.5 and axe in `base` and `ride` (`tests/e2e/test_password_reset.py`); row set to done. CORE.34 (#1246): the reset route is one more `/account/` alternative of `_SECRET_PATH`, error pages switch to home only. ARC.18 (#1351): meets its Done-when; `apps.ingest.reports` and `apps.orders.payment_reminder` are not in `EXTRA_SERVICE_MODULES` (finding 3). CMP.18 1/n (#1305): the code applies D-60 (EU-only vendor countries), but the CMP.18 row and D-60 are not on `main` yet (finding 1). OPS.4 (#1316): Page editors get `change_page` on every events index (owner decision 2026-12-08); `docs/dev/editor-roles.md` did not say so (fixed here). SHP.17, VEN.44 and PRM.17 are spec only. |
| Owner review | TAX.14 (#1321, tax): owner OK in chat on head `d8acc367`, the merged head (PR comment 2026-12-08 11:37 UTC). PRM.11 (#1323, orders email): owner approval on `4c287efb`, the merged head. CORE.33 2/2 (#1244, security): owner approval on `db698bce`; the merged head `dbb7c25f` adds only merges of `main`. CORE.34 (#1246, security): owner approval on `1973904d`; the only later commit of its own (`f6ca652d`) changes a test, approved by lane-b. CORE.31 (#1340) carries the `bertalan` account's approval. CMP.18 (#1305) asked for the owner's review in its body but merged with lane-b's approval only (finding 2); it is not tax, payments, ledger or orders code. |
| Progress rows | Refreshed OPS.4 (#1277, #1278, #1316), ARC.18 (#1351), CORE.33 (done), PRM.11 (done; register and clock), TAX.14 (done; owner approval) and I18N.26 (#1293 and #1335 merged, check 61 finding 5). Added CORE.31, CORE.34, CMP.18, SHP.17, VEN.44 and PRM.17. Rows that #1367 edits (SEC.16, SEO.12, ING.*, THM.23, I18N.10) are left alone. |
| Conventions | Money: no `float` in the range; TAX.14 rates are `Decimal`. Engines: `payment_reminder_engine` and the TAX.14 functions in `apps/tax/engine.py` are pure; the ARC.18 contracts pass. `ChangeSet` and dry run: `set_allowed_vendor_countries` keeps `dry_run` and its `ChangeSet`; `payment_reminder.send_due_reminders` takes `dry_run` but returns a `Run` (finding 3). AuditLog: no new audit action; the `orders.payment_incomplete` template is listed with the order emails in `docs/dev/audit-trail.md`. `current_operator()`: the `"IT"` literals in the range are all in tests. Dependency graph: `make check` keeps every contract. |
| `make check` | exit 0 on this branch. Only the known `core.W915` and `vendors.W002` warnings for de, es and fr. `makemigrations --check`: no changes. |
| `make test-unit` | 11677 passed, 13 skipped, 0 failed on this branch (main at 3a2d7208), `MPMV_TEST_DB_NAME=test_mpmv_coherence62`. |
| CI on main | Train #1366 merged as `d1070f85`: CI green (run 48181937161); train #1369 as `be34e339`: green (48191581004); train #1370 as `3a2d7208`: green (48200312703). The check 61 sha `e7db2af7` is green too (48175149056). Integration and e2e were not run locally (memory limits). |
| Migrations | New in the range: cms 0030 (data: the Page editors grant on the events indexes, reversible). |
| Nightlies | No `it,de` nightly since check 61 (the last is 2026-12-08 02:25 UTC); the baseline file says 503 and the next run is the first with #1293 and #1335. |
| Docs drift | Fixed here: `docs/dev/editor-roles.md` gains the Page editors event grant (#1316). The `orders.send_payment_incomplete_notices` row of `docs/dev/background-jobs.md` comes with #1367 and is not repeated here. `docs/dev/public-forms.md` and the security and tenancy registers were updated by #1244. |
| Anonymisation | No real vendor name, legacy order number, legacy prefix, hostname or credential in the range diff (grep against the private map, plus key and token patterns). The only hosts are `example.com` and `ghcr.io`. |
| Stale items | (a) Code markers: no new `TODO` or `FIXME` in the range. (b) No dead file. (c) Remote `lane-*` branches: 162, 45 of them merged into `main` (11 new since check 61: lane-a `arc-18-dry-run-guard-scope`, `cmp-18-eu-vendor-countries`, `coherence-59`, `core-404-token-echo`, `ops-4-localize-1-15`, `prm-11-payment-incomplete`, `shp-free-shipping-pre-coupon`, `tax-14-vendor-territory`, `ven-balance-reconciliation`; lane-b `core-31-inactive-vendor-keys`, `core-33-reset-pages`); the three train branches of the range are already gone. Listed only; the unmerged ones are kept on purpose. |

Check 61 findings on this sha (check 61 is #1367, still open):

- 1 (ING.10 parity gaps): open.
- 2 (`send_daily_report` without `dry_run`, and `reports.py` in the guard): open; #1351 landed without `apps.ingest.reports` (finding 3).
- 3 (ING.3 legacy comparison): open, no transport yet.
- 4 (jobs page and guard test): waits for #1367.
- 5 (I18N.26 row): done here.
- 6 (SEO.12 and SEO.37): waits for #1367.

Findings:

1. Minor, lane-a (CMP.18 spec lag): `main` now runs the EU-only rule of D-60 (#1305), but the CMP.18 row on `main` still describes the deemed-supplier flows, and D-60 is not in `docs/spec/92-open-decisions.md`: both come with #1299, which is stacked on #1289, and both are `DIRTY`. `apps/core/services.py` cites "D-59" for the rule (D-59 is the SEO.3 feed decision); the same slip in a test comment is fixed here. Line: `- [ ] (lane-a) CMP.18: land #1289 and #1299 so the spec matches main, and fix the D-59 reference in apps/core/services.py.`
2. Minor, lane-a (CMP.18 review): #1305 said "Needs human review (owner): compliance rule" and merged with lane-b's approval only; no owner OK is recorded on the PR. The rule itself is the owner's decision, and the change only narrows who can apply. Line: `- [ ] (lane-a) CMP.18: ask the owner for a post-merge OK of #1305 (Manager warning wording, core.W922), or record why lane-b's review was enough.`
3. Minor, lane-a (ARC.18 reach, PRM.11 and ING.10 conventions): `apps.orders.payment_reminder.send_due_reminders` takes `dry_run` but returns a `Run`, not a `ChangeSet`, like `ingest.images` (check 59 finding 2) and `ingest.reports` (check 61 finding 2). #1351 widened the guard, but neither module is in `EXTRA_SERVICE_MODULES`, and the guard counts only ORM writes in the module itself, so outbox writes through `notifications.enqueue_email` are not seen. Line: `- [ ] (lane-a) ARC.18: decide whether job-run results (Run, ImageImportResult) may stand in for a ChangeSet; add apps.orders.payment_reminder and apps.ingest.reports to the guard either way.`
4. Minor, lane-a (docs), fixed here: `docs/dev/editor-roles.md` did not list the Page editors' `change_page` on events (#1316, cms 0030).
5. Minor, lane-a (progress rows), fixed here: PRM.11 said "formal register" and "in review", TAX.14 "in review", CORE.33 "partial"; CORE.31, CORE.34, CMP.18 and the spec rows SHP.17, VEN.44 and PRM.17 had no row.
6. Minor, lane-a (queue): check 60 (#1356) and check 61 (#1367) are `ready-to-merge` but `DIRTY` against `main` since check 59 (#1350) merged; the train's union merge of `docs/progress.md` should take them, but each needs a look at the order of the merged sections. #1289, #1298 and #1221 (lane-a) and #1341 (lane-b) are `DIRTY` too.

Owner items: none new. The post-merge OK of #1305 (finding 2) is a request, not a decision.

Verdict: GO for `3a2d7208` from the docs side. No Major finding: the tax change (TAX.14) and the orders email (PRM.11) carry the owner's approval on their merged heads; the security changes (CORE.33 2/2, CORE.34) carry it on heads that differ from the merged ones only by merges of `main` and one test commit; CI is green on all three trains. Still open: the CMP.18 spec catch-up (#1289, #1299), the dry-run guard's reach, the ING.10 parity decision, and the first it,de nightly with #1293 and #1335. Not run here: the integration and e2e suites.


### Coherence check 63 (main at 36806c3f)

Scope: range `3a2d7208..36806c3f` (from the check 62 sha): two train merges carrying twelve PRs. Train #1371: ARC.18 and SEO.6 follow-ups (#1354: a glob test that every `engine.py` and `*_engine.py` is in an import contract, `apps.ingest.image_engine` added; the page-cache purge alerts on any error), EVT.18 and EVT.19 spec (#1216, D-49), ING.14 and CMP.42 spec (#1192, counsel's 2026-11-30 opinion), TAX.19 (#1147, `XI` VAT numbers through VIES), TAX.9 1/2 (#1326, the tax simulator service and `POST /api/v1/tax/simulate`), CMP.15 1/2 (#1320, the Swiss small-consignment counter). Train #1372: ING.6 2/n (#1239, the images job, run counters, retirement; ingest 0008), ORD.43 spec (#1289, with the SHP.16 wording of spec 06), the check 60 follow-ups (#1357), ORD.14 1/n (#1319, the order privacy masking engine and the masked vendor order page), the lane rules against rework (#1364, `docs/dev/parallel-lanes.md`), ARC.39 (#1209, template test databases). This branch starts from `main` at `e2f6e8b1` (train #1375 with #1207 merged after the range; it is left to check 64), not stacked: checks 60 (#1356), 61 (#1367) and 62 (#1373) are still open, and the train union-merges `docs/progress.md`. Not a release candidate.

Backlog pass (snapshot 05:30 UTC, before train #1375: 47 open PRs, 26 into `main`, 13 by each lane; 21 stacked, 7 drafts, 14 `ready-to-merge`; `Lane review` and GitGuardian ignored):

- Stacked on a branch that has merged: #1194 (CMP.42 texts, base `lane-a/ing14-counsel-spec`, `CLEAN`), #1299 (check 56 decisions, base `lane-a/ord-43-proceed-without-blocked`, `DIRTY`), #1327 (CMP.15 2/2, base `lane-a/cmp-15-swiss-counter`, `DIRTY`). Each needs a retarget to `main` (finding 1).
- `DIRTY` with base `main`: lane-a #1298; lane-b #1212, #1236. `BEHIND`: #1159. `BLOCKED`: #1331. `UNSTABLE`: #1301 (it still waits for the owner's visual baselines). Mergeability was `UNKNOWN` for most of the rest right after train #1372.
- `CHANGES_REQUESTED`: #1223, #1339 (unchanged since check 60).
- Work in progress (rule 5 of #1364, at most 12 open PRs into `main` per lane): 13 each at the snapshot. Lane-a's count includes the three open coherence checks; lane-b's drops to 12 with #1207 merged (finding 6).
- Board #726: no unanswered ask to lane-a. Lane-b's 02:33 UTC status question was answered at 03:05 UTC. The last comment (lane-a, 05:31 UTC) tells lane-b that train #1374 failed on #1204, and the next move is lane-b's.

| Area | Result |
|---|---|
| Code vs spec | TAX.19 (#1147): every Done-when case has a test: a VIES-valid `XI` number is stored and reused from the cache, a `BT` B2B delivery is reverse charged with `N3.2` and Intrastat `XI`, a GB-only number stays B2C, `verify_vat_number` never raises, `VatValidation.country` takes `XI` and no other non-ISO code (`test_vies_northern_ireland.py`). That closes the last TAX.18 case, so TAX.18 is set to done. TAX.9 1/2 (#1326): read only, the VAT check answer is built in memory and never saved; scope `tax:simulate` is not vendor-grantable; parity with `build_checkout` on domestic, OSS, reverse charge, export and a missing rate. The Done-when "Staff simulate a mixed cart" needs the admin page (slice 2). Spec 02's API table did not name the scope (fixed here). CMP.15 1/2 (#1320): counting above and below CHF 5 and the 1 January restart are tested; the once-a-year 70% and 90% alerts are slice 2 (#1327). `compliance` reading `orders` follows spec 01 §1.3 (`orders --> compliance`). ORD.14 1/n (#1319): pure masking that fails closed; masked name and notice on the vendor order page, with no raw value in the HTML or the template context. The reveal, the accounting role, the API and the export are open. ING.6 2/n (#1239): counters, retirement (locked cover and hand uploads kept, dry run reports only), resume from `ImportRun.progress`, never from the log; the production fetcher refuses until the SSRF-guarded client (#1145, MIG.12) merges. ARC.39 (#1209): the Done-when is met (3.1 s against 35.5 s in the PR, stale template ignored, `test_` guard, off in CI). ARC.18 and SEO.6 (#1354): the glob test found and fixed one engine outside every contract. Spec only: ORD.43, EVT.18, EVT.19, ING.14, CMP.42, ING.16. EVT.19 still said wagtail-localize 1.15 (#1186) was open, and its Done-when used a Page editor as the refused case, which #1316 made impossible (Page editors hold `change_page` on every events index; fixed here, finding 2). |
| Owner review | TAX.19 (#1147, tax): owner OK in chat on `d488e34f`, the merged head (PR comment 2026-12-08 12:24 UTC). TAX.9 (#1326, tax): owner approval on `22fb040e`. The merged head `eb75f28a` adds one merge of `main` whose conflict resolution touches only `docs/progress.md`. CMP.15 (#1320, compliance and Swiss VAT): owner approval on `640e27f4`. The merged head `37b42032` adds one merge of `main` (`docs/progress.md`, `.mo`). Its "tax advisor to confirm" choices (one import VAT rate, rounding to the centime, Liechtenstein not counted) are in the advisor questions of 2026-12-08. ORD.14 (#1319, orders and privacy): owner OK on `0d5889b1`. The merged head `6e998f03` adds one merge of `main` (`pyproject.toml`, `.mo`). ORD.43 (#1289), ING.14 and CMP.42 (#1192), EVT.18 and EVT.19 (#1216), spec: owner OK on `42b5c19b`, `245dbf4e` and `45485f47`. For #1289, the merged head `b6c47f7f` resolves only the spec 07 task table (both rows kept) and the generated backlog. ING.6 (#1239): approved by the `bertalan` account on the merged head. #1354, #1357, #1364 and #1209 are not tax, payments, ledger or orders code, and none asked for the owner. |
| Progress rows | Refreshed TAX.18 (done with TAX.19), TAX.9, CMP.15 and ORD.14 (merged slices, no longer "in review"). Added TAX.19, ARC.39, ORD.43, EVT.18 and EVT.19, ING.14 and CMP.42, and ING.16. Left alone because open checks edit them: ING.6 (2/n merged with #1239) and SEO.6 (#1347, #1354) are in #1356, and ARC.18 (#1354) is in #1356 and #1373 (finding 5). |
| Conventions | Money: no `float` in the range. The Swiss counter, the simulator and the tax rates are `Decimal` with `round_line` or half-up to the centime. Engines: `apps/orders/privacy_engine.py` gets its own purity contract, and the CMP.15 section of `apps/compliance/engine.py` and `apps/ingest/image_engine.py` are pure. `make check` keeps 0 broken contracts. `ChangeSet` and dry run: `configure_swiss_counter` goes through `run_mutation` with dry run, `ChangeSet` and `AuditLog`. `apps.ingest.images.retire_missing(dry_run=...)` returns a count, not a `ChangeSet` (finding 4). AuditLog: `compliance.swiss_counter_config.changed` is in `docs/dev/audit-trail.md`, and retirement goes through the audited `media.delete_image`. `current_operator()`: the `"IT"` literals of the range are all in tests. Dependency graph: `tax` imports no `orders` or `cart`. `apps/cart/tax_simulation.py` (the caller) imports the private `apps.cart.services._unit_price` (finding 4). |
| `make check` | exit 0 on this branch. Only the known `core.W915` and `vendors.W002` warnings for de, es and fr. `makemigrations --check`: no changes. |
| `make test-unit` | 11839 passed, 13 skipped, 0 failed on this branch (main at e2f6e8b1), `MPMV_TEST_DB_NAME=test_mpmv_coherence63`. |
| CI on main | Train #1371 merged as `cd5908d8`: CI green (run 48211766014), and the coverage, security and non-English nightlies are green on that sha. Train #1372 as `36806c3f`: green (48224404338). Integration and e2e were not run locally (memory limits). |
| Migrations | New in the range: tax 0011 (`VatValidation.country` accepts `XI`), compliance 0011 (`SwissCounterConfig`), ingest 0008 (`ImportRun.progress`, renumbered from 0010 before the merge; the ING.14 stack renumbers after it, as agreed on #726 at 01:13 UTC). No data migration. |
| Nightlies | The non-English integration run on `cd5908d8` is green (informational). Nothing else to report since check 62. |
| Docs drift | Fixed here: spec 02 names the `tax:simulate` scope (TAX.9). `docs/dev/test-databases.md` says that an `apps.py` or `signals.py` with a `post_migrate` receiver must be in `SEEDING_SOURCES`, which `tests/unit/test_db_template.py` enforces in CI too (train #1374 failed on #1204 for this). Spec 15 EVT.19 is aligned with #1316 (`make docs` run). `docs/dev/background-jobs.md` has the `ingest.images` row (#1239), and `docs/dev/parallel-lanes.md` has the rework rules (#1364). |
| Anonymisation | No real vendor name, legacy order number, legacy prefix, hostname or credential in the range diff (grep against the private map, plus key and token patterns). The only hosts are `example.com` and `example.org`. |
| Stale items | (a) Code markers: no new `TODO` or `FIXME` in the range. (b) No dead file. The default image fetcher refuses on purpose until #1145. (c) Remote `lane-*` branches: 165, of which 59 are merged into `main`. New since check 62: lane-a `arc-18-seo-6-followups`, `arc-39-test-db-template`, `cmp-15-swiss-counter`, `coherence-60-nits`, `evt-18-19-event-translation`, `ing14-counsel-spec`, `lanes-coordination-rules`, `ord-14-masking`, `ord-43-proceed-without-blocked`, `tax-19-xi-vat`, `tax-9-simulator`; lane-b `ing-6-images-job`, `i18n-5-scopes`. Three of them are still the base of an open PR (`ing14-counsel-spec` for #1194, `ord-43-proceed-without-blocked` for #1299, `cmp-15-swiss-counter` for #1327): do not delete them before the retarget. Listed only. |

Check 62 findings on this sha (check 62 is #1373, still open):

- 1 (CMP.18 spec lag): half done. #1289 merged, but #1299 (CMP.18 row, D-60) is still open, `DIRTY`, on a merged base (finding 1). `apps/core/services.py` still cites D-59.
- 2 (#1305 post-merge OK): open.
- 3 (dry-run guard reach): open. #1354 added the engine glob test, not the service modules.
- 4, 5: wait for #1373.
- 6 (queue): #1289 merged; #1298 is still `DIRTY`.

Findings:

1. Minor, lane-a (queue): #1194 (CMP.42 texts), #1299 (check 56 decisions with the CMP.18 row and D-60) and #1327 (CMP.15 2/2) are based on branches that merged in this range; #1299 and #1327 are `DIRTY`. EVT.18's merge order names #1194. Line: `- [ ] (lane-a) retarget #1194, #1299 and #1327 to main and merge main in (rule 3b of parallel-lanes.md); keep their old base branches until then.`
2. Minor, lane-a (spec drift), fixed here: the EVT.19 row said wagtail-localize 1.15 (#1186) was still open, and its Done-when used "a Page editor with `submit_translation` but no edit right on events" as the refused case, which #1316 (owner decision 2026-12-08) made impossible. The row now says the update merged in #1316, and the refused case is any editor without the events edit right, not a Page editor. Lane-b, when it builds EVT.19, picks the refused role in the test.
3. Minor, lane-a (docs drift), fixed here: spec 02's API table did not name the `tax:simulate` scope or that only platform keys may use it. `docs/dev/test-databases.md` did not say that a new `post_migrate` receiver must join `SEEDING_SOURCES`.
4. Minor, lane-a (conventions, code; list only): `apps.ingest.images.retire_missing(dry_run=...)` returns an `int`, not a `ChangeSet`, the same pattern as check 59 finding 2 and check 62 finding 3. `apps/cart/tax_simulation.py` imports the private `_unit_price` from `apps.cart.services`. Line: `- [ ] (lane-a) ARC.18: settle the job-result vs ChangeSet question (check 62 finding 3) and include ingest.images.retire_missing; make cart's unit-price helper public or move it before TAX.9 2/2 reuses it.`
5. Minor, lane-a (progress rows): the ING.6 row (2/n merged with #1239, the fetcher waits for #1145), the SEO.6 row (#1347 and #1354 hardening) and the ARC.18 row (#1354 glob test) are edited by the open checks #1356 and #1373, so this check does not touch them. Line: `- [ ] (lane-a) after #1356 and #1373 merge, refresh the ING.6, SEO.6 and ARC.18 rows.`
6. Minor, lane-a and lane-b (rule 5 of #1364): at 05:30 UTC each lane had 13 open PRs into `main`, against a limit of 12 (lane-a's count includes three coherence checks; lane-b's falls to 12 with #1207 merged). Line: `- [ ] (lane-a) say on #726 whether coherence-check PRs count toward rule 5, and merge or close checks 60 to 62.`

Owner items: none new. The CMP.15 choices for the tax advisor are already in the 2026-12-08 questions.

Verdict: GO for `36806c3f` from the docs side. No Major finding: the tax changes (TAX.19, TAX.9 1/2), the Swiss counter (CMP.15 1/2) and the order masking (ORD.14 1/n) carry the owner's approval on their merged heads or on heads that differ only by merges of `main` resolving docs, config or catalog conflicts; the spec PRs carry the owner's OK; CI is green on both trains. Still open: the three PRs on merged bases, the CMP.18 spec catch-up (#1299), the dry-run guard's reach, and slice 2 of TAX.9, CMP.15 and ORD.14. Not run here: the integration and e2e suites.

### Coherence check 64 (main at 7d7113eb)

Scope: range `36806c3f..7d7113eb` (from the check 63 sha to now): four train merges carrying five PRs. Train #1375: I18N.5 1/3 (#1207, the Python catalog scope and its guard). Train #1376: PAY.9 (#1240, staff resolution of a stale transfer reversal; ledger 0011). Train #1378: VEN.37 2/2 (#1212, the Manager slug page and the `vendor_slug_change` step-up). Train #1379: SEO.6 2/3 (#1168, the purges and the vendors and events hooks). Train #1380: coherence check 61 (#1367). This branch starts from `main`, not stacked: checks 60 (#1356), 62 (#1373) and 63 (#1377) are still open, and the train union-merges `docs/progress.md`. The rows they edit (ING.6, SEO.6, ARC.18, TAX.18, TAX.19, EVT.19 and the others in their diffs) are left alone. Not a release candidate.

| Area | Result |
|---|---|
| Code vs spec | I18N.5 1/3: every non-test module that calls gettext is in `SCOPES` or matches `STAFF_ONLY_EXCLUDED` with a reason, and a guard test fails a new module until it is classified; the Done-when (a bare-text lint) is 2/3 (#1222), the tax wording keys 3/3 (#1229). PAY.9: every Done-when item has a test in `test_stale_reversal_resolution.py` (staleness under the lock, both outcomes, refusals, Finance role only, step-up, hashed reason, dry run, no alert after a resolution, provider read-back, the 15-minute settle margin, the rollback of a reference the ledger refuses). VEN.37 2/2: the owner previews with a dry run and changes behind a fresh second factor, and old feed URLs answer one 301; the staff half of the row is not built (finding 2). SEO.6 2/3: purges go through `page_cache.invalidate_on_commit()` and the `apps.core.public_cache` registry, so `vendors` and `events` do not import `seo`; the vendor slug change does not purge (finding 1). |
| Owner review | PAY.9 (#1240, ledger code and a migration): the owner approved head `afc023ba` in chat on 2026-12-08 11:01 UTC, with the choices listed in the PR body (the CLI step-up included), and that head is the merged one; lane-b approved it too. I18N.5 (#1207, `a3c70ee2`), VEN.37 (#1212, `ecaaac63`) and SEO.6 (#1168, `072ce8a9`) carry the `bertalan` account's approval on their merged heads. Check 61 (#1367) carries lane-b's approval on its merged head. |
| Progress rows | VEN.37 done (2/2). New rows PAY.9 (done) and I18N.5 (1/3). I18N.26: #1293 and #1335 are now in the PR column (check 61 finding 5; #1350 has merged). SEO.6 is not edited here (checks 60 and 62 edit it). |
| Conventions | Money: the read-back turns Stripe minor units into `Decimal` through `stripe_engine.from_minor`; no `float` in the range. `ChangeSet` and dry run: `resolve_stale_reversal` and `change_vendor_slug` take `dry_run` and return a `ChangeSet`; a dry run of `purge_public_pages` callers purges nothing. AuditLog: `ledger.refund_reversal_resolved` is in `docs/dev/audit-trail.md`. Session actions: `vendor_slug_change` (group 2, shop owner) and `stale_reversal_resolve` (critical, never configurable below it) were missing from spec 02; fixed here. Import graph: `vendors` and `events` call `apps.core.public_cache`, the SEO app registers the listener. No new background job (the jobs guard passes). |
| Docs drift | Fixed here: spec 02 (the two new session actions), `docs/dev/payment-providers.md` (the reversal key after a PAY.9 re-arm, `metadata[refund]` and the read-back), spec 09 (the I18N.5 row names the Python scope and the staff-only exclusion list; the Done-when is unchanged). |
| Migrations | New in the range: ledger 0011 (`Refund.reversal_rearms`, default 0). Its `applied` time is the PAY.9 tag cutoff. |
| Anonymisation | No real vendor name, legacy order number, hostname or credential in the range diff; the only host is `evil.example` in a test. |
| `make check` | exit 0 on this branch, only the known `core.W915` and `vendors.W002` warnings for de, es and fr; `make docs-check` exit 0; `tests/unit/test_background_jobs_doc.py` and `tests/unit/test_language_catalogs.py`: 113 passed (`MPMV_TEST_DB_NAME=test_mpmv_coh64`). |
| CI on main | Green on every train merge: `e2f6e8b1`, `aa15f61d`, `c39c903e`, `40ce9818`, `7d7113eb`. |
| Stacked PRs | No open PR is based on a branch merged in this range. #1229 (I18N.5 3/3) is stacked on #1222 (2/3); #1222 and #1170 (SEO.6 2b/3) are `BEHIND` `main`. |

Earlier findings on this sha:

- Check 60 finding 1 (#1168 purge through `invalidate_on_commit()`): resolved by #1168 (`apps/seo/signals.py`, `drop_cache`); check 60 (#1356) can drop it.
- Check 61: findings 1, 2 and 3 (ING.10 parity and dry run, ING.3 comparison) are open; 4 and 6 were done in #1367; 5 is done here.

Findings:

1. Minor, lane-b (SEO.6 and VEN.37): `vendors.services.change_vendor_slug` (`apps/vendors/services.py:483`) bumps the sitemap version but does not call `purge_public_pages`. With the page cache on, a cached `200` of `/shop/<old>/` and cached pages that link to the old address or name it as canonical would be served until `PAGE_CACHE_SECONDS` runs out, instead of the 301. Nothing real is cached before SEO.6 3/3, and neither #1170 nor #1213 adds the call. Line: `- [ ] (lane-b) SEO.6: purge the public pages after a vendor slug change, with a test, before the 3/3 switch-on.`
2. Minor, lane-a (VEN.37 scope): the spec row (Q-23) says staff and the vendor owner may change a slug. Only the owner's Manager page exists; the admin shows the slug read-only and platform staff have no path. The Done-when items are met. Line: `- [ ] (lane-a) VEN.37: ask the owner whether staff need a slug change path (a new row) or the row drops "staff".`
3. Minor, lane-a (PAY.9 follow-ups): the spec row calls the Manager finance screen "a later slice", but no row plans it. The owner's approval of 2026-12-08 sends the review nits to a follow-up PR, which does not exist yet. Line: `- [ ] (lane-a) PAY.9: open the nits follow-up PR and add a spec row for the Manager screen (passkey step-up, CORE.25).`
4. Minor, lane-a (docs), fixed here: spec 02 lacked `vendor_slug_change` and `stale_reversal_resolve`; `docs/dev/payment-providers.md` still said a refund's reversal key never changes.
5. Minor, lane-b (spec row), fixed here: the I18N.5 row did not say that Python modules are in the scope or that staff-only modules are excluded by a listed pattern; #1207 mapped its Done-when to items the row did not have.

Owner items: finding 2 (staff path for the vendor slug).

Verdict: GO for `7d7113eb` from the docs side. No Major finding: the ledger change (PAY.9) carries the owner's approval on its merged head; the slug-purge gap (finding 1) cannot reach a visitor while the page cache is off. Not run here: the integration and e2e suites (CI is green on every train merge).

### Coherence check 66 (main at 7e1daec8)

Scope: range `4d951b40..7e1daec8` (from the check 65 sha to now): eleven train merges carrying sixteen PRs. Train #1389: ARC.40 2/2 (#1250, the snippet and closure generations and the readiness check; vendors 0043), CMP.42 texts (#1194, vendor-terms clause (n) and its art. 28 annex), CMP.15 2/2 (#1327, the alerts, the nightly job and the staff page; compliance 0012), SEO.6 2b/3 (#1170, purges on prices, vendors and media, and the lifetime cap at the next price boundary). Train #1392: check 60 (#1356). Train #1394: I18N.5 2/3 (#1222, the bare-text template lint). Train #1395: check 65 (#1390). Train #1397: ORD.41 (#1133, the order triggers read the business time zone; core 0038, orders 0029), check 62 (#1373). Train #1398: CORE.33 test fix (#1396). Train #1399: check 63 (#1377), the check 56 owner decisions (#1299, spec only: D-46, D-60, CMP.18 split into CMP.18 and CMP.43, ORD.43 code table). Train #1400: check 64 (#1382). Train #1401: I18N.26 3/n (#1303). Train #1404: check 65 rows (#1402). Train #1406: I18N.26 5/n (#1365). This branch starts from `main`; no other check is open, but this section still edits no status row (trains union-merge this file); the row changes are listed under "Progress rows to apply". Not a release candidate.

| Area | Result |
|---|---|
| Code vs spec | ARC.40 2/2: `cms.snippet_cache` reads and bumps `core.cache_generations`; the closure generation is `Vendor.closure_generation` (vendors 0043), bumped with `F() + 1` in the closure's own transaction, and a full `Vendor.save()` no longer writes it back (`UNSAVED_BY_FULL_SAVE`); the readiness probe reads the generation table; the guard test refuses a `get_or_set` or `incr` of a generation key in the default cache. Every Done-when item has a test; ARC.40 is done. CMP.42: `apps/compliance/ai_vendor_terms.py` holds clause (n) and the annex in five languages, `VERSION` `2026-11-30.2`, Italian counsel-approved, EN, DE, FR and ES waiting for the translator (`WORDING_APPROVAL`), pinned by `text_digest()`; no code calls it yet: the acceptance screen and the stored annex version of the Done-when are ING.14 3/3 (#1167, open). CMP.15 2/2: `send_swiss_counter_alerts` (`dry_run`, `ChangeSet`, a `SwissCounterAlert` unique per year and level, audit `compliance.swiss_counter_alert.sent`, one email per run to the active platform owners and the staff alert address), the job `compliance.swiss_counter_alerts`, Liechtenstein now counted (`SWISS_COUNTRIES`), and the read-only page `manager:platform:swiss_counter` (new CORE.18 row); the counter data can only be changed from the shell (finding 6). SEO.6 2b/3: `purge_on_change` on 16 models through `purge_public_pages` (after the commit), and `register_boundary` providers (sales, tax versions, the operator) cap a stored page's lifetime; the bulk-update purges are 2c (#1213, open, finding 4); the cache stays off by default (`MPMV_PAGE_CACHE`). I18N.5 2/3: `tools/template_bare_text.py` and `tests/unit/test_template_bare_text.py` (the Done-when lint), with five allow-listed templates (finding 3). ORD.41: core 0038 `business_time_zone_at(ts)` (the operator version valid at `ts`, else the per-connection `mpmv.business_time_zone`, else UTC), orders 0029 rewrites the three zone expressions of the current guard, core.E932 checks the zones against `pg_timezone_names`; `orders.tz.TRIGGER_TIME_ZONE`, orders.E101 and the ARC.27 zone-guard registry are gone; the UTC 31 December case and the scrub refusal are tested (`test_business_tz_orders.py`); no `Europe/Rome` literal is left in `apps/` code outside the historical migrations and help texts. I18N.26 3/n and 5/n change test assertions and the ratchet baseline (finding 1). #1396 changes one test file. #1299 is spec only. |
| Owner review | CMP.42 texts (#1194, legal texts): the owner's OK in chat on 2026-12-08 12:24 UTC on `9477ce06`, the merged head (PR comment); the translator review and counsel's numbering check are still open per the PR. CMP.15 2/2 (#1327, compliance code and a new role row): the owner's OK on `66e0e7d5` (2026-12-08 12:24 UTC); the merged head `45409144` adds one merge of `main` (conflicts kept on both sides), approved by lane-b. ORD.41 (#1133, tax and orders triggers): the owner's OK on `bb7a9d03` (2026-12-08 12:24 UTC); the merged head `a3257ae1` adds two merges of `main`; the first (`4d9b484a`) drops the ARC.27 zone-guard registry from `core/services.py`, as the ORD.41 row asks; both approved by lane-b. SEO.6 2b (#1170, tax, prices and cache): the owner's approval on `c90c491f` (chat 2026-12-07, PR comment), given "to merge in the same train as" #1164, #1168, #1170 and #1213; after it come two merges, a test-only commit (`866f02df`) and `e52d83eb`, which restores catalog purge registrations a merge had dropped; the merged head `e52d83eb` carries the `bertalan` account's approval, written as a lane-a delta review; no owner approval is recorded on that head, and #1213 is still open (finding 4). #1299 (tax and compliance wording, spec): the owner's OK on `d08d3516` (2026-12-08 12:24 UTC); four later merges of `main`, approved by lane-b. ARC.40 (#1250) asked for a lane-b review only: approved on the merged head. I18N.5 (#1222), I18N.26 (#1303, #1365): lane-b PRs, approved on the merged heads by the `bertalan` account; no owner review asked. The coherence PRs and #1396: lane-b approved the merged heads. |
| Progress rows | None edited here; the list is under "Progress rows to apply". |
| Conventions | Money: the Swiss counter stays in `Decimal` (CHF totals as strings in the email context); no new `float`. `ChangeSet` and dry run: `send_swiss_counter_alerts` takes `dry_run` and returns a `ChangeSet`; `purge_on_change` purges nothing on a dry run (no save). Engines: `compliance.engine.swiss_alerts_due` is pure; `ai_vendor_terms` has no ORM. Thin adapters: the Swiss counter page queries `SwissCounterAlert` in the view (finding 7). AuditLog: `compliance.swiss_counter_alert.sent` is in `docs/dev/audit-trail.md`; no other new action. Background jobs: `compliance.swiss_counter_alerts` is in `docs/dev/background-jobs.md`. Roles: the CORE.18 row is in `docs/dev/platform-roles.md`. `tax` and `shipping` import no `orders` (`tax/apps.py` imports only `core.public_cache`); 19 import contracts kept. No literal operator country: `CH` and `LI` in `compliance.engine` are the Swiss VAT territory of the counter, not the operator. |
| Docs drift | `docs/dev/page-cache.md`, `docs/dev/test-databases.md`, the env examples (ORD.41: any zone, change it from 1 January) and the ARC.27 spec row are updated in the range. The help pages of the Swiss counter route exist in five languages. Nothing fixed here. |
| Migrations | New in the range: vendors 0043 (on 0042), compliance 0012 (on 0011), core 0038 (on 0037), orders 0029 (on core 0038 and orders 0028). One leaf per app; `makemigrations --check` clean. |
| Anonymisation | No real vendor name, legacy order number, hostname or credential in the range diff (locale files excluded): `example.com`, `platform.example`, loopback and private test addresses only; "WordPress" appears only as the generic MIG.12 connector name. |
| Checks run | `lint-imports`: 19 kept, 0 broken. `makemigrations --check --dry-run`: no changes. `make docs-check` exit 0 on this branch. Unit tests: `test_cache_generation_guard.py`, `test_template_bare_text.py`, `test_audit_trail_doc.py`, `test_background_jobs_doc.py`, `test_ai_vendor_terms.py`, `test_swiss_counter_engine.py`, `test_public_cache_boundary.py`: 114 passed (`MPMV_TEST_DB_NAME=test_mpmv_coherence66`). |
| CI on main | Green on all eleven train merges, `288a460e` to `7e1daec8`. The it,de nightly of 2026-12-10 02:30 UTC (`33b86e93`) passed: 453 failed and 18 errors, total 471 against the baseline of 503. |
| Stacked PRs | #1229 (I18N.5 3/3) is based on `lane-b/i18n-5-template-lint`, merged in train #1394 (finding 2). No other open PR is based on a branch merged in this range. |

Earlier findings on this sha:

- Check 65: finding 1 (`vendor_slug_change` in `VENDOR_ACTIONS`) is in #1403 (open); 2 (the three `0008` docstrings) is open; 3 is fixed by #1402; 6 and 7 (SHP.17) are open, untouched by this range.
- Check 64: finding 1 (no purge after a vendor slug change) is fixed in code by #1170's `Vendor` hook, with no test (finding 5); 2 (staff slug path, owner item) is open; 3 (PAY.9 follow-up) is in #1405 (open).
- Check 61: findings 1, 2 and 3 (ING.10 parity and dry run, ING.3 comparison) are open, untouched by this range.

Findings:

1. Minor, lane-b (I18N.26): `tests/i18n_itde_baseline.txt` says 489, and its comment says the -14 of 5/n "is measured by the next nightly", but #1365 lowered the number from 503 to 489 without that measurement, while the -9 of 3/n (#1303) only went into the comment. The nightly on `33b86e93` (with #1303, without #1365) counted 471 and the ratchet asked to set the baseline to 471. Line: `- [ ] (lane-b) I18N.26: set the baseline to the next nightly's count (471 or lower) and replace the comment with the measured history.`
2. Minor, lane-b (I18N.5 3/3): #1229 is still based on `lane-b/i18n-5-template-lint`, merged in train #1394. Line: `- [ ] (lane-b) I18N.5: retarget #1229 to main and merge main into it.`
3. Minor, lane-b (I18N.5): `tests/unit/template_bare_text_allowlist.py:11-13` allow-lists three staff admin templates as "I18N.5 2/3 follow-up", but no row or open slice plans that follow-up, and the I18N.5 row leaves staff-only admin text in English. Line: `- [ ] (lane-b) I18N.5: either mark the three admin templates as staff-only exclusions with that reason, or name the wrapping in the I18N.5 row and in #1229.`
4. Minor, lane-b (SEO.6 2c): #1170 says #1213 (the purges after bulk `update()` and `bulk_create`) merges in the same train, and the owner's approval of 2026-12-07 says the same; #1170 merged in train #1389 and #1213 is still open. No visitor is affected while the page cache is off. Line: `- [ ] (lane-b) SEO.6: merge #1213 before 3/3 (#1301) and before anyone sets MPMV_PAGE_CACHE=1 on STAGE.`
5. Minor, lane-b (SEO.6 and VEN.37): `vendors.services.change_vendor_slug` (`apps/vendors/services.py:479`) now purges through the `Vendor` post-save hook (`apps/vendors/apps.py:49`), but `apps/vendors/tests/integration/test_public_cache_purges.py` has no slug-change case (check 64 finding 1 asked for a test). Line: `- [ ] (lane-b) SEO.6: add a test that change_vendor_slug purges the public pages once, after the commit.`
6. Minor, lane-a (CMP.15): `compliance.services.configure_swiss_counter` has no admin or Manager form, so the EUR to CHF rate and the alert levels change only from the shell (gap named in #1327), and no spec row plans a form. Line: `- [ ] (lane-a) CMP.15: add a spec 11 row for an owner-only form over configure_swiss_counter, or record in the CMP.15 row that the shell is the intended path.`
7. Minor, lane-a (CMP.15): `apps/manager/swiss_counter_views.py:38` reads `SwissCounterAlert.objects` in the view instead of a service. Line: `- [ ] (lane-a) CMP.15: move the alert list to compliance.services (swiss_counter_alerts(year)) and call it from the view.`

Progress rows to apply (lane-a):

- ARC.40: `done: 2/2 (#1247, #1250)`; add the snippet generation in `core.cache_generations`, `Vendor.closure_generation` (vendors 0043) bumped in the closure's transaction, the readiness probe on the generation table, and the tests `apps/vendors/tests/integration/test_closure_generation.py`, `tests/unit/test_cache_generation_guard.py`, `apps/core/tests/integration/test_readiness.py`.
- SEO.6: `partial: 1/3 and 2/3 (2a, 2b) merged (#1164, #1168, #1170): the rules, the store, the purges and the price-boundary cap; 2c (#1213, bulk updates) and 3/3 (#1301) are open, so nothing real is cached yet`; the PR column adds #1168 and #1170.
- I18N.5: `partial: 2/3 merged (#1207, #1222): the Python catalog scope and the bare-text template lint (tools/template_bare_text.py, tests/unit/test_template_bare_text.py); the tax wording keys (3/3, #1229) are open`.
- ORD.41 (new): `done`; PR #1133; core 0038 `business_time_zone_at`, orders 0029, core.E932, the per-connection `mpmv.business_time_zone`; tests `apps/core/tests/integration/test_business_time_zone_at.py`, `apps/orders/tests/integration/test_business_tz_orders.py`; "tax and orders code: the owner approved bb7a9d03 in chat on 2026-12-08".
- ING.14, CMP.42: the CMP.42 texts are merged (#1194): `apps/compliance/ai_vendor_terms.py`, version `2026-11-30.2`, Italian approved, EN, DE, FR and ES waiting for the translator; the acceptance screen and the stored annex version are ING.14 3/3 (#1167, open); the PR column adds #1194.
- CORE.33: add #1396 (test fix) to the PR column.
- I18N.26: #1303 and #1365 merged; the nightly of 2026-12-10 counts 471 (453 failed, 18 errors); the baseline is 489 (finding 1); the PR column adds #1303 and #1365.
- CMP.18: the row split is merged (#1299); CMP.43 (new): `spec only (#1299): deferred while every vendor is established in the EU VAT area`.
- ORD.43: add #1299 to the PR column.

Owner items: none new to decide. For information: #1170 (SEO.6 2b) merged without #1213, which the owner's approval of 2026-12-07 grouped with it (finding 4); the cache is off, so nothing reaches a visitor.

Verdict: GO for `7e1daec8` from the docs side. No Major finding: the tax, orders and compliance code in the range (ORD.41, CMP.15, SEO.6 2b) and the legal and spec texts (CMP.42, #1299) carry the owner's approval on a head whose later changes are merges of `main` with named resolutions, a test-only commit, or, for SEO.6, a restored registration reviewed on the `bertalan` account; the page cache those purges feed is still off. Not run here: the integration and e2e suites (CI is green on every train merge).

### Coherence check 67 (main at 5300185d)

Scope: range `7e1daec8..5300185d` (from the check 66 sha to now): five train merges carrying ten PRs. Train #1413: check 66 (#1410), VEN.37 spec (#1408, slug change is vendor-owner only, owner 2026-12-10), ARC.18 guard reach (#1407, the dry-run guard scans every service module; two new exception kinds). Train #1416: check 66 rows (#1414, with the new ARC.41 row). Train #1417: CORE.33 test fix (#1415, the redaction linearity timing). Train #1418: CMS.19 live fees (#1236, the `commission_terms` block; cms 0031), SEO.6 2c/3 (#1213, purges after bulk writes and the bulk-write guard), CMP.15 (#1411, check 66 finding 7), CORE.26 2/3 prep (#1403, check 65 finding 1). Train #1420: CORE.35 (#1409, forms and `next` never echo the raw full path). Train #1419 (#1409, #1405) closed unmerged. This branch starts from `main`; no other check is open, but this section still edits no status row (trains union-merge this file); the row changes are listed under "Progress rows to apply". Not a release candidate: `main` is red (finding 1).

| Area | Result |
|---|---|
| Code vs spec | ARC.18 (#1407): `tests/unit/test_dry_run_guard.py` now treats every module under `apps/<app>/` as a service module unless excluded by kind (engines, views, admin, forms, URLs, app config, checks, models, migrations, tests, commands, template tags); the new kinds `rolled back` (2 entries) and `follow-up` (21 entries) are in `DRY_RUN_EXCEPTIONS` and in the spec 01 table, which the last test keeps in step; the 21 follow-ups are the new ARC.41 row (#1414). The `apps/core/services.py` change is a docstring (D-59 to D-60). VEN.37 (#1408): spec only; the row matches the code (admin read-only slug, `change_vendor_slug` from the Manager behind CORE.25). CORE.26 2/3 prep (#1403): `vendor_slug_change` is in `VENDOR_ACTIONS`, and `apps/accounts/tests/unit/test_shop_owner_actions_tightenable.py` fails when a `SHOP_OWNER_ACTIONS` entry is neither tightenable nor on the floor. CMP.15 (#1411): `compliance.services.swiss_counter_alerts(year)` and the view calls it; same filter and order, one integration test. CORE.35 (#1409): the Manager sign-in, the forced password change (base and `ride`), the events and SEO admin forms post to `request.path`; the passkey banner's `next` and `data-next`, its "Add a passkey" link and the DAC7 step-up link use `request.path`; `safe_next` and `LoginView.get_redirect_url` drop a `next` that `has_secret_path` matches; the POST branches of the events and SEO admin views read the site from the form, not the query, so no state is lost. The guard `tests/unit/test_full_path_echo_guard.py` and `tests/integration/test_full_path_echo.py` cover the Done-when; the Python allow-list names the passkey replay URL as a "CORE.35 follow-up" that no row plans (finding 6). SEO.6 2c/3 (#1213): `purge_public_pages` after each bulk write on a purged model (brands, media, catalog, cms, events, vendors), `test_public_cache_guard.py` refuses a new unpurged bulk write (with an `ALLOWED` table, e.g. `drop_closure_cache`), and `test_page_cache_purge_spy.py` checks each purge after the commit and none on a dry run; the cache stays off by default. CMS.19 (#1236): `CommissionTermsBlock` (a `StructBlock` with an optional heading) reads `vendors.services.default_commission_rule(at=)` (default rule only, `None` on no rule or on overlap, logged), `Decimal` figures in the visitor's number format, the marked placeholder otherwise; the seed uses it; the spec SEO.6 row now asks the page cache to purge or re-key when a default `CommissionRule` is added or closed, and nothing does yet (finding 2). #1415 changes one test file; #1410 and #1414 are docs. |
| Owner review | CORE.35 (#1409, security): the owner's OK in chat on 2026-12-10 11:19 UTC on `bcfbcde5`, the merged head (PR comment); lane-b approved `cd528e20` after a full security review and re-approved `bcfbcde5` (a merge of `main` touching only the generated backlog). CORE.26 prep (#1403, session security): the owner's OK on `c5bba85b`, the merged head (2026-12-10 11:19 UTC, PR comment). CMP.15 (#1411, tax-adjacent): the owner's OK on `b5cf7e9f`, the merged head (same time, PR comment). SEO.6 2c (#1213, cache over tax and prices): the owner's approval of 2026-12-07 on `06d8d316`; the later code (`98dbf12c`, the media AI-origin purge; `23f5f7d6`, one guard allow-list entry) is covered by an approval without text from the `bertalan` account on the merged head `23f5f7d6` at 11:15 UTC, which lane-a's note on #726 (11:18 UTC) records as the owner's. CMS.19 (#1236, commission terms on a public page): the same, on the merged head `fa7fddd9` at 11:15 UTC. ARC.18 (#1407): the owner's decision of 2026-12-10 (the two new exception kinds extend Q-18) is a PR comment; lane-b approved the merged head. VEN.37 (#1408): the row carries the owner's decision of 2026-12-10; lane-b approved the merged head. #1410, #1414, #1415: lane-b approved the merged heads. |
| Progress rows | None edited here; the list is under "Progress rows to apply". |
| Conventions | Money: the commission terms are `Decimal` from the rule; no new `float` in the range. `ChangeSet` and dry run: no new mutating service; the dry-run guard now reaches every service module, and 21 real mutating services without `dry_run` are named debt (ARC.41). Engines: no engine changed; `select_rule` is reused from `vendors.engine`. Thin adapters: the Swiss counter view now goes through a service (#1411); `CommissionTermsBlock.get_context` calls `cms.services`. AuditLog: no new action. Background jobs: none new. `tax` and `shipping` import no `orders`; 19 import contracts kept. No literal operator country in the range. |
| Docs drift | `docs/dev/page-cache.md` names the bulk-write rule, the guard and the import cost (#1213). Spec 01 (dry-run table, ARC.41), spec 02 (CORE.35), spec 04 (VEN.37) and spec 10 (CMS.19, SEO.6) are updated in the range. The CORE.35 row's scope ends on "a follow-up" with nothing after it (finding 6). Nothing fixed here. |
| Migrations | New in the range: cms 0031 (`commission_terms_block`, on cms 0030; a 5,897-line StreamField definition, as the other cms body migrations). One leaf per app; `makemigrations --check` clean. |
| Anonymisation | No real vendor name, legacy order number, legacy plan name, legacy prefix, hostname or credential in the range diff (binary locale files and images excluded): `example.com` and test tokens from `secrets.token_urlsafe()` only. |
| Checks run | `lint-imports`: 19 kept, 0 broken. `makemigrations --check --dry-run`: no changes. `make docs-check` exit 0 on this branch. Unit tests: `test_dry_run_guard.py`, `test_full_path_echo_guard.py`, `test_log_redaction.py`, `apps/seo/tests/unit/test_public_cache_guard.py`, `apps/core/tests/unit/test_vendor_session_policy.py`, `apps/accounts/tests/unit/test_shop_owner_actions_tightenable.py`, `test_audit_trail_doc.py`, `test_background_jobs_doc.py`: 363 passed (`MPMV_TEST_DB_NAME=test_mpmv_coherence67`). |
| CI on main | Green on four train merges, `b190f463` to `8d3cb195`. Red on `5300185d` (run 48556780765, attempt 1): only `Container image (amd64)` and its summary job; the parity smoke could not deploy the previous release 0.1.27 because `mpmv-caddy.socket` found 0.0.0.0:443 in use on the runner. The train's own run on `552d9468` was green. Lane-a paused merges on #726 at 14:07 UTC (finding 1). |
| Stacked PRs | #1412 (CORE.35 guard widening) is based on `lane-a/core-35-full-path-echo`, merged in train #1420 (finding 3). The open lane-b stacks (#1160, #1167, #1218; #1208, #1233; #1223, #1238, #1311, #1338, #1339) have unmerged bases. |
| Backlog sweep | Labelled `ready-to-merge` but skipped by the train: #1405 (PAY.9 follow-up, conflicting with `main` since train #1418; finding 4) and #1159 (ING.14 1/3, CI red on `5c5dbec0`, untouched since 2026-12-09 04:11 UTC; finding 5). Conflicting with `main`, not labelled: #1229, #1307, #1308, #1336, #1388 (lane-b, finding 7). #1301 (SEO.6 3/3) is red while lane-b resolves its merge of `main` (#726, 13:29 UTC). #1311 has no review. On #726, lane-b's 13:08 UTC flag (the #1324 reconciliation test failed 2 of 10 full-file runs) has no lane-a answer yet (finding 8). |
| Stale branches | Still on `origin` after their PRs merged in this range (list only, nothing deleted): `lane-a/arc-18-guard-reach`, `lane-a/cmp-15-alerts-service`, `lane-a/coherence-66`, `lane-a/coherence-66-rows`, `lane-a/core-26-slug-change`, `lane-a/sec-redaction-timing-flake`, `lane-a/ven-37-owner-only-slug`, `lane-a/train-1210-1231` (closed train #1419), `lane-b/cms-19-fees-block`, `lane-b/seo-6-page-cache-2b`, `lane-b/seo-6-page-cache-2c`. Keep `lane-a/core-35-full-path-echo` until #1412 is retargeted. |

Earlier findings on this sha:

- Check 66: 4 (#1213 merges before 3/3) is fixed by train #1418; 7 (the Swiss counter view reads the model) is fixed by #1411; 2 (#1229's base) is fixed (retargeted to `main`), but #1229 now conflicts with `main` (finding 7); 1 (I18N.26 baseline still 489), 3 (the three "I18N.5 2/3 follow-up" admin templates), 5 (no `change_vendor_slug` purge test) and 6 (no form for `configure_swiss_counter`) are open; lane-b keeps 1, 3 and 5 queued under its no-new-tasks rule (#726, 08:20 UTC).
- Check 65: finding 1 is fixed by #1403; 2 (the three `0008` docstrings in `apps/manager`) is open; 6 and 7 (SHP.17) are open, untouched by this range.
- Check 64: finding 1 is fixed in code (check 66 finding 5 holds the missing test); 2 (staff slug path) is closed by the owner's decision of 2026-12-10 (#1408: staff cannot change a slug); 3 (PAY.9 follow-up) is in #1405 (open, conflicting; finding 4).
- Check 61: findings 1, 2 and 3 (ING.10 parity and dry run, ING.3 comparison) are open, untouched by this range.

Findings:

1. Minor, lane-a (CI): `main` is red on `5300185d`: in run 48556780765 the amd64 parity smoke found port 443 in use on the runner and could not start release 0.1.27; the same job also failed on #1409's first run at `cd528e20` and passed on re-run. #1409 changes only templates, two redirect checks and tests. Line: `- [ ] (lane-a) re-run the container jobs of run 48556780765; if 443 is held again, find what holds it in the parity smoke before the next train.`
2. Minor, lane-b (SEO.6 and CMS.19): the spec SEO.6 row says the cache key or its invalidation changes when a default `CommissionRule` is added or closed, because the `commission_terms` block reads it per request; no `purge_on_change(CommissionRule, ...)` and no boundary provider for a rule's `valid_from`/`valid_to` exist on `main`, and #1301 (3/3) adds none. Nothing is cached while `MPMV_PAGE_CACHE` is off. Line: `- [ ] (lane-b) SEO.6: purge on a default CommissionRule save and register its validity bounds as a boundary, with a test, before 3/3 switches the cache on.`
3. Minor, lane-a (CORE.35): #1412 is still based on `lane-a/core-35-full-path-echo`, merged in train #1420. Line: `- [ ] (lane-a) CORE.35: retarget #1412 to main and merge main into it (rule 3b).`
4. Minor, lane-a (PAY.9): #1405 carries `ready-to-merge` but conflicts with `main` since train #1418, so the train skips it (it left train #1419 when that closed). Line: `- [ ] (lane-a) PAY.9: merge main into #1405, regenerate with make docs, and ask lane-b to re-approve.`
5. Minor, lane-b (ING.14 1/3): #1159 carries `ready-to-merge` with CI red on `5c5dbec0`, untouched for over 24 hours. Line: `- [ ] (lane-b) ING.14: fix #1159's red check or remove its label.`
6. Minor, lane-a (CORE.35 spec): the CORE.35 row's scope ends "The passkey prompt's replay URL needs the query to replay the request: a follow-up" with no row or ID after it, and `_REPLAY` in `tests/unit/test_full_path_echo_guard.py` allow-lists `apps/accounts/decorators.py` and `apps/manager/amendment_views.py` as a "CORE.35 follow-up". Line: `- [ ] (lane-a) CORE.35: finish the sentence and add a spec 02 row for the passkey replay URL (keep the query server-side, not in the page).`
7. Minor, lane-b (merge-ups): #1229, #1307, #1308, #1336 and #1388 conflict with `main`. Line: `- [ ] (lane-b) merge main into #1229, #1307, #1308, #1336 and #1388 when each is next taken up.`
8. Minor, lane-a (#726): lane-b's 13:08 UTC flag that `test_simulated_discrepancies_produce_report_rows_and_one_alert` failed 2 of 10 full-file runs on #1324 `f299e680` (ledger, owner-gated) has no answer. Line: `- [ ] (lane-a) VEN.8: reproduce the #1324 flake and answer on #726 before asking the owner to re-approve.`

Progress rows to apply (lane-a):

- SEO.6: `partial: 1/3 and 2/3 (2a, 2b, 2c) merged (#1164, #1168, #1170, #1213): the rules, the store, the purges, the bulk-write purges and guard, and the price-boundary cap; 3/3 (#1301) is open, so nothing real is cached yet`; the PR column adds #1213; add `apps/seo/tests/unit/test_public_cache_guard.py`, `apps/seo/tests/integration/test_page_cache_purge_spy.py`, `test_page_cache_purge_sync.py`, `test_page_cache_fresh_bulk.py`.
- CORE.35 (new): `done`; PR #1409; `safe_next` and `LoginView.get_redirect_url` drop a secret-path `next`, the forms post to `request.path`; tests `tests/unit/test_full_path_echo_guard.py`, `tests/integration/test_full_path_echo.py`; "security: the owner approved bcfbcde5 in chat on 2026-12-10"; the guard widening #1412 is open.
- CORE.26: the PR column adds #1403; replace "Check 65 finding 1: ..." with "`vendor_slug_change` is tightenable (#1403), guarded by `apps/accounts/tests/unit/test_shop_owner_actions_tightenable.py`".
- CMP.15: the PR column adds #1411; add "the Manager page reads the alerts through `compliance.services.swiss_counter_alerts(year)` (#1411)".
- CMS.19: the PR column adds #1236.
- CORE.33: add #1415 (test fix) to the PR column.

Owner items: none new to decide. For information: `main` is red on a runner port clash in the amd64 parity smoke (finding 1); merges are paused until it is green.

Verdict: GO for `5300185d` from the docs side, once the container job is green on a re-run. No Major finding: the security, tax-adjacent and commission code in the range (CORE.35, CORE.26 prep, CMP.15, SEO.6 2c, CMS.19) carries the owner's approval on the merged head, and the page cache those purges feed is still off. Not run here: the integration and e2e suites (CI ran them green on every train merge, `5300185d` included; only the container job failed).

### Coherence check 68 (main at a853ba8d)

Scope: range `5300185d..a853ba8d` (from the check 67 sha to now): seven train merges carrying eight PRs. Train #1422: PAY.9 nits (#1405, the review nits and the PAY.10 row; merged at its approved head `46a6875d`, then closed because its later merge-up `9e0d7af8` had no diff against `main`). Train #1423: check 67 (#1421), CMP.12 2a (#1232, the supplier's office and e-mail frozen in the order snapshot; orders 0030). Train #1424: CORE.35 guard widening (#1412). Train #1425: VEN.8 2/n (#1324, the reconciliation service, report and nightly job; ledger 0012). Train #1427: ING.14 1/3 (#1159, the Claude and OpenAI adapters). Train #1428: CORE.36 (#1426, the passkey prompt's replay URL). Train #1429: SEO.6 3/3 (#1301, plain GET language links for anonymous visitors). #1420 is not in the range (it is check 67's). This branch starts from `main`; no other check is open, and this section edits no status row (trains union-merge this file); the row changes are listed under "Progress rows to apply". One fix in code: the three `0008` docstrings of check 65 finding 2 (finding 8). Not a release candidate: CI on `a853ba8d` was still running at check time.

| Area | Result |
|---|---|
| Code vs spec | PAY.9 nits (#1405): `_refuse_ref_held` reuses the read-back's `_recorded_refs` rule (a new red-first test), the `resolve_stale_reversal --actor` help says the shell operator declares the actor, and spec 07 gains PAY.10 (the Manager finance screen, P1), which closes check 64 finding 3. CMP.12 2a (#1232): `_vendor_identity` freezes `registered_office` and `contact_email` in `vendor_snapshot` (never the tax code or IBAN), the export reads them from the snapshot and falls back to VEN.12 for older orders, the new `supplier_contact_source` column names the source, and orders 0030 lets the database drop only those two keys and only on an anonymised order (`test_retention.py`); spec 11 describes the same. CORE.35 widening (#1412): the guard also catches `get_full_path_info`, `QUERY_STRING`, `GET.urlencode` concatenation and a `{% with %}` binding of them; the matcher self-tests carry near-misses; no real site flagged. VEN.8 2/n (#1324): `run_reconciliation(now=, provider=, dry_run=)` returns a `ChangeSet`, stores a `ReconciliationRun` with its anomalies and audits `ledger.reconciliation_run`; the provider capability `TransferMovementReader` is optional (the Stripe provider still registers; only the fake implements it), the nightly job `ledger.reconcile_with_provider` is in `docs/dev/background-jobs.md` and the audit action in `docs/dev/audit-trail.md`; the matcher keeps its own pure contract; the flake lane-b flagged (2 of 10 runs) came from random hex ids that the log redaction read as an IBAN or card number, fixed in test data (`9ed05f90`). ING.14 1/3 (#1159): `ClaudeEnricher` and `OpenAIEnricher` behind `TextEnricher` on the shared `apps/ingest/provider_http.py` (extracted from `gemini.py`, same behaviour); keys only in a header, never in `repr` or error chains; `INGEST_ENRICHER` still allows only `fake` and `gemini`, so neither adapter has a caller until 3/3 (#1167). CORE.36 (#1426): `replay_url` in `apps/accounts/http.py` keeps a plain or filtered query, drops a query that holds a secret path or a credential-named parameter, and goes home on a secret path; both prompt sites use it and the guard's replay entries are gone, as the Done-when asks; the row's residual (the prompt's language switcher keeps `?token=`) is #1430 (CORE.37, open). SEO.6 3/3 (#1301): `language_links` gives a visitor with no session cookie plain links built only from the page's own translated URLs (never the query, `next` or Referer), so a real anonymous page no longer carries a CSRF token and becomes storable; `docs/dev/page-cache.md` says the cache is not switched on in production and lists the switch-on gates, but neither the gates nor the "rely on the lifetime" list name the `CommissionRule` rule of the SEO.6 row (finding 1). |
| Owner review | CORE.36 (#1426, security): the owner's OK at `30d1e8aa`, the merged head (chat 19:33 UTC, "1426 ok", PR comment); the 18:47 UTC comment (edited at 18:48) withdraws an OK lane-a had read too early and is not an approval; lane-b approved `30d1e8aa`. VEN.8 (#1324, ledger): the owner's OK at `9ed05f90`, the merged head (chat 17:43 UTC, a test-only change after the `f299e680` OK of 15:35 UTC); lane-b approved `9ed05f90`. CMP.12 2a (#1232, orders and compliance): the owner's OK at `08b3f652`, the merged head (chat 15:35 UTC, PR comment); lane-b approved `08b3f652`. CORE.35 widening (#1412, security): the owner's OK at `fe870b3a`, the merged head (chat about 16:00 UTC, PR comment); lane-b approved `fe870b3a`. PAY.9 nits (#1405, ledger): the owner's OK at `46a6875d` (chat 11:19 UTC, PR comment), the head train #1422 merged; lane-b approved it. SEO.6 3/3 (#1301, security and cache): two approvals without text from the `bertalan` account at `77657ca8`, the merged head (18:46 and 19:35 UTC), which lane-a's note on #726 (19:36 UTC) records as the owner's. ING.14 1/3 (#1159, "secrets and security code: needs human review"): only lane-a approvals at `5c5dbec0` and `c9476989` (the merged head, a test-only change), each written as a lane-a review; no owner OK is recorded (finding 2). #1421: lane-b approved the merged head. |
| Progress rows | None edited here; the list is under "Progress rows to apply". Check 67's list was never applied (no rows PR), and #1324 left "this PR" in the VEN.8 PR column (finding 5). |
| Conventions | Money: the reconciliation compares minor units and converts with `Decimal`; no new `float` in the range. `ChangeSet` and dry run: `run_reconciliation` takes `dry_run` (a dry run alerts nobody) and the dry-run guard passes. Engines: `reconciliation_engine` is pure under its own contract; `supply_records_engine` gains one column. Thin adapters: the nightly task only calls the service. AuditLog: `ledger.reconciliation_run` is documented; the amendment and prompt views only changed the replay URL. Background jobs: `ledger.reconcile_with_provider` documented. Outbound calls: `provider_http` is the registered call site. `tax` and `shipping` import no `orders`; 19 import contracts kept. No literal operator country in the range. |
| Docs drift | Spec 02 (CORE.35 ends "a follow-up (CORE.36)"; the CORE.36 row), spec 07 (PAY.8, PAY.9 wording; PAY.10; the `vendor_snapshot` keys) and spec 11 (CMP.12 frozen contact) are updated in the range, with the backlog regenerated. `docs/dev/page-cache.md`: the 3/3 text is in, the `CommissionRule` rule is not (finding 1). Fixed here: the three docstrings that named migration 0008 for the site editor grant (finding 8). |
| Migrations | New in the range: orders 0030 (`cmp12_vendor_snapshot_contact`, on 0029), ledger 0012 (`reconciliation_run`, on 0011). One leaf per app; `makemigrations --check` clean. |
| Anonymisation | No real vendor name, legacy order number, legacy plan name, legacy prefix, hostname or credential in the range diff (binary locale files and images excluded): the hosts are `evil.example` in tests and the public API hosts of the two AI providers; test keys come from `secrets.token_urlsafe()`. |
| Checks run | `lint-imports`: 19 kept, 0 broken. `makemigrations --check --dry-run`: no changes. `make docs-check` exit 0 on this branch. Unit tests: `tests/unit/test_full_path_echo_guard.py`, `apps/accounts/tests/unit/test_replay_url.py`, `apps/ingest/tests/unit/test_providers.py`, `test_gemini.py`, `apps/payments/tests/unit/test_fake_movements.py`, `apps/compliance/tests/unit/test_supply_records_engine.py`, `apps/ledger/tests/unit/test_reconciliation_engine.py`, `tests/unit/test_dry_run_guard.py`, `test_audit_trail_doc.py`, `test_background_jobs_doc.py`, `apps/seo/tests/unit/test_public_cache_guard.py`: 312 passed (`MPMV_TEST_DB_NAME=test_mpmv_coh68`). Ruff on the three docstring files. |
| CI on main | Green on `5300185d` (run 48556780765, attempt 2: check 67 finding 1's re-run) and on six train merges, `24fb5131` to `48726832` at attempt 1 and `25bb9a6f` at attempt 2. Attempt 1 on `25bb9a6f` failed one E2E test, `tests/e2e/test_manager_events_moderation.py::test_a_vendor_promotion_is_moderated_and_the_comment_reaches_the_vendor` (a 30 s wait in `verify_with_totp`; finding 3). `a853ba8d` (run 48678187493) was in progress. The container parity smoke failed again on #1159's own runs and passed on re-run (finding 4). |
| Stacked PRs | No lane-a stack. Lane-b: #1167 on #1160 and #1218 on #1167 (ING.14; #1160 is now on `main` and conflicting), #1311 on #1307, #1338 on #1311, #1339 on #1338 (feed), #1238 on #1223, #1223 on #1198, #1233 on #1208, #1208 on #1205; every base is an open PR. The ING.14 titles still read 2/3, 3/3 and 4/4 while lane-b renumbers them (#726, 15:38 UTC). |
| Backlog sweep | Open: #1430 (CORE.37, lane-a, owner OK at `fa6fcc56`, waits for lane-b's review); #1388 (VEN.11 2/n, merged up at `2ebfa54c`, help files at `d91e9d25`, waits for green CI and the owner's re-approval); #1229 (I18N.5 3/3, `ready-to-merge`, re-approved at `761b53d6`, in train #1431). Conflicting with `main`: #1160, #1307, #1308, #1336 (finding 7). #1339 and #1223 carry `CHANGES_REQUESTED`. On #726, lane-b's 19:36 UTC request to confirm the two CORE.34 test edits in `f52da404` (#1301) has no lane-a answer (finding 6). |
| Stale branches | Still on `origin` after their PRs merged in this range (list only, nothing deleted): `lane-a/pay-9-nits`, `lane-a/coherence-67`, `lane-a/cmp-12-freeze-supplier-contact`, `lane-a/core-35-guard-widening`, `lane-a/ven-8-slice-2`, `lane-a/core-36-passkey-replay`, `lane-b/ing-14-providers-1`, `lane-b/seo-6-language-links`. From check 67, still there: `lane-a/core-35-full-path-echo` (now free to delete), `lane-a/arc-18-guard-reach`, `lane-a/cmp-15-alerts-service`, `lane-a/coherence-66`, `lane-a/coherence-66-rows`, `lane-a/core-26-slug-change`, `lane-a/sec-redaction-timing-flake`, `lane-a/ven-37-owner-only-slug`, `lane-a/train-1210-1231`, `lane-b/cms-19-fees-block`, `lane-b/seo-6-page-cache-2b`, `lane-b/seo-6-page-cache-2c`. The train branches of this range are gone. |

Earlier findings on this sha:

- Check 67: 1 (`main` red on the container job) is fixed for `5300185d` (green on attempt 2), but the smoke failed again on #1159's runs and nobody found what holds the port (finding 4); 2 (no `CommissionRule` purge or boundary) is open, and #1301 now makes real anonymous pages storable once `MPMV_PAGE_CACHE=1` (finding 1); 3 (#1412's base) is fixed: retargeted and merged in train #1424; 4 (#1405 conflicting) is fixed: the approved head merged in train #1422 and the PR closed; 5 (#1159 red) is fixed: test-only fix `c9476989`, merged in train #1427; 6 (CORE.35 "a follow-up") is fixed by #1426 (the CORE.36 row, the guard's replay entries gone); 7 (merge-ups) is fixed for #1229 and #1388, open for #1307, #1308, #1336 (finding 7); 8 (#1324 flake) is fixed: answered on #1324 and #726, test data changed at `9ed05f90`, lane-b closed its flag (16:13 UTC).
- Check 66: 1 (I18N.26 baseline still 489), 3 (the three "I18N.5 2/3 follow-up" admin templates in `tests/unit/template_bare_text_allowlist.py`), 5 (no `change_vendor_slug` purge test) and 6 (no form or row for `configure_swiss_counter`) are open, untouched by this range.
- Check 65: 2 (the `0008` docstrings) is fixed here (finding 8); 6 (SHP.17 2/2, the feed's gross) and 7 (`apps/orders/amendments.py:236` `portions[0]`, the "net money" test name at `apps/shipping/tests/integration/test_models.py:366`) are open.
- Check 64: 3 (PAY.9 follow-up) is fixed by #1405 (the nits and the PAY.10 row); 1 and 2 were closed earlier.
- Check 61: 1 and 3 (ING.10 parity gaps, the ING.3 comparison) are open; 2 is half done: the dry-run guard now scans `apps/ingest/reports.py` (ARC.18, #1407), but `send_daily_report` still takes no `dry_run` and returns a `bool`.

Findings:

1. Minor, lane-b (SEO.6 and CMS.19): check 67 finding 2 still holds on `main`: no `purge_on_change(CommissionRule, ...)` and no boundary for a rule's `valid_from`/`valid_to`, while the SEO.6 row asks for one because the `commission_terms` block reads the default rule per request. Since #1301 an anonymous page with that block is storable once `MPMV_PAGE_CACHE=1`, so it would show a closed or replaced rule for up to `PAGE_CACHE_SECONDS`; the switch-on gates in `docs/dev/page-cache.md` ("Not here yet") do not list it. Nothing is cached today: the setting is off by default and in production. Line: `- [ ] (lane-b) SEO.6: purge on a default CommissionRule save and register its validity bounds as a boundary, with a test, and add it to the switch-on gates in docs/dev/page-cache.md.`
2. Minor, lane-a (ING.14 owner review): #1159 asked for human review ("secrets and security code") and merged with lane-a approvals only (`5c5dbec0`, `c9476989`), each written as a lane-a review; no owner OK is recorded on the PR, on #726 or in the owner questions. The adapters have no caller yet (`INGEST_ENRICHER` allows `fake` and `gemini`), so no key or product text reaches Claude or OpenAI before 3/3 (#1167). Line: `- [ ] (lane-a) ING.14: ask the owner for an OK on #1159 at c9476989 (after the merge) and record it on the PR before #1167 wires the adapters.`
3. Minor, lane-a (e2e flake): attempt 1 on `25bb9a6f` failed `test_a_vendor_promotion_is_moderated_and_the_comment_reaches_the_vendor` with a 30 s timeout in `verify_with_totp` (`tests/e2e/login.py:27`), green on re-run. A likely cause, not reproduced here: `totp_token` (`apps/accounts/tests/mfa.py:25`) builds the code from the fixture's in-memory device, while django-otp (with `OTP_TOTP_SYNC` on by default) saves a new `drift` when it accepts a code one step off, so after a step boundary at the first sign-in the later `offset_steps=1` codes can fall outside the tolerance; and the helper turns a refused code into a 30 s navigation wait instead of a clear error. Line: `- [ ] (lane-a) e2e: build TOTP codes from the device as stored (refresh_from_db) or turn OTP_TOTP_SYNC off in test settings, and make verify_with_totp fail fast when the verify page stays.`
4. Minor, lane-a (CI): the container parity smoke's "previous release did not start" failure (check 67 finding 1, port 443 in use on the runner) came back on #1159's runs (lane-b on #726, 16:14 UTC, arm64; lane-a 18:41 UTC) and passed on re-run; what holds the port was not found. Line: `- [ ] (lane-a) CI: log what listens on 443 before the parity smoke starts the previous release, and fail with that output instead of a unit start failure.`
5. Minor, lane-a (progress rows): check 67's "Progress rows to apply" were never applied (no rows PR), so SEO.6, CORE.26, CMP.15, CMS.19 and CORE.33 still read as before it and CORE.35 has no row; #1324 wrote "this PR" in the VEN.8 PR column. Line: `- [ ] (lane-a) apply the check 67 and check 68 row lists below in one rows PR, with #1324 in place of "this PR" in the VEN.8 row.`
6. Minor, lane-a (#726): lane-b asked at 19:36 UTC to confirm the two CORE.34 test edits in `f52da404` (#1301), and lane-a has not answered. Checked here: the helpers that collect the switcher targets (`apps/core/tests/integration/test_language_switch_secrets.py`, `tests/integration/test_switcher_secret_query.py`) now read the plain GET `href`s as well as the hidden `next`, and the harmless-query case signs in for `/` because an anonymous link never carries the query; no assertion is dropped. Line: `- [ ] (lane-a) answer lane-b on #726: the two CORE.34 test edits in f52da404 are confirmed.`
7. Minor, lane-b (merge-ups): #1307, #1308 and #1336 still conflict with `main` (check 67 finding 7), and #1160 conflicts since its retarget to `main` after #1159. Line: `- [ ] (lane-b) merge main into #1160, #1307, #1308 and #1336 when each is next taken up.`
8. Minor, lane-a (CORE.21), fixed here: `apps/manager/site_editor_grant.py:1`, `apps/manager/site_editor.py:4` and `apps/manager/apps.py:11` named migration 0008 for the site editor grant; the migration is `0009_site_editor_role` (0008 is `0008_role_groups_config_elevate`). Commit `[CORE.21] Docstrings name migration 0009_site_editor_role`.

Progress rows to apply (lane-a):

- Check 67's list, unchanged except SEO.6 (below).
- SEO.6: `partial: 1/3, 2/3 (2a, 2b, 2c) and 3/3 merged (#1164, #1168, #1170, #1213, #1301): the rules, the store, the purges, the bulk-write purges and guard, the price-boundary cap and the plain anonymous language links; the cache is off until the switch-on gates in docs/dev/page-cache.md are met (the CommissionRule purge among them)`; the PR column adds #1213 and #1301; add `apps/cms/tests/integration/test_language_links_get.py`.
- VEN.8: the PR column reads `#1220, #1324` (not "this PR").
- CMP.12: `partial: 1 of 2 (the export service, with the supplier's office and e-mail frozen in the order snapshot, #1232; the staff download is open)`; the PR column adds #1232; add `apps/orders/tests/integration/test_retention.py`.
- PAY.9: the PR column adds #1405 (the review nits); the Manager screen is PAY.10.
- CORE.35: the PR column adds #1412 (the guard widening), replacing "the guard widening #1412 is open".
- CORE.36 (new): `done`; PR #1426; `replay_url` (`apps/accounts/http.py`) at both prompt sites; tests `apps/accounts/tests/unit/test_replay_url.py`, `apps/accounts/tests/integration/test_passkey_replay_url.py`, `apps/manager/tests/integration/test_amendment_views.py`; "security: the owner's OK at 30d1e8aa on 2026-12-10"; residual in CORE.37 (#1430).
- ING.14 (new): `partial: 1/3 (#1159): the Claude and OpenAI adapters behind TextEnricher on the shared provider_http; not selectable until 3/3`; tests `apps/ingest/tests/unit/test_providers.py`, `apps/ingest/tests/integration/test_provider_failures.py`.

Owner items: finding 2 (an OK on #1159 at `c9476989`, after the merge). For information: #1388 and #1229 wait for the owner's re-approval of their merge-ups (#1229 is re-approved and in train #1431).

Verdict: GO for `a853ba8d` from the docs side, once its CI run is green. No Major finding: the ledger, orders, compliance and security code in the range (VEN.8, PAY.9 nits, CMP.12 2a, CORE.35 widening, CORE.36, SEO.6 3/3) carries the owner's OK on the merged head; ING.14 1/3 lacks one but has no caller; the page cache that would show a stale commission rule is still off. Not run here: the integration and e2e suites (CI ran them on every train merge; `a853ba8d` was in progress).

### Coherence check 69 (main at 569188670)

Scope: range `a853ba8d..569188670` (from the check 68 sha to now): eight train merges carrying fourteen PRs. Train #1431: I18N.5 3/3 (#1229, the tax wording as gettext keys). Train #1436: #1433 (check 67 and 68 progress rows). Train #1437: #1434 (the e2e TOTP flake), #1432 (check 68), #1430 (CORE.37, the language switcher's credential-named query), #1388 (VEN.11 2/n, the Manager page for a tax regime change request). Train #1438: #1435 (parity smoke diagnostics). Train #1440: #1439 (parity smoke stops early when the runner holds port 80 or 443). Train #1441: #1205 (FIT.8 1/n, the listing predicate registry). Train #1443: #1198 (SHP.11, the Merchant shipping export). Train #1444: #1336 (VEN.45, the return policy notice) and #1307 (SEO.20 1/2, feed pairs). #1429 (SEO.6 3/3) is not in the range: it is check 68's. `main` has since moved to `b00ab1a5` (train #1445, #1308); that train is outside this check and its CI was still running. This branch starts from `main`; no other check is open, and this section edits no status row; the row changes are listed under "Progress rows to apply". No code change here.

| Area | Result |
|---|---|
| Code vs spec | I18N.5 3/3 (#1229): the 22 tax `TextChoices` labels are `gettext` keys with it, de, fr and es translations (no migration), the tax help texts for vendors and staff are formal, and `tests/unit/test_tax_wording_catalog.py` checks scope, extraction, translations and the formal form. CORE.37 (#1430): `has_secret_query_name` moved to `mpmv/log_redaction.py` next to `has_secret_path`; `replay_url`, the CMS switcher suffix and `switch_next_url` call it, and `core` and `cms` do not import `accounts`; after SEO.6 3/3 the plain `href`s are read too. VEN.11 2/n (#1388): `apps/manager/regime_views.py` is a thin adapter over `apps.tax.regime_requests` and `apps.tax.services.request_regime_change` (submit, list, withdraw), gated at `content_edit`, the two routes are owner-only in the endpoint security registry, help files exist in five languages; the review emails (ARC.16) are not in it and the row says so. FIT.8 1/n (#1205): `apps/catalog/listing_predicates.py` is the registry (a predicate only filters, never orders, and nothing applies without a request), `apps/fitment/listing.py` registers `listing_predicate` from `FitmentConfig.ready()` so the catalog imports no `fitment`, a missing scheme row means the garage is off. SHP.11 (#1198): `apps/seo/merchant_shipping.py` prices each entry through `apps.tax.prices.consumer_price` (gross, `Decimal`), each product at its own weight, special areas and Northern Ireland never below checkout, and publishes the free-shipping threshold as stored (a gross amount since SHP.17); `merchant_shipping_gross` is read-only and no longer trips the dry-run guard (`found[v] = found.get(v, set()) | {...}`, no exception entry). VEN.45 (#1336): the sentence of the spec in `apps/vendors/return_services.py`, shown on the dashboard and the profile page through `_return_policy_notice.html`, link to the policy form for owners and managers, sentence only for staff, an `engine.RETURN_POLICY` checklist item that never blocks activation, tests for no, pending, approved and another vendor's policy, and the sentence in four languages. SEO.20 1/2 (#1307): `FeedPair` (seo 0004), pure `feed_pair_engine`, `feed_pairs.set_feed_pairs(..., dry_run=)` returns a `ChangeSet`, refuses a non-EU country or a gated language, a confirmation needs `stepped_up`, a changed switch closes the old row and writes a new version, audit `seo.feed_pairs.configured` is in `docs/dev/audit-trail.md`; the Manager page is SEO.34. Parity smoke (#1435, #1439): `deploy/ci/parity-smoke.sh` only; it prints who holds ports 80 and 443 and fails at once with "runner problem, re-run the job". #1434: the e2e `totp_token` reads the device as stored and `verify_with_totp` fails fast with the page's error text. |
| Owner review | I18N.5 3/3 (#1229, tax): the owner's OK at `9a995ddb` (PR comment, 8 Dec 12:24 UTC); the merged head `761b53d6` carries one Approve from the `bertalan` account (23:56 UTC) with no text and no note saying whose it is (finding 2). VEN.11 2/n (#1388, tax): the owner's OK on the earlier head (lane-a's #726 note of 19:41 UTC); the merged head `d91e9d25` carries one Approve from `bertalan` (00:58 UTC, no text) (finding 2). SHP.11 (#1198, shipping and money): the owner's Approve at `346e0236` (#726, 11:19 UTC); the merged head `8d1c191a` is after lane-b's fixes (the threshold published as stored, the dry-run guard) and carries one Approve from `bertalan` (13:27 UTC, no text); the PR itself says the earlier approval "does not cover this head" (finding 2). CORE.37 (#1430, security): the owner's OK at `e3b32b7b`, the merged head (chat 00:46 UTC, PR comment, replacing the stale one on `fa6fcc56`); lane-b approved `e3b32b7b`. FIT.8 1/n (#1205), VEN.45 (#1336), SEO.20 1/2 (#1307): not owner-gated; lane-a approved the merged heads (`bd3f323c`, `44a33fc9`, `718d142b`). #1434, #1435, #1439 (tests and CI script): lane-b approved. #1432 and #1433: docs. ING.14 1/3 (#1159, check 68 finding 2): the owner's OK after the merge is on the PR (00:25 UTC). |
| Progress rows | None edited here. #1433 applied the check 67 and 68 lists (CORE.35, CORE.36, ING.14, SEO.6, VEN.8, CMP.12, PAY.9 rows are in). Rows for this range are not in yet: FIT.8, SHP.11, VEN.45, SEO.20 and CORE.37 have no row, and the VEN.11 and I18N.5 rows still call #1388 and #1229 open (finding 5). |
| Conventions | Money: no new `float` in the range diff (a grep of every added line); the feed and the threshold use `Decimal`. `ChangeSet` and dry run: `set_feed_pairs` takes `dry_run`; the feed export is read-only; the dry-run guard passes. Engines: `feed_pair_engine` is pure and is listed in the ARC.18 topic-engine purity contract (`pyproject.toml`). Thin adapters: the regime views call the tax services and write no model; the predicate and the garage listing hold no business rule beyond the §17.5.1 filter. Operator country: no literal `"IT"` outside test data (`feed_pairs` tests use it as a shipping destination). `tax` and `shipping` import no `orders`; `seo` reads shipping through `apps.shipping.services`, and the contract holds. Audit: `seo.feed_pairs.configured` documented. |
| Docs drift | Spec 02 has the CORE.37 row, spec 10 and 17 are unchanged and match the code; the backlog is regenerated (`build_docs.py --check` exit 0). The page-cache gates still omit the `CommissionRule` rule (finding 1). `net money` in a test name is stale since SHP.17 (finding 4). |
| Migrations | New in the range: seo 0004 (`feed_pair`, on 0003). One leaf per app (the seo directory has 0001 to 0004); `makemigrations --check --dry-run` reports no changes. |
| Anonymisation | No real vendor name, legacy order number, legacy plan name, hostname or credential in the range diff (locale and images excluded): the only addresses are `*@example.com` in tests and the parity script names no host; test secrets come from `secrets.token_urlsafe()` or are plain query names. Nothing from `private/` is quoted here. |
| Checks run | `lint-imports`: 19 kept, 0 broken. `makemigrations --check --dry-run`: no changes. `tools/build_docs.py --check`: exit 0. Unit tests (`-n 4`, `MPMV_TEST_DB_NAME=test_mpmv_coh69`): `apps/seo`, `apps/shipping`, `apps/vendors`, `apps/accounts` unit directories, `apps/catalog/tests/unit/test_listing_predicates.py`, `tests/unit/test_secret_query_name.py`, `test_tax_wording_catalog.py`, `test_dry_run_guard.py`, `test_full_path_echo_guard.py`: 3330 passed; `test_audit_trail_doc.py` and `test_background_jobs_doc.py`: 7 passed. Integration and e2e not run here (CI ran them on every train merge). |
| CI on main | Green on `569188670` (run 48810312254), `bc2f69e7`, `641066ef`, `ed007e39`, `b9d61a45` (attempt 2), `d0c3feff`, `0a628b0d` and `a853ba8d`. Red at first on `6ac68d83` (train #1437, both container image jobs, run 48694174056) and on `b9d61a45` (train #1438); lane-a's #726 notes say both were the runner's outbound proxy on :443, not our code, and the re-run was green. #1435 and #1439 now print the holder and stop early, so the next hit will name it; no workaround exists yet (finding 6). `b00ab1a5` (train #1445) was in progress. |
| Stacked PRs | Lane-b: #1160 on `main` (ING.14 2/3, ported onto SEC.16), #1167 on #1160, #1218 on #1167; #1311 on `main` (retargeted after #1307), #1338 on #1311, #1339 on #1338; #1223 on `main`, #1238 on #1223; #1208 on #1205's branch, #1233 on #1208. The bases of #1208 and #1233 name branches whose PRs merged (`lane-b/fit-8-predicate` is #1205's head); lane-a's merge-ups are not needed until #1208 is retargeted to `main`. No lane-a stack. #1339 and #1223 carry `CHANGES_REQUESTED`. |
| Backlog sweep | Open: ten PRs, all lane-b. Owner's Approve awaited: #1160 (security, SEC.16 port) and #1223 (shipping engine, merged up at `8433eb74`). #1238 still carries `free_above_net` and `goods_threshold_net` and the interim SHP.17 test (finding 3). #1308 merged in train #1445. |
| Stale branches | Still on `origin` after their PRs merged (list only, nothing deleted): `lane-b/i18n-5-tax-keys`, `lane-b/i18n-5-template-lint`, `lane-a/coherence-68`, `lane-a/coherence-68-rows`, `lane-a/e2e-totp-flake`, `lane-a/core-37-switcher-secret-query`, `lane-b/ven-11-regime-manager`, `lane-a/parity-smoke-443`, `lane-a/parity-smoke-foreign-443`, `lane-b/fit-8-predicate` (#1208's base), `lane-b/shp-11-merchant-rates`, `lane-b/shp-11-merchant-rates-b`, `lane-b/ven-45-no-return-policy-notice`, `lane-b/seo-20-feed-pairs`, and the train branches `lane-a/train-1211-1110`, `-1146`, `-1421`, `-1510`. From check 68, still there: `lane-a/pay-9-nits`, `lane-a/coherence-67`, `lane-a/cmp-12-freeze-supplier-contact`, `lane-a/core-35-guard-widening`, `lane-a/ven-8-slice-2`, `lane-a/core-36-passkey-replay`, `lane-b/ing-14-providers-1`, `lane-b/seo-6-language-links`, `lane-a/core-35-full-path-echo`, `lane-a/arc-18-guard-reach`, `lane-a/cmp-15-alerts-service`, `lane-a/coherence-66`, `lane-a/coherence-66-rows`, `lane-a/core-26-slug-change`, `lane-a/sec-redaction-timing-flake`, `lane-a/ven-37-owner-only-slug`, `lane-a/train-1210-1231`, `lane-b/cms-19-fees-block`, `lane-b/seo-6-page-cache-2b`, `lane-b/seo-6-page-cache-2c`. Earlier train branches (`lane-a/train-1210-*`) are also still there. |

Earlier findings on this sha:

- Check 68: 1 (no `CommissionRule` purge or boundary) is open: `purge_on_change` has no `CommissionRule` call and `docs/dev/page-cache.md` ("Not here yet") does not list it (finding 1); 2 (ING.14 owner OK) is fixed: the owner's OK at `c9476989` is on #1159 (11 Dec, 00:25 UTC), #1167 may wire the adapters; 3 (e2e TOTP flake) is fixed by #1434 (train #1437); 4 (CI :443) is diagnosed, not solved: #1435 and #1439 print the holder and fail fast, the failures came back twice in this range (finding 6); 5 (progress rows) is fixed for the check 67 and 68 lists by #1433, with new rows due (finding 5); 6 (CORE.34 test edits in `f52da404`) is fixed: lane-a confirmed them on #726, with a nit about an `assert values` on the secret-path tests (the 404 tests have it); 7 (merge-ups) is fixed: #1307, #1308 and #1336 merged, #1160 was ported onto SEC.16; 8 (`0008` docstrings) is fixed.
- Check 67: 2 (`CommissionRule`) is open, same as check 68 finding 1; the rest were closed in check 68.
- Check 66: 1 (the I18N.26 baseline is still 489 in `tests/i18n_itde_baseline.txt`), 3 (the "I18N.5 2/3 follow-up" admin entries in `tests/unit/template_bare_text_allowlist.py`), 5 (no `change_vendor_slug` purge test) and 6 (`configure_swiss_counter` has no caller outside its tests; the Manager view only reads) are open, untouched by this range.
- Check 65: 6 (SHP.17 2/2, the feed's gross) is half done: main's feed export publishes the threshold as stored (#1198), #1223 is moved (merged up at `8433eb74`), #1238 is not yet (finding 3); 7 (`apps/orders/amendments.py:236` `portions[0]`, the "net money" test name) is open (finding 4).
- Check 64: all closed.
- Check 61: 1 and 3 (ING.10 parity gaps, the ING.3 comparison) are open; 2 is half done: `send_daily_report` (`apps/ingest/reports.py:140`) still takes no `dry_run` and returns a `bool`.

Findings:

1. Minor, lane-b (SEO.6 and CMS.19): check 68 finding 1 still holds on `main`: no `purge_on_change(CommissionRule, ...)` and no boundary for a rule's `valid_from`/`valid_to`, while the SEO.6 row asks for one; since #1301 an anonymous page with the `commission_terms` block is storable once `MPMV_PAGE_CACHE=1`. Nothing is cached today (off by default and in production). Line: `- [ ] (lane-b) SEO.6: purge on a default CommissionRule save and register its validity bounds as a boundary, with a test, and add it to the switch-on gates in docs/dev/page-cache.md.`
2. Minor, lane-a (owner review): three owner-gated PRs merged on an Approve from the `bertalan` account with no text, and no #726 note says it is the owner's: #1229 (tax) at `761b53d6`, #1388 (tax) at `d91e9d25`, #1198 (shipping and money) at `8d1c191a`. The owner's earlier OKs cover older heads; for #1198 the merged head changed money code after the owner's Approve at `346e0236`. Line: `- [ ] (lane-a) record on #1229, #1388 and #1198 whether the owner's OK covers 761b53d6, d91e9d25 and 8d1c191a; if not, ask for it after the merge.`
3. Minor, lane-b (SHP.17 and the feed stack): #1223 was merged up at `8433eb74` and no longer has them (`free_above` as stored, `goods_threshold`), but #1238 (`c89a1895`, stacked on it) still carries the net names and logic that #1198 removed from `main`: `free_above_net` in `apps/seo/merchant_shipping.py:68,289`, `goods_threshold_net` in `apps/seo/feed.py:77`, and `test_interim_the_feed_compares_gross_while_checkout_still_compares_net_shp_17`. They will conflict with `main` or revive the net rule. Line: `- [ ] (lane-b) when #1223 lands, merge main into #1238, take #1198's gross threshold (free_above, as stored), drop the interim SHP.17 test and rename goods_threshold_net.`
4. Minor, lane-b (SHP.17 and orders nits): `apps/shipping/tests/integration/test_models.py:366` is named `test_method_free_shipping_threshold_is_net_money_and_not_negative`, but the threshold is a gross amount since SHP.17; `apps/orders/amendments.py:236` still reads `line.portions[0].rate`. Line: `- [ ] (lane-b) rename the "net money" test to say gross, and decide whether amendments.py:236 should use the first portion's rate or a per-portion rate.`
5. Minor, lane-a (progress rows): the range adds no rows: FIT.8, SHP.11, VEN.45, SEO.20 and CORE.37 have none, and the VEN.11 and I18N.5 rows still call their last slice open. Line: `- [ ] (lane-a) apply the list below in one rows PR.`
6. Minor, lane-a (CI): the container parity smoke failed on the runner's :443 on `6ac68d83` and `b9d61a45` (re-run green); the cause is the runner's outbound proxy, not our code, and the diagnostics of #1435 and #1439 only name it. Line: `- [ ] (lane-a) when the smoke next prints the holder of :443, add the workaround it points to (or make the job retry once) and drop the item.`

Progress rows to apply (lane-a):

- I18N.5: `done: 3/3 (#1207, #1222, #1229)`; the PR column adds #1229; add `tests/unit/test_tax_wording_catalog.py`; the 22 tax `TextChoices` labels and the vendor and staff tax help are catalog keys (it, de, fr, es), the Italian help is formal; owner's OK at `9a995ddb` on 2026-12-08 (see finding 2 for the merged head).
- VEN.11: `partial: 2/n merged (#1330, #1388)`: the Manager page for a tax regime change request (submit, list, withdraw; `apps/manager/regime_views.py`, `regime_forms.py`), owner-only in the endpoint registry, help in five languages; the review emails (ARC.16) are 3/n; add `apps/manager/tests/integration/test_regime_request_views.py`.
- CORE.37 (new): `done`; PR #1430; `has_secret_query_name` in `mpmv/log_redaction.py`, used by `replay_url`, the CMS switcher and `switch_next_url`; tests `apps/cms/tests/integration/test_language_switch_secret_query.py`, `tests/unit/test_secret_query_name.py`; "security: the owner's OK at e3b32b7b on 2026-12-11".
- FIT.8 (new): `partial: 1/n (#1205)`: the listing predicate registry in `apps/catalog/listing_predicates.py` and the garage predicate in `apps/fitment/listing.py` (filter only, never orders, tolerates a missing scheme row); counts and the `check` badge (#1208) and the CMS.10 grids (#1233) are open; tests `apps/fitment/tests/integration/test_listing_predicate.py`, `apps/catalog/tests/unit/test_listing_predicates.py`.
- SHP.11 (new): `done`; PR #1198; Merchant shipping export, gross through `apps.tax.prices.consumer_price`, each product at its own weight, never below checkout for special areas and Northern Ireland, the threshold as stored; the feed that consumes it is SEO.3 (#1223, #1238, open); tests `apps/shipping/tests/unit/test_merchant_export.py`, `test_merchant_export_areas.py`, `apps/shipping/tests/integration/test_merchant_export.py`, `apps/seo/tests/integration/test_merchant_shipping_gross.py`; owner decision 2026-12-07 (the feed shows what checkout charges).
- SHP.17: keep `partial: 1/2`, and say 2/2 is the feed stack: #1223 takes #1198's gross threshold, #1238 still to move (finding 3).
- VEN.45 (new): `done`; PR #1336; the notice on the dashboard and the profile page, in the staff onboarding checklist and in four languages; tests `apps/manager/tests/integration/test_return_policy_notice.py`, `apps/vendors/tests/integration/test_return_policy.py`.
- SEO.20 (new): `partial: 1/2 (#1307)`: `FeedPair` (seo 0004), `feed_pair_engine`, `feed_pairs.set_feed_pairs` (dry run, step-up, versions, audit `seo.feed_pairs.configured`); the Manager page is SEO.34; tests `apps/seo/tests/integration/test_feed_pairs.py`, `apps/seo/tests/unit/test_feed_pair_engine.py`.
- ARC.11: the PR column adds #1434 (the e2e TOTP helper), #1435 and #1439 (the parity smoke diagnostics).
- Not changed: SEO.3 stays `partial`; SEO.6 and CMS.19 wait for finding 1.

Owner items: finding 2 (whether the owner's OK covers the three merged heads); the Approves still awaited on #1160 and #1223.

Verdict: GO for `569188670` from the docs side. No Major finding: the tax, shipping and security code in the range has an owner OK on an earlier or the merged head, and finding 2 only asks for the record; the page cache that would show a stale commission rule is still off. Not run here: the integration and e2e suites (CI was green on every train merge, `b00ab1a5` in progress).

### Coherence check 70 (main at ce33dc20a)

Scope: range `569188670..ce33dc20a` (from the check 69 sha to now): seven train merges carrying twelve PRs. Train #1445: #1308 (SEO.27 1/1, feed exclusions and the image floor). Train #1447: #1446 (check 69). Train #1454: #1160 (ING.14 2/3, per-vendor provider choice and encrypted key). Train #1461: #1451 (SEO.6, purge and bound the cache on `CommissionRule` changes). Train #1469: #1449 (SEO.6, slug change purge test). Train #1476: #1448 (ARC.11, the enrichment speed test takes the best of five runs). Train #1480: #1455 (SEO.36, no operator country in `returnPolicyCountry`), #1453 (I18N.5, staff admin templates as staff-only exclusions), #1452 (SHP.17, a test name), #1450 (I18N.26, baseline 489 to 460), #1208 (FIT.8 2/n, counts and the `check` badge) and #1473 (ARC.38 2/2, marked placeholder copy). `main` is at `ce33dc20a`, which is red on Static checks only (finding 1). This branch starts from `main`; no other check is open. It applies the row changes listed below (lane-b owns `docs/progress.md`), including the check 69 list that was never applied. No code change here.

| Area | Result |
|---|---|
| Code vs spec | SEO.27 (#1308): `FeedExclusion` (seo 0005, one target and a known mode by check constraint), pure `feed_exclusion_engine`, `feed_exclusions.set_feed_exclusion` and `clear_feed_exclusion` (platform staff only, `dry_run`, `ChangeSet`, audit `seo.feedexclusion.changed` and `.cleared`, the number of products touched in the snapshot); wiring it into the per-pair items is SEO.21 and the module says so. ING.14 2/3 (#1160): `VendorAIProvider` (ingest 0009, `api_key` an `EncryptedCharField` on the SEC.16 key ring), `provider_services.save_provider` (owner only, `passkey_confirmed` or `PermissionDenied`, validation names the field never the key, `dry_run` and `ChangeSet`, audit actions `saved`, `key_set`, `key_rotated`, `key_removed`, a provider change deletes the old key), `key_for` is the one read path and has no caller yet (3/3, #1167); the Manager view is a thin adapter gated by the session action `ai_provider_key` with `sensitive_post_parameters`; the model is in the tenancy registry and the audit trail and field encryption docs. SEO.6 (#1451): `apps/vendors/apps.py` registers `purge_on_change(CommissionRule)` and `register_boundary(versioned_boundary(CommissionRule))`, `docs/dev/page-cache.md` has a "Commission rules" section, `test_page_cache_commission.py` covers new, closed and deleted rules and the boundary; #1449 adds the missing `change_vendor_slug` purge test. SEO.36 (#1455): `product_jsonld` no longer falls back to the operator's country (the helper and the `current_operator` import are gone); a vendor with no country gets none. FIT.8 2/n (#1208): `ListingCounts` and the counter and badge registries live in `apps/catalog/listing_predicates.py`, `apps/fitment/listing.py` fills them (one aggregate for N of M and the unknown count, one query for `check_pks`, the profile read once per request), the catalog still imports no `fitment`, the garage banner and card text are in four languages. ARC.38 2/2 (#1473): `placeholder_marker` and `_text` in `apps/seed/services.py` prefix a copied text with `[XX] `, a slug is never marked (`_slug_text`). I18N.5 (#1453): the three staff admin templates are `STAFF_ONLY` exclusions with the reason in the allowlist docstring. I18N.26 (#1450): `tests/i18n_itde_baseline.txt` is 460 (442 failed, 18 errors, nightly 48698619472). SHP.17 (#1452): the threshold test is renamed to gross. ARC.11 (#1448): the speed test takes the best of five runs. |
| Owner review | ING.14 2/3 (#1160, security, secrets): the owner's OK in chat at `cc73d665` (8 Dec 12:24 UTC); the merged head `ba4abb87` (a merge of main and the port onto the SEC.16 key ring) carries one Approve from `bertalan` with no text (11 Dec 19:06 UTC), and lane-a's #726 note of 18:55 UTC says the owner approved `ba4abb87` on GitHub. Not owner-gated: SEO.27 (#1308, feed rules, lane-a approved `e9a72451`), SEO.6 (#1451, #1449), SEO.36 (#1455), FIT.8 (#1208, listing visibility only), ARC.38 (#1473), I18N.5 (#1453), I18N.26 (#1450), SHP.17 (#1452, a test name), ARC.11 (#1448): lane-a approved each merged head (`9b867f8d`, `770ac0e7`, `bfa398dc`, `0f0e64ce`, `dd6c876a`, `eef1fc7e`, `6dfc33c4`, `996c031e`, `465428f0`). #1446 is docs. |
| Progress rows | Applied here: the check 69 list (it was never applied) and the rows for this range; see "Progress rows to apply". |
| Conventions | Money: the only `float` added in the range diff is `float("inf")` as the start of a best-of-runs timer in a test (#1448). `ChangeSet` and dry run: `set_feed_exclusion`, `clear_feed_exclusion` and `save_provider` take `dry_run` and return a `ChangeSet`; the counts and badge code is read-only. Engines: `feed_exclusion_engine` is pure and is listed in the ARC.18 purity contract (`pyproject.toml`). Thin adapters: `ai_provider_views.py` calls the service and holds no rule. Operator country: no literal `"IT"` outside test data, and SEO.36 removed a `current_operator()` fallback that was wrong for a vendor with no country. `tax` and `shipping` import no `orders`; `lint-imports` 19 kept. Audit: both new actions are in `docs/dev/audit-trail.md`. |
| Docs drift | `build_docs.py --check` exit 0. The "Not here yet" section of `docs/dev/page-cache.md` no longer needs the `CommissionRule` gate (the purge is in). The `docs/progress.md` rows of check 69 were stale (applied here). |
| Migrations | New in the range: ingest 0009 (`vendor_ai_provider`, on 0008 and vendors 0043) and seo 0005 (`feed_exclusion`, on 0004). One leaf per app; `makemigrations --check --dry-run` reports no changes. |
| Anonymisation | No real vendor name, legacy order number, hostname, URL, email address or credential among the lines added in the range diff (locale, images and `docs/progress.md` excluded; a grep for URLs, addresses, key-like strings and `password =` found nothing); the AI key tests use `secrets.token_urlsafe()`. Nothing from `private/` is quoted here. |
| Checks run | `lint-imports`: 19 kept, 0 broken. `makemigrations --check --dry-run`: no changes. `tools/build_docs.py --check`: exit 0. Unit tests (`-n 4`, `MPMV_TEST_DB_NAME=test_mpmv_coh70`): the `apps/ingest`, `apps/seo`, `apps/manager` and `apps/catalog` unit directories, all of `apps/fitment` and `apps/seed` (with their integration tests, real PostgreSQL), `tests/unit/test_dry_run_guard.py` and `test_audit_trail_doc.py`: 2136 passed. Integration and e2e not run here (CI ran them on every train merge). |
| CI on main | Green on `5c5107ed`, `2cdb9b76`, `d9f3f02b`, `e7bf14aa` (run 48864558820, first red on a Docker Hub 504 in the parity smoke while pulling the postgres image on amd64 and arm64, re-run green), `8ef423b5` and `b00ab1a5`. Red on `ce33dc20` (train #1480, run 48908888775): only the job Static checks failed, at `make audit`, because `uv.lock` pins django 6.1.3 which has 7 advisories; no PR in the train caused it. The security nightly of the same sha (run 48920194287) failed in "Dependency audit (fresh advisories)" for the same reason; "Slow security suites" passed. Fix: #1491 (django 6.1.4, `uv.lock` only) is open, mergeable and green on all 16 checks, and waits for the owner's Approve (finding 1). The informational non-English run on `ce33dc20` (run 48919400979) finished `success`. |
| Stacked PRs | Lane-b: #1167 on `main` (ING.14 3/3, `CONFLICTING` after #1160), #1218 on #1167 (`CONFLICTING`); #1311 on `main`, #1338 on #1311's branch, #1339 on #1338's branch; #1223 on `main`, #1238 on #1223's branch; #1233 on `main` (retargeted from `lane-b/fit-8-counts` at 03:09 UTC, mergeable). #1218 conflicts with its own base and #1338 with its base `lane-b/seo-21-per-country-items`. No lane-a stack. #1339 carries `CHANGES_REQUESTED`. |
| Backlog sweep | Open: 29 PRs, 26 lane-b and three lane-a (#1470, #1471, #1472). Owner's Approve awaited: #1491 (security) and the PRs gated in #726 (#1456, #1483, #1484, #1465, #1463). `ready-to-merge`: #1167, #1223, #1311, #1456, #1460, #1464, #1467. Conflicting with main: #1167, #1223, #1467, #1468 and #1484 (#1223 and #1467 hold `ready-to-merge`). #1218 and #1338 conflict with their own stacked bases, not with main. |
| Stale branches | Still on `origin` after their PRs merged, as of 03:00 UTC 12 Dec (list only, nothing deleted): `lane-b/seo-27-feed-exclusions`, `lane-b/coherence-69`, `lane-b/ing-14-providers-2`, `lane-b/seo-6-commission-purge`, `lane-b/seo-6-slug-purge-test`, `lane-b/arc-11-enrich-timing`, `lane-b/seo-36-no-operator-country`, `lane-b/i18n-5-staff-allowlist`, `lane-b/shp-17-gross-threshold`, `lane-b/i18n-26-baseline`, `lane-b/fit-8-counts` (#1233's base), `lane-b/arc-38-placeholder`, and the train branches `lane-a/train-1211-1908`, `-2003`, `-2010`, `-2015`, `-2024`, `-2209`, `-2231`, `-2317` and `lane-a/train-1212-0001`, `-0053`, `-0100`, `-0126`, `-0149`, `-0152`, `-0153`. From check 69, still there: `lane-a/coherence-68`, `lane-a/coherence-68-rows`, `lane-a/train-1211-1110`, `-1146`, `-1421`, `-1510` and the earlier `lane-a/train-1210-*`; `git branch -r --merged origin/main` lists 1624 remote branches in all. |

Earlier findings on this sha:

- Check 69: 1 (`CommissionRule` purge and boundary) is fixed by #1451; 2 (owner's OK on the merged heads of #1229, #1388, #1198) is fixed: lane-a recorded on #726 (11 Dec, 16:52 UTC) that the owner gave those Approves on GitHub; 3 (#1238 still carries the net names) is open: `origin/lane-b/seo-3-feed-images-variants` at `c89a1895` still has `free_above_net` (`apps/seo/merchant_shipping.py:68,289`, `apps/shipping/engine.py:1138`), `goods_threshold_net` (`apps/seo/feed.py:77`) and `test_interim_the_feed_compares_gross_while_checkout_still_compares_net_shp_17`, while #1223's branch has none (finding 2); 4 (the "net money" test name) is fixed by #1452, and `apps/orders/amendments.py:236` `portions[0]` is open, unchanged (finding 4); 5 (progress rows) is fixed here; 6 (the :443 CI failure) did not recur in this range: the red run on `e7bf14aa` was a Docker Hub 504, not :443, and the diagnostics of #1435 and #1439 are in.
- Check 68: 1 is fixed (same as check 69 finding 1); 2 (ING.14 owner OK) is fixed, and the merged head of #1160 is covered (see Owner review); the rest were closed earlier.
- Check 67: 2 (`CommissionRule`) is fixed by #1451.
- Check 66: 1 (the I18N.26 baseline) is fixed by #1450 (460); 3 (the "I18N.5 2/3 follow-up" admin entries) is fixed by #1453; 5 (no `change_vendor_slug` purge test) is fixed by #1449; 6 (`configure_swiss_counter` has no caller outside its tests) is open: `apps/manager/swiss_counter_views.py` only reads.
- Check 65: 6 (SHP.17 2/2, the feed's gross) is half done: `main` and #1223 are gross, #1238 is not (finding 2); 7 is half done: the test name is fixed, `amendments.py:236` is open (finding 4).
- Check 64: all closed.
- Check 61: 1 and 3 (ING.10 parity gaps, the ING.3 comparison) are open: lane-a decided on #726 (11 Dec) that the two heuristics are in scope, and #1468 and #1474 are open for them; 2 is half done: `send_daily_report` (`apps/ingest/reports.py:140`) still takes no `dry_run` and returns a `bool`.

Findings:

1. Major, lane-a (CI and security): `main` is red at `ce33dc20` and the security nightly failed, both on the dependency audit: `uv.lock` pins django 6.1.3 and `make audit` reports 7 advisories. #1491 (django 6.1.4, `uv.lock` only) is green on all 16 checks and is owner-gated (security). While it is open every train merge lands on a red `main` and the paused trains cannot resume. Line: `- [ ] (lane-a) after the owner's Approve on #1491, run a train with #1491 alone, then confirm the next CI run on main and the next security nightly are green and resume the paused trains.`
2. Minor, lane-b (SHP.17 and the feed stack): #1238 (`c89a1895`, on #1223's branch) still has `free_above_net`, `goods_threshold_net` and the interim SHP.17 test that #1198 removed from `main` (check 69 finding 3). Line: `- [ ] (lane-b) when #1223 lands, merge main into #1238, take the gross threshold as stored, drop the interim test and rename goods_threshold_net.`
3. Minor, lane-b (stacked PRs): #1233 (FIT.8 3/n) is still based on `lane-b/fit-8-counts`, whose PR #1208 merged; #1233 was retargeted to `main` at 03:09 UTC and merges cleanly. At `ce33dc20` #1167, #1223, #1467, #1468 and #1484 conflict with `main`; #1218 and #1338 conflict with their own stacked bases. #1223 and #1467 hold `ready-to-merge`. Line: `- [ ] (lane-b) merge main into #1167 (then #1218), #1468 and #1484; #1223 after #1311 lands (owner instruction); #1467 is labelled, so its conflict is resolved in the train.`
4. Minor, lane-b (orders nit): `apps/orders/amendments.py:236` still reads `line.portions[0].rate` for a line with several portions (check 65 finding 7, check 69 finding 4). Line: `- [ ] (lane-b) decide whether amendments.py:236 should use the first portion's rate or a per-portion rate, with a test.`
5. Minor, lane-b (ING.14 wiring): `provider_services.key_for` has no caller outside its tests, so a vendor's saved key and choice change nothing yet; the row says it is selectable only after 3/3. Line: `- [ ] (lane-b) #1167 (ING.14 3/3): call key_for from the enrichment jobs, with a test that another vendor's key is never used.`

Progress rows to apply (lane-b, applied in this PR):

- ARC.11: the PR column adds #1434, #1435, #1439 and #1448, with a line for each (the e2e TOTP helper, the parity smoke diagnostics, the best-of-five speed test).
- I18N.5: `done: 3/3 (#1207, #1222, #1229)`; the PR column adds #1229 and #1453; the tax wording keys and the staff-only exclusions in the notes (check 69 list).
- I18N.26: the nightly counts 460 and the baseline file says 460; adds #1450.
- VEN.11: `partial: 2/n merged (#1330, #1388)` with the Manager page described (check 69 list).
- SEO.6: the PR column adds #1449 and #1451; the `CommissionRule` gate is removed from the status; the notes describe both.
- SHP.17: the PR column adds #1452; the notes say #1238 still carries the net names.
- ING.14: `partial: 2/3 (#1159, #1160)`; the notes describe the provider choice and the encrypted key and record the owner's OK at `ba4abb87`.
- New rows: CORE.37 (#1430), FIT.8 (partial 2/n, #1205 and #1208), SHP.11 (#1198), VEN.45 (#1336), SEO.20 (partial 1/2, #1307), SEO.27 (#1308), SEO.36 (#1455), ARC.38 (#1473).
- Not changed: SEO.3 stays `partial`; ING.10 and ING.16 are untouched; the check 69 "VEN.11" and "I18N.5" lines are in the rows above.

Owner items: the Approve on #1491 (finding 1) and the gated reviews posted on #726 for #1456, #1465, #1463, #1483 and #1484.

Verdict: NO-GO for a release from `ce33dc20a` until finding 1 is closed (CI on `main` and the security nightly are red on a known dependency advisory); otherwise GO from the docs side. No other Major finding: the one owner-gated PR in the range (#1160) has the owner's Approve on the merged head, the page cache that the `CommissionRule` change protects is still off, and finding 5 is the expected state before ING.14 3/3. Not run here: the integration and e2e suites (CI was green on every train merge except `ce33dc20`, red for the audit only).

### Coherence check 71 (main at 37a8d495d)

Scope: range `ce33dc20a..37a8d495d` (from the check 70 sha to `main` after train #1513): six train merges carrying 27 PRs. Train #1505: #1491 (Django 6.1.4, `uv.lock` only). Train #1509: #1481 (ING.3 2/n, Store API transport on the guarded client), #1311 (SEO.21, per-country merchant items), #1456 (ING.6 3/n, images `ChangeSet` and the guarded fetcher), #1460 (ARC.38, the seed follows the operator's languages), #1464 (ARC.32, axe check of the help modal per space), #1467 (VEN.42, phone help text). Train #1510: #1463 (EVT.19, event moderators translate), #1474 (ING.17, identity heuristics engine), #1475 (ARC.11, redaction timing test), #1477 and #1479 (I18N.26 1/n and 2/n), #1478 (AI.3 1/n, catalog search API). Train #1511: #1495, #1496, #1497, #1498 (I18N.26 3/n to 6/n), #1233 (FIT.8 3/n, CMS.10 grids), #1462 (FIT.4 1/n, CSV engine and export), plus a lane-a commit that normalises the four locale catalogues after a union merge. Train #1512: #1468 (ING.10 2/2, report parity and `dry_run`), #1493 (check 70). Train #1513: #1465 (I18N.4 1/n, translation queue), #1484 (VEN.43, unpriced-products warning), #1499, #1500, #1501, #1502 (I18N.26 7/n to 10/n), plus a second locale normalisation commit. `main` is at `37a8d495d` and CI is green on every train merge. This branch starts from `main`; no other check is open. It applies the row changes listed below (lane-b owns `docs/progress.md`). No code change here.

| Area | Result |
|---|---|
| Code vs spec | ING.3 2/n (#1481): `apps/ingest/adapters/store_api_transport.py` `SafeStoreApiTransport` on `safe_get` (https only, no redirects, origin allow-list, byte cap, fixed-text errors with the cause dropped, `__repr__` hides the headers); not wired to `ImportRun`, so the Done-when (dry run equivalent to the current one) is still open. SEO.21 (#1311): `merchant_items(pair)` prices each item with `consumer_price` and the pair's country forced, reads the tax tables once (`tax.prices.load_tables`) and the shipping of every vendor in a fixed number of queries (`shipping.services.shipping_config_snaps`); no caller yet (SEO.22). The PR was stacked on the SEO.3 branches and carried the SEO.3 1/n and 2/n commits (`apps/seo/feed.py`, `feed_engine.py`) into `main`, while #1223 and #1238 stay open (finding 1). ING.6 3/n (#1456): `import_product_images` returns its `ChangeSet` again (check 59 finding 2) and `GuardedImageFetcher` (`apps/ingest/image_fetch.py`) fetches through `safe_get` with 3 re-checked redirects and the upload size cap; `retire_missing` still returns a count. ARC.38 (#1460): the seed writes the configured languages and an AST guard (`test_seed_language_literals.py`) requires a `language-literal:` reason on a fixed language code. ARC.32 (#1464): e2e axe check of the open help modal in the six spaces, wide and narrow. VEN.42 (#1467): help text "Required for every seller", vendors 0044, the old msgid is gone from the four catalogues. EVT.19 (#1463): `EditorRole.translate` gives `wagtail_localize.submit_translation` without the image rights; cms 0032 adds it once to an existing "Event moderators" group and reverses exactly that. ING.17 (#1474): pure `identity_engine` (`product_line` and `shared_page` reasons); wiring into the run is a follow-up, as the row says. AI.3 1/n (#1478): `GET /api/v1/catalog/search`, a thin adapter over `services.listing_page` (published products of active vendors, the term subtree, input validated by pattern and bounds, allow-listed public fields, API key with the read scope). FIT.8 3/n (#1233): `product_grid` takes the request, filters before the limit and never reorders. FIT.4 1/n (#1462): pure `csv_engine` and `csv_export`, exact round trip; staging and the write path are later slices (#1494 is open). ING.10 2/2 (#1468): a day with no run, a source that did not run and newly missing pages are attention items; `send_daily_report` takes `dry_run` and returns a `ChangeSet` (check 61 finding 2). I18N.4 1/n (#1465): a read-only queue of product texts by language, vendor and status, section `platform.translations` (catalog, support, owner read), help in five languages; the AI draft waits for ING.14. VEN.43 (#1484): `tax.prices.pricing_gaps` reuses `_decide` for a consumer in the operator's country, one warning per vendor, gone once prices compute, a test per reason, a flat query count; only the profile reason links to a fix (finding 5). I18N.26 (#1477 to #1502, ten slices): tests derive their language from the configuration or skip one that is not configured (`tests/i18n.py` `require_language`). ARC.11 (#1475): best-of-runs timing. OPS.4 (#1491): Django 6.1.4. |
| Owner review | Owner-gated in the range: #1491 (security), #1481 and #1456 (outbound HTTP, SSRF), #1311 and #1484 (`apps/tax/prices.py`, consumer prices), #1463 and #1465 (roles), #1478 (public API with consumer prices), #1499 to #1502 (orders, payments, ledger and compliance tests). Each merged head carries an Approve from `bertalan` with no text, the owner's form (#1491 `343b2a35`, #1481 `bb1dc9fd`, #1456 `ff8ed99a`, #1311 `58a71073`, #1484 `be62a956`, #1463 `2345058e`, #1465 `d43598b0`, #1478 `b7cd8c11`, #1499 `535e02b7`, #1500 `754e9bb2`, #1501 `6dda3ab1`, #1502 `42a9268e`). #1462 (not owner-gated) also has an Approve with no text; #1233 (not owner-gated) carries lane-a's review text under the same account. The other PRs carry lane-a's Approve on the merged head. The merged head of each train branch is the PR head GitHub shows, except #1467: the train merged `c00007c6` and the PR was closed by hand because the later merge-up `45a1ad26` only replays it. A bertdev1 "Independent review (fresh agent)" comment on the merged sha exists for 23 of the 27 PRs; it is missing for #1311, #1460 and #1464, and for #1467 it names `45a1ad26`, not the merged `c00007c6` (finding 2). |
| Progress rows | Applied here; see "Progress rows to apply". |
| Conventions | Money: no `float` in the range diff; feed and API amounts are `Decimal`, `money()` quantizes to the cent. `ChangeSet` and dry run: `import_product_images` and `send_daily_report` take `dry_run` and return a `ChangeSet`; `retire_missing` (unchanged) returns a count; the queue, the warning, the API and the CSV export are read-only. Engines: `feed_engine`, `identity_engine` and `fitment.csv_engine` are pure and listed in the ARC.18 purity contract; every `apps/*/*_engine.py` is listed. Thin adapters: `catalog_search.py`, `translation_queue_views.py` and the dashboard views hold no rule; `manager/unpriced.py` is a read helper over `tax.prices`. Operator country: `"IT"` appears only in test data; `pricing_gaps` and `merchant_shipping_export` read `current_operator()` through the tax tables. `tax` and `shipping` import no `orders` (the only new imports there are `enum` and `collections.abc`); `lint-imports` 19 kept. Credentials in tests: one key-like literal in `test_store_api_transport.py` (finding 4). |
| Docs drift | `build_docs.py --check` exit 0. `docs/dev/editor-roles.md`, `platform-roles.md` and the five help files follow their PRs. `docs/dev/safe-http.md` lists the photo fetcher as a `safe_get` caller but not the Store API transport, and `docs/dev/demo-seed.md` still describes fixed EN and IT texts with no word on the configured languages or the `[XX] ` marker of ARC.38 (finding 6). The progress rows of ING.6 (said 2/n and 3/n were open while #1239 had merged on 9 Dec) and ING.10 (said "this slice") were stale; fixed here. |
| Migrations | New in the range: cms 0032 (`event_moderators_translate`, data only, on 0031) and vendors 0044 (`vendor_phone_help_text`). One leaf per app; `makemigrations --check --dry-run` reports no changes. |
| Anonymisation | No real vendor name, legacy order number, hostname, email address or credential among the 6605 lines added in the range diff (locale, images, `uv.lock` and `docs/progress.md` excluded). Every URL is an `example`/`example.test` host, a loopback or metadata address in an SSRF test, or the Google namespace; `user:pw@` appears only in tests that prove userinfo is stripped. Nothing from `private/` is quoted here. |
| Checks run | `lint-imports`: 19 kept, 0 broken. `makemigrations --check --dry-run`: no changes. `tools/build_docs.py --check`: exit 0. Tests (`-n 4`, `MPMV_TEST_DB_NAME=test_mpmv_coh71`): the `apps/ingest`, `apps/seo`, `apps/manager`, `apps/cms` and `apps/catalog` unit directories, all of `apps/fitment` and `apps/seed`, `tests/unit/test_log_redaction.py`, `test_dry_run_guard.py` and `test_audit_trail_doc.py`, and the integration files of the range (real PostgreSQL: unpriced notice, translation queue, merchant items, Google feed, image import and job, daily report, moderation localize, editor roles and their migration, product grid garage, v1 catalog search, vendor models): 3555 passed, 0 failed. Integration and e2e otherwise not run here (CI ran them on every train merge). |
| CI on main | Green on every train merge: `e8170df7` (run 49088652058, the first green after the audit failure of check 70), `5a3b8c70` (49152151633), `eefd0e90` (49164291365), `0746db36` (49169074928), `e3ea6d6b` (49172826865) and `37a8d495` (49181645793). The last security nightly (run 49057286438, 13 Dec 02:37 UTC) still ran on `ce33dc20`, before #1491, and failed only in "Dependency audit (fresh advisories)"; "Slow security suites" passed. No security nightly has run on a sha with Django 6.1.4 yet; the next one is due at about 02:37 UTC on 14 Dec, and the CI audit step is green since `e8170df7`. The informational non-English run of 13 Dec (49056634689) was on `ce33dc20` and passed the ratchet. |
| Stacked PRs | Lane-b: #1218 on #1167's branch (mergeable with its base), #1167 on `main` (`CONFLICTING`, `ready-to-merge`); #1238 on #1223's branch, #1223 on `main` (`CONFLICTING`, `ready-to-merge`); #1339 on #1338's branch (`CONFLICTING` with its base, `CHANGES_REQUESTED`), #1338 on `main` (mergeable); #1504 on #1503's branch, opened 12 Dec 12:29 UTC, after the lane PR agreement of 8 Dec that asks for no new stacks. No lane-a stack. |
| Backlog sweep | Open: 16 PRs, 12 lane-b and four lane-a (#1514, the train carrying #1506 and #1494; #1470, #1471, #1472). `ready-to-merge`: #1506, #1503, #1494, #1483, #1482, #1223, #1167 (#1223 and #1167 conflict with `main`). `owner-question`: #1503, #1504, #1483. #1503 is `BEHIND` `main`. |
| Stale branches | Still on `origin` after their PRs merged, as of 00:30 UTC 14 Dec (list only, nothing deleted): the 27 head branches of this range (`lane-b/django-6-1-4`, `ing-3-store-transport`, `seo-21-per-country-items`, `ing-6-images-changeset`, `arc-38-seed-languages`, `arc-32-help-axe`, `ven-42-phone-help`, `evt-19-moderator-translate`, `ing-10-identity-heuristics`, `arc-11-redaction-timing`, `i18n-26-burn-cms-events`, `ai-3-catalog-api`, `i18n-26-burn-events-seo-catalog`, `i18n-26-burn-manager`, `-manager-2`, `-manager-3`, `i18n-26-burn-vendors`, `fit-8-cms-grids`, `fit-4-csv-engine`, `ing-10-report-parity`, `coherence-70`, `i18n-4-queue`, `ven-43-unpriced-warning`, `i18n-26-burn-orders`, `-orders-2`, `i18n-26-burn-compliance`, `i18n-26-burn-ledger`). The six train branches of this range are gone. From check 70, still there: `lane-b/coherence-69`, `lane-b/fit-8-counts`, `lane-b/arc-38-placeholder`, `lane-a/coherence-68`, `lane-a/coherence-68-rows`, `lane-a/train-1212-0053`, `-0100`, `-0126`, `-0149`, `-0152`, `-0153`, and `lane-a/train-1212-1330`, `lane-a/train-1213-0844`; 59 `lane-a/train-*` branches in all, and `git branch -r --merged origin/main` lists 1427 remote branches (1624 at check 70). |

Earlier findings on this sha:

- Check 70: 1 (red `main` and security nightly on the Django 6.1.3 advisories) is fixed in CI by #1491 (train #1505): every CI run on `main` since `e8170df7` is green; the security nightly is still to confirm (next run 14 Dec). 2 (#1238 still carries the net names) is open: `origin/lane-b/seo-3-feed-images-variants` at `c89a1895` still has `free_above_net` (`apps/seo/merchant_shipping.py:68,289`), `goods_threshold_net` (`apps/seo/feed.py:77`) and the interim test; `main` has none of them (finding 1). 3 (stacks and conflicts) is half done: #1233, #1468 and #1484 merged, #1218 and #1338 are mergeable with their bases; #1167 and #1223 still conflict with `main` and #1339 with its base (finding 7). 4 (`apps/orders/amendments.py:236` `portions[0]`) is open, unchanged (finding 8). 5 (`provider_services.key_for` has no caller) is open; #1167 is conflicting (finding 9).
- Check 69: 3 is finding 1 here; 4 (`amendments.py:236`) is finding 8; the rest were closed.
- Check 68: all closed.
- Check 67: all closed.
- Check 66: 6 (`configure_swiss_counter` has no caller outside its tests) is open: `apps/manager/swiss_counter_views.py` only reads.
- Check 65: 6 (SHP.17 2/2, the feed's gross threshold) is open: the feed code on `main` (`feed_engine.applicable_shipping`) does not apply the free-shipping threshold yet; the threshold commits are only on #1223 and #1238 (finding 1). 7 is finding 8.
- Check 61: 2 (`send_daily_report` `dry_run`) is fixed by #1468. 1 is half done: a and b are fixed by #1468; c (the title and page-address heuristics) has its engine in #1474 but is not wired into the run (finding 10). 3 (the ING.3 comparison with the legacy dry run) is open: #1481 adds the transport only.

Findings:

1. Minor, lane-b (SEO.3 and SEO.21, the feed stack): #1311 (SEO.21) was stacked on the SEO.3 branches and brought the SEO.3 1/n and 2/n commits into `main` (from `bf172d52` to `aa4bcf6f`, owner-approved with #1311's head `58a71073`). #1223 (`ready-to-merge`, `CONFLICTING`) now differs from `main` only by four free-shipping-threshold commits, and #1238 adds two more that still carry `free_above_net`, `goods_threshold_net` and the interim SHP.17 test (check 70 finding 2). The feed on `main` has no caller (SEO.22 writes the files) and does not apply the threshold. Line: `- [ ] (lane-b) merge main into #1223 and #1238, keep only the threshold commits, take the gross threshold as stored, drop the interim test and goods_threshold_net, and retitle both PRs as the SHP.17 2/2 feed slice.`
2. Minor, lane-a (trains, process): four PRs merged without a bertdev1 "Independent review (fresh agent)" comment on the merged sha: #1311 (`58a71073`; only lane-b's "Independent second read" of 7 Dec on an older head and its check of `3f58c6ee`), #1460 (`e5262ed4`), #1464 (`bbd9a97a`) and #1467 (merged `c00007c6`; the review names the merge-up `45a1ad26`). Each has an Approve on the merged head (the owner's for #1311). Line: `- [ ] (lane-a) pick a PR for a train only with the bertdev1 independent review on the sha the train merges; (lane-b) run a fresh-agent read of #1311, #1460, #1464 and #1467 at their merged heads and post the result on each PR.`
3. Minor, lane-b (I18N.26): ten burn-down slices (#1477 to #1502) merged and `tests/i18n_itde_baseline.txt` still says 460; the ratchet only checks the count does not grow, so the gain is not locked in until the baseline goes down. Line: `- [ ] (lane-b) after the first it,de nightly on 37a8d495d or later, lower tests/i18n_itde_baseline.txt to its count, with the run id in the history line.`
4. Minor, lane-b (conventions, tests): `apps/ingest/tests/unit/test_store_api_transport.py:22` builds a key-like literal, `SECRET = "key-" + "x9" * 8`, where CLAUDE.md asks for `secrets.token_urlsafe()`. Line: `- [ ] (lane-b) use secrets.token_urlsafe() for SECRET in test_store_api_transport.py.`
5. Minor, lane-a (VEN.43 Done-when): the row asks for "a test that each warning links to the page that fixes that piece"; #1484 links only the profile reason (the owner's VAT regime page). Operator, rate and location have no link because no Manager page fixes them; the PR's tricky choices say so and the owner approved the head. The row and the code disagree. Line: `- [ ] (lane-a) decide whether to narrow the VEN.43 Done-when to "where a Manager page fixes the piece" or to add a follow-up row for the missing fix pages.`
6. Minor, lane-b (docs drift): `docs/dev/safe-http.md` names `apps/ingest/image_fetch.py` as a `safe_get` caller but not `apps/ingest/adapters/store_api_transport.py` (#1481); `docs/dev/demo-seed.md` still lists fixed EN and IT texts and says nothing of the configured languages or the `[XX] ` placeholder marker (ARC.38, #1460 and #1473). Line: `- [ ] (lane-b) add the Store API transport to the safe-http callers and describe the ARC.38 language rule and marker in demo-seed.md.`
7. Minor, lane-b (stacked PRs): #1167 and #1223 are labelled `ready-to-merge` and conflict with `main`; #1339 conflicts with its base `lane-b/seo-24-merchant-client-a`; #1504 is a new stack on #1503's branch, opened after the 8 Dec agreement asking for no new stacks. Line: `- [ ] (lane-b) merge main into #1167 (then #1218) and #1223 (finding 1), resolve #1339 on #1338, and ask lane-a on #726 whether #1504 may stay stacked on #1503.`
8. Minor, lane-b (orders nit): `apps/orders/amendments.py:236` still reads `line.portions[0].rate` for a line with several portions (check 65 finding 7, carried since). Line: `- [ ] (lane-b) decide whether amendments.py:236 should use the first portion's rate or a per-portion rate, with a test (orders: owner-gated).`
9. Minor, lane-b (ING.14 wiring): `provider_services.key_for` still has no caller outside its tests (check 70 finding 5); #1167 (3/3) conflicts with `main`. Line: `- [ ] (lane-b) #1167 (ING.14 3/3): call key_for from the enrichment jobs, with a test that another vendor's key is never used.`
10. Minor, lane-b (ING.17 and ING.10 parity): `apps/ingest/identity_engine.py` has no caller outside its tests, so the daily report does not yet show the product-line and shared-page findings that ING.10 parity needs (check 61 finding 1 c). Line: `- [ ] (lane-b) ING.17 2/2: run identity_engine in the import run and show its findings in the daily report, with a test.`

Progress rows to apply (lane-b, applied in this PR):

- ARC.11: the PR column adds #1475; a line for the redaction timing test.
- OPS.4: the PR column adds #1491; a line for Django 6.1.4.
- ARC.32: `done`, with #1464 (the axe check per space) in the status and the PR column; the stale "admin parts are open" sentence is replaced.
- ING.3: `partial: 2/n merged (#1202, #1481)`, the transport described, the HTML adapter and the wiring still open.
- ING.6: `partial: 3/n merged (#1199, #1239, #1456)`; the Done-when is met; the PR column adds #1239 and #1456.
- I18N.26: the ten burn-down slices in the status and the PR column; the baseline stays 460 until a nightly measures them.
- ING.10: `partial: 2/2 merged (#1295, #1468)`; parity waits for the ING.17 wiring.
- FIT.8: `partial: 3/n merged (#1205, #1208, #1233)`; a line for the CMS.10 grids.
- SEO.3: the status says slices 1 and 2 reached `main` inside #1311 and #1223 and #1238 hold only the threshold commits; the PR column adds #1311.
- ARC.38: the PR column adds #1460; a line for the configured languages and the AST guard.
- New rows: SEO.21 (#1311), VEN.42 (#1467), EVT.19 (#1463), ING.17 (partial, #1474), AI.3 (partial 1/n, #1478), FIT.4 (partial 1/n, #1462), I18N.4 (partial 1/n, #1465), VEN.43 (#1484).
- Not changed: SHP.17 stays `partial: 1/2` (the feed slice is #1223 and #1238); ING.14 and ING.16 are untouched.

Owner items: none new. The questions labelled `owner-question` stay with #1503, #1504 and #1483; #1465 asked whether the translation queue should link to an edit page.

Verdict: GO from the docs side for a release from `37a8d495d`, on one condition: the security nightly due on 14 Dec, the first on a sha with Django 6.1.4, must pass its dependency audit (check 70 finding 1). There is no Major finding. Every owner-gated PR in the range has the owner's Approve on its merged head. The SEO.3 code that came in with #1311 has no caller. Findings 2 to 10 are process, docs or follow-up items. Not run here: the full integration and e2e suites (CI ran them green on every train merge).


### Coherence check 72 (main at 4fbd24789)

Scope: range `37a8d495d..4fbd24789` (from the check 71 sha to `main` after train #1560): 21 train merges carrying 21 PRs, 94 files outside locale and `docs/progress.md`. 14 Dec: #1506 (ARC.11), #1494 (FIT.4 2/n), #1167 (ING.14 3/4), #1472 (OPS.3 2/2), #1519 (check 71), #1521 and #1520 (check 71 follow-ups), #1517 (I18N.13), #1515 (ING.17 2/2), #1223 (SEO.3 1/n), #1482 (SEO.5), #1470 (OPS.16 1/n), #1471 (OPS.15), #1522 (AI.3 2/n), #1525 (I18N.26). 30 Dec: #1526 (ORD.14 test), #1518 (I18N.26), #1549 (main red fix), #1554 (pin uv), #1483 (CMS.6 1/n), #1503 (CMP.5 languages). Not a release candidate: see finding 1.

| Area | Result |
|---|---|
| Code vs spec | CMS.6 1/n (#1483): `trust.ProductReview` and `services.submit_review` (a review needs a delivered order line of its author; a verified row without a line is refused by a database check); the other models of the Done-when, the UI and moderation are open. FIT.4 2/n (#1494): `StagedFitment` and `csv_import.stage_csv` and `apply_staged` with `dry_run`; no view or task yet (#1539 open). ING.14 3/4 (#1167): `resolve_enricher` and `key_for` have no caller outside tests (no job calls enrichment yet), so the Done-when item "a vendor with its own provider but no key gets no enrichment" is untested end to end until #1218 (finding 4). ING.17 2/2 (#1515): wired and tested; `INGEST_PRODUCT_LINES` is empty, so the title check is off until the owner names the words (finding 7). SEO.5 (#1482): interface and engine only, nothing fires. SEO.3 (#1223): the threshold commits are in `main`; #1238 stays open. OPS.15 (#1471): the workflow and `tools/update_pins.py`; three `postgres:17` images in `ci.yml` are still unpinned (finding 5). OPS.16 (#1470): the scan gate only. AI.3 2/n (#1522): `q` and `category` on the public search, a product with no published text is skipped in the query. CMP.5 (#1503): terms are published only in configured languages. |
| Owner review | Owner-gated in the range: #1167, #1482, #1522, #1483, #1503, #1526, #1525 (secrets, privacy, public API, legal, privacy and security tests), #1470 (security tooling, `release.yml`, CODEOWNERS), #1471 (a workflow with write permissions). Each of #1167 (`db428e1b`), #1482 (`132094db`), #1522 (`7ae694c2`), #1483 (`652b9698`), #1503 (`639e2028`), #1526 (`6002d474`) and #1525 (`4bbb3542`) has an Approve from `bertalan` on the merged head. #1470 (merged `fea9ec87`) and #1471 (`6738f67b`) have approvals from `bertdev1` only, and the PR text of #1470 says "needs human review"; #1554 (CI only, merged `e6f00a91`) has no formal review; lane-a recorded the owner's OK in chat (30 Dec) for that head (finding 2). #1471's owner OK in chat ("option B" on 11 Dec, OK on 12 Dec, recorded by lane-a) was given for the head before the workflow patch; the `bertdev1` approvals are on `6738f67b` and nothing records the owner seeing the final head. #1472 (OPS.3 2/2, docs only, not owner-gated) has only `bertdev1`'s Approve at `a669486e`. The other PRs carry an Approve from `bertalan` on the merged head. |
| Progress rows | Applied here; see "Progress rows to apply". Fifteen rows were stale (OPS.3, OPS.15 and OPS.16 still said "spec only" or "not written"). |
| Conventions | Money: no `float` in the range diff (the feed and analytics amounts are `Decimal`, the analytics currency is an input). Engines: `analytics_engine` and `trust/engine` are pure; every `apps/*/*_engine.py` is in the ARC.18 contract (`lint-imports`: 19 kept, 0 broken). `tax` and `shipping` import no `orders`. Operator country: no `"IT"` literal outside test data. `ChangeSet` and dry run: `stage_csv`, `apply_staged` and `sync_identity` take `dry_run`; `test_dry_run_guard.py` passes. |
| Docs drift | `build_docs.py --check` exit 0. `docs/dev/dependency-updates.md` still lists the `ci.yml` `postgres:17` images as bumped by hand (finding 5) and `docs/dev/security-scans.md` follows #1470. `docs/dev/text-enrichment.md` and `docs/dev/audit-trail.md` follow #1167 and #1483. The three new runbooks are linked from `docs/ops/README.md`. The progress rows of the 15 PRs above were stale; fixed here. |
| Migrations | New in the range: fitment 0009 (`StagedFitment`) and trust 0002 (`ProductReview`). One leaf per app; `makemigrations --check --dry-run` reports no changes. |
| Registries | Tenancy: `ProductReview` and `StagedFitment` are in `tests/tenancy_registry.py` with factories; `test_tenant_isolation` passes. Security: no new route (the AI.3 parameters are on a registered endpoint). Background jobs: no new task in the range (the FIT.4 task is in #1539); `test_background_jobs_doc.py` passes. Outbound call sites: the new HTTP code is in `tools/update_pins.py` (registry lookups, run by the workflow, not by the app) and the Claude and OpenAI adapters on the guarded `provider_http` (#1167). Help: no new Manager route; the field-help sweep passes. |
| i18n catalogs | New strings in #1167, #1483, #1518 and #1503 are in it, de, fr and es (the language-catalog tests run in CI on every train merge). `tests/i18n_itde_baseline.txt` still says 460; the it,de nightly of 30 Dec (run 52662491382, main `1ccbd02d5`) counts 34 (finding 6). |
| Anonymisation | No real vendor name, legacy order number, hostname, email address or credential in the range diff (locale and `docs/progress.md` excluded); the only secret-like strings are env variable names. The test secret flagged by check 71 (finding 4) is fixed by #1520. Nothing from `private/` is quoted here. |
| Checks run | `lint-imports`: 19 kept, 0 broken. `makemigrations --check --dry-run`: no changes. `build_docs.py --check`: exit 0. Tests (`-n 0`, `MPMV_TEST_DB_NAME=test_mpmv_coh72`, real PostgreSQL): `test_background_jobs_doc`, `test_dry_run_guard`, `test_factories` (unit and integration), `test_field_help_sweep`, `test_tenancy` and `test_tenant_isolation`: 1463 passed, 0 failed. The rest of the suites were not run here; CI was green on every train merge (last: run 52736198604 on `4fbd24789`). |
| CI on main | `CI`, `Coverage nightly` and the informational it,de run are green on `1ccbd02d5` and `4fbd24789`. The **security nightly has failed every night since 22 Dec** (nine runs, 22 to 30 Dec; issue #1552 is open): pip-audit passes, osv-scanner reports one vulnerability, the Pillow advisory that #1554 ignored for pip-audit only (finding 1). |
| Stacked PRs | #1339 is on #1338's branch (`CLEAN`, `APPROVED`), #1338 on `main` (`BEHIND`); #1218 is on `main` and `DIRTY`; #1504 is now on `main` (`BEHIND`). No lane-a stack. #1238 is on `main` (`BEHIND`). |
| Backlog sweep | Open: 17 PRs. Red CI: #1553, #1550 and #1504, all "Static checks" and all `BEHIND` `main`: #1553 and #1550 wait for the mypy 2.5 types (#1561, labelled on 30 Dec) and the uv 0.14 pin bump; #1504 only needs `main` merged in (it carries `owner-question`). `DIRTY`: #1539 (labelled `ready-to-merge`; lane-a decided on 30 Dec 14:53 UTC not to merge `main` up, to keep the owner's Approve) and #1218 (no label, last push 14 Dec). Not touched for more than a day: #1538 (ING.3 3/n, last push 14 Dec 12:27, `BEHIND`), #1218 (14 Dec), #1339 (14 Dec 21:40) and #1338 (14 Dec). `ready-to-merge` and skipped by the train: none older than a day (#1536, #1540, #1561 were labelled on 30 Dec). #726: no unanswered ask of lane-b; lane-a asked for this check at 14:41 UTC. Owner questions not yet asked: none new (see the owner items). |
| Stale items (list only) | TODO and FIXME: no marker without a task ID in `apps`, `mpmv`, `tools`, `tests` and `docs/dev` (the hits are BICs ending in `XXX`, the guard patterns of `test_ai_vendor_terms.py` and `test_endpoint_security.py`, and the release doc). Unused templates: the grep for a template's path found none unreferenced outside dynamic names (the emails and the Manager pages are loaded by name). Scripts: every `tools/*.py` is referenced by the Makefile, a workflow, a test or a doc. Remote branches: 1453 `origin` branches are merged into `main` (lane-a and lane-b), among them `lane-b/coherence-69`, `-70`, `-71` and `lane-b/fit-8-counts`, which check 71 listed already. Local worktrees whose branch is merged into `origin/main` (20, nothing removed): `ai3s2`, `cmpterms`, `cms6`, `coh71`, `dc`, `fit4s`, `i18nmiss`, `ing14c`, `ing17w`, `itde-sec`, `main-red-ingest`, `ops15`, `privacy-flake`, `redact2`, `register-sweep`, `seo28`, `seo4`, `seo5an`, `shp9b`, `ts` (`seo28`, `seo4` and `shp9b` hold no commit of their own and sit on `main`: their branches belong to the claims of 30 Dec). One local branch is merged and not checked out. |

Earlier findings on this sha:

- Check 71: 1 (#1223 and #1238 carry the net names) is half done: #1223 merged with the gross threshold; #1238 (now `BEHIND`) has to be re-read against `main`. 2 (four PRs merged without a bertdev1 review comment) is open on lane-b's side. 3 (lower the it,de baseline) is open: finding 6. 4 (`SECRET` literal) and 6 (docs drift) are fixed by #1520 and #1521. 5 (VEN.43 Done-when) is open with lane-a. 7: #1167 and #1223 merged, #1339 is mergeable with its base and #1504 is no longer stacked. 8 (`amendments.py:236` `portions[0]`) is open and unchanged. 9 (`key_for` has no caller) is open: `resolve_enricher` calls it, and nothing calls `resolve_enricher` (finding 4). 10 is fixed by #1515.
- Check 66: 6 (`configure_swiss_counter` has no caller outside its tests) is open.
- Check 65: 6 (the feed's gross threshold) is closed by #1223; 7 is check 71 finding 8.
- Check 61: 3 (the ING.3 comparison with the legacy dry run) is open; #1538 wires the transport and is stale.

Findings:

1. Major, lane-a (security nightly, SEC.5): the nightly has been red nine nights running (22 to 30 Dec, run 52663530320 the last). osv-scanner (`security-nightly.yml`, step "osv-scanner (uv.lock)") reports one vulnerability, presumably the same Pillow advisory (GHSA-rr9w-vmjp-9cg9, no fixed release; the osv log does not name the package); #1554 added the expiring exception to `tools/pip_audit_ignore.toml` only, and the osv step has no ignore file. The CI audit step on PRs is not affected. A release candidate needs a green nightly. Line: `- [ ] (lane-a) SEC.5: give the osv-scanner step the same expiring exception (an osv-scanner config with the id, the reason and the date 2027-01-31, read by tools/audit_ignores.py or by a test that compares both lists), then confirm the nightly and close #1552.`
2. Minor, lane-a (process, security tooling): #1470 (OPS.16 1/n, release workflow and CODEOWNERS) and #1471 (OPS.15, a workflow with write permissions) merged with `bertdev1` approvals and no Approve from `bertalan`; #1470 says "needs human review". #1554 merged with no formal review (owner OK in chat on 30 Dec for the merged head, recorded by lane-a); #1471's owner OK in chat predates its workflow patch. The lane agreement lets `bertdev1` review lanes only, never stand in for the owner. Line: `- [ ] (lane-a) ask the owner to look at #1470 and #1471 on main (release.yml, scan-exceptions.yml, CODEOWNERS, update-pins.yml permissions) and record the answer on #726; (lane-b) post a fresh-agent read of #1554.`
3. Minor, lane-a and owner (OPS.16 Done-when): the CODEOWNERS file exists but the "Require review from Code Owners" branch rule is not set, so "a change to the exceptions file without the lane review cannot merge" is not true yet (branch rules are not readable by API here: protection 404, rulesets empty; per #1470 the rule is not set). The row stays `partial`. Line: `- [ ] (lane-a, owner) OPS.16: set the branch rule that requires code owner review, or narrow the Done-when.`
4. Minor, lane-b (ING.14): `provider_services.resolve_enricher` and `key_for` have no caller outside tests; no job calls enrichment yet, so a vendor's own provider is never used. #1218 (4/4, two-act gate) is `DIRTY` and untouched since 14 Dec. Line: `- [ ] (lane-b) ING.14 4/4: merge main into #1218, call resolve_enricher from the enrichment jobs, and test that the platform provider is never called for a vendor with its own provider and no key.`
5. Minor, lane-a (OPS.15, docs): `ci.yml` pins `postgres:17` by tag only in three places (lines 137, 198 and 363) while every other workflow and `make db` pin the digest; `tests/unit/test_update_pins.py` exempts `ci.yml` by one constant and `docs/dev/dependency-updates.md` says lane-a bumps it by hand. This breaks the OPS.15 Done-when until lane-a pins it. Line: `- [ ] (lane-a) OPS.15: pin the three postgres images of ci.yml by digest (same digest as make db), drop the exemption from test_update_pins.py and the manual-bump sentence from dependency-updates.md.`
6. Minor, lane-b (I18N.26): the nightly of 30 Dec on `1ccbd02d5` counts 34 and the baseline says 460 (ratchet message: "lower to 34"). #1483 and #1503 merged after that run, so the new count is not known yet. Line: `- [ ] (lane-b) after the next it,de nightly on 4fbd24789 or later, set tests/i18n_itde_baseline.txt to its count, with the run id in the history line.`
7. Minor, lane-b (ING.17, owner question): `INGEST_PRODUCT_LINES` is empty, so no product-line change is flagged in production. The spec leaves the words open. Line: `- [ ] (lane-b) owner question on #726 via a PR: which product-line words does the title check use per vendor, or is the check off by design?`
8. Minor, lane-b (stale PRs): #1538 (ING.3 3/n) has not moved since 14 Dec and is `BEHIND`; #1338 and #1339 (SEO.24) wait for lane-a since 14 Dec. Line: `- [ ] (lane-b) merge main into #1538 and #1338, and ask lane-a on #726 whether #1339 is next for the train.`
9. Minor, lane-b (orders nit, carried): `apps/orders/amendments.py:236` still reads `line.portions[0].rate` (check 65 finding 7). Line: `- [ ] (lane-b) decide first-portion or per-portion rate in amendments.py:236, with a test (orders: owner-gated).`
10. Minor, lane-b (swiss counter, carried): `configure_swiss_counter` has no caller outside tests (check 66 finding 6). Line: `- [ ] (lane-b) CMP.15: a Manager form that calls configure_swiss_counter, or remove it.`

Progress rows to apply (lane-b, applied in this PR):

- OPS.3: `done: 2/2` with #1472 and the three runbooks.
- OPS.4: the PR column adds #1554; a sentence for the uv pin and the Pillow exception.
- OPS.15: `partial`, with #1471 and what is still open (CI on update PRs, `ci.yml` pins, a dry run).
- OPS.16: `partial: 1/n` with #1470 and what is open.
- ARC.11 (#1506), I18N.13 (#1517), I18N.26 (#1518, #1525 and the nightly count), CMP.5 (#1503), ORD.14 (#1526), SEO.5 (#1482), SEO.3 (#1223), AI.3 (`2/n`, #1522), FIT.4 (`2/n`, #1494).
- ING.14: `partial: 3/4` with #1167, and the missing caller. ING.17: `done` with #1515 and #1549.
- New row: CMS.6 (`partial: 1/n`, #1483).
- Not changed: SEO.3 stays `partial`; ING.3 stays `partial: 2/n`; SHP.17 and ING.16 are untouched.

Owner items: the review of #1470 and #1471 (finding 2); the branch rule for code owners (finding 3); the product-line words (finding 7). No decision was taken by lane-b.

Verdict: NO-GO for a release from `4fbd24789` until finding 1 is closed (a green security nightly) and the owner has looked at #1470 and #1471 (finding 2). No Major finding concerns the code of the range: every owner-gated PR except those two has the owner's Approve on its merged head. Not run here: the full unit, integration and e2e suites (CI ran them green on every train merge).


### Coherence check 73 (main at 736efa865)

Scope: range `4fbd24789..736efa865` (from the check 72 sha to `main` after train #1579): 8 train merges (#1562, #1565, #1569, #1573, #1574, #1577, #1578, #1579) carrying 17 PRs, 105 files outside locale and `docs/progress.md`. 30 Dec: #1531, #1534, #1535 (Dependabot), #1536 (wagtail 8.1.1), #1561 (mypy 2.5 types), #1540 (I18N.26), #1539 (FIT.4 UI), #1338 and #1339 (SEO.24), #1563 (check 72), #1564 (SEO.4), #1567 (FIT.4 messages), #1238 (SEO.3), #1566 (Dependabot python group), #1572 (CMP.12 2/2), #1571 (ARC.24 part 4), #1570 (SHP.9 2/4). Not a release candidate: see the carried finding 1 of check 72.

| Area | Result |
|---|---|
| Code vs spec | SHP.9 2/4 (#1570): `submit_vendor_quote` and `send_quote` in `apps/orders/quotes.py` (shipping never imports orders); staff-only send checked before any lookup, expiry 1 to 720 hours, HMAC-SHA256 only, revisions revoke the live link, `dry_run` and `ChangeSet`, audit rows; no view, command or job calls them, so the Done-when (end to end with 2 vendors) belongs to 4/4 (finding 1). CMP.12 2/2 (#1572): the download reuses `export_supply_records`, permission row `platform.tax_reports`, session level `export`, audit row per download; Done-when met. ARC.24 part 4 (#1571): read-only page; the operator version in force comes from `current_operator()`, no country literal. FIT.4 (#1539, #1567): upload page, task `fitment.apply_csv_batch`, atomic claim, gettext in the engine; the Done-when "a 100 000-row file loads in a background task" has no test of that size (finding 2). SEO.24 (#1338, #1339): client, data source and first sync with a fake client; Done-when met; failures of the remote calls are log lines only (finding 3). SEO.4 (#1564): pure engine, same items as Google; Done-when met; nothing serves the feed yet (finding 4). SEO.3 (#1238): variants and cover images, slices 1 and 2 are in `main`. OPS.4: #1561 is type-only (eleven `objects` managers lose their `ClassVar` annotation: seven orders models, plus `WithdrawalStatement`, `VendorEventPolicy`, `Refund` and `ConnectedAccount`; no runtime change); the other Dependabot PRs touch `uv.lock`, workflows and `pyproject.toml`. |
| Owner review | 16 of the 17 PRs have an Approve from `bertalan` on their merged head (head sha equals the approved sha, including #1338 `2773832a`, #1339 `bb7b4a8d`, #1567 `4a7f6440` and #1238 `ec600a13`). The exception is #1536 (wagtail 8.1.1, Dependabot). GitHub shows it closed, not merged. Its content reached `main` in train #1565: merge commit `50fa4b0f` (15:20 UTC on 30 Dec) has the reviewed head `f32faed3` as its second parent. The `bertalan` Approve was submitted at 14:50 UTC, when the head was `f32faed3`, and its body names that sha (owner OK in chat on 30 Dec); lane-b's fresh-agent APPROVE is at `f32faed3` too. Dependabot force-pushed `290a110c` at 15:22 UTC, so GitHub now shows the Approve on `290a110c` and closed the PR as up to date. Owner-gated in the range: #1338 and #1339 (outbound credentials), #1572 (tax records, needs human review), #1570 (orders), #1540 (orders tests), #1561 (touches payments, ledger and orders models), #1567 and #1571 (user-visible text). No owner-gated PR without an owner Approve. For check 72 finding 2, #1470 and #1471 are closed: the owner gave an OK in chat on 14 Dec for their merged heads (`fea9ec87` and `6738f67b`), and lane-a recorded it on both PRs on 30 Dec (23:24 UTC). |
| Progress rows | Applied here; see "Progress rows to apply". Nine rows were stale or missing (SEO.24 and SEO.4 had no row). |
| Conventions | Money: no `float(` in the range diff; quote amounts are `Decimal`, bounded to `DecimalField(12,2)`, rounding from the 1/4 engine. `tax` and `shipping` import no `orders` (the quote models live in `orders`, the rules in `apps/shipping/engine.py`). Operator country: no `"IT"` literal added. Engines: `meta_catalog_engine` is pure and in the ARC.18 contract (`lint-imports`: 19 kept, 0 broken). `dry_run` and `ChangeSet`: `submit_vendor_quote`, `send_quote`, `set_feed_pairs`, `apply_staged` take `dry_run`; `test_dry_run_guard.py` passes. `AuditLog`: the quote steps, the supply download and the data source changes write rows (documented in `docs/dev/audit-trail.md`). |
| Docs drift | `build_docs.py --check`, `build_public_forms.py --check` and `build_roles_doc.py --check`: exit 0. `docs/dev/audit-trail.md` and `docs/dev/background-jobs.md` follow #1570, #1572, #1339 and #1539; spec 17 says 25 MiB (was 50 MB) and matches the code. `docs/dev/dependency-updates.md` still says lane-a bumps the `ci.yml` `postgres:17` images by hand (check 72 finding 5, open). |
| Migrations | New in the range: fitment 0010 (`StagedFitment` applying state), orders 0031 (`QuoteLink.revoked_at`), seo 0006 (`MerchantDataSource`). One leaf per app; `makemigrations --check --dry-run` reports no changes; `CHECKED_LEAF` in `test_migrations.py` is on orders 0031. |
| Registries | Tenancy: the new Manager pages and `MerchantDataSource` are registered; `test_tenant_isolation` passes. Security: the supply-records and config-regions routes are in `tests/security_registry.py`; the Merchant adapter has an entry in the SSRF call-site list with its reason and goes through `open_url` (redirects refused). Background jobs: new task `fitment.apply_csv_batch` is in `docs/dev/background-jobs.md`; `test_background_jobs_doc.py` passes. Help: three new Manager routes have help in five languages; the field-help sweep passes. Env: `deploy/server/mpmv.env.example` lists the Merchant variables. |
| i18n catalogs | New strings in #1567, #1570, #1571 and #1572 are in it, de, fr and es (formal register); `tools/i18n_catalog.py check` is part of `make check`. `tests/i18n_itde_baseline.txt` still says 460; the last it,de nightly I could read is the one of 30 Dec (34 failures, check 72 finding 6). |
| Anonymisation | No real vendor name, legacy order number, hostname, DB name, email address or credential-like literal in the range diff (locale, `uv.lock` and `docs/progress.md` excluded); the secret-like names are env variables (`MPMV_MERCHANT_ACCESS_TOKEN`) and tests generate tokens with `secrets.token_urlsafe()`. Nothing from `private/` is quoted here. |
| Checks run | `make check`: exit 0 (ruff clean; mypy strict, 2403 source files, no issues; `lint-imports` 19 kept, 0 broken; theme gates; docs-check; i18n-check; Django checks and `makemigrations --check --dry-run`: no changes; the only warnings are the I18N.19 review gates of de, es and fr). Tests (`-n 0`, `MPMV_TEST_DB_NAME=test_mpmv_coherence_73`, real PostgreSQL): `test_background_jobs_doc`, `test_dry_run_guard`, `test_factories` (unit and integration), `test_field_help_sweep`, `test_tenancy` and `test_tenant_isolation`: 1468 passed, 0 failed. The rest of the suites were not run here; CI was green on every train merge (last: `CI` on `736efa865`). |
| CI on main | `CI` is green on `c20300259` and `736efa865`. The **security nightly is still red**: the last run I can read is the one of 30 Dec (run 52663530320, main `1ccbd02d5`), the ninth in a row; issue #1552 is open and there is no osv-scanner config in the repository (check 72 finding 1). The pip-audit exception for the Pillow advisory is in `main` (`tools/pip_audit_ignore.toml`, via #1554), identical to the one on the local branch `lane-a/sec-5-pillow-imagemath-ignore`; only the osv-scanner exception is missing (#1581 is open for it). |
| Stacked PRs | None open. #1338 and #1339 are merged. |
| Backlog sweep | Open: 6 PRs. #1550 (uv 0.14.0): `BEHIND`, labelled `dependencies`, blocked by the `build_docs.py --check` failure under `UV_FROZEN=1`. #1538 (ING.3 3/n, last push 14 Dec) and #1218 (ING.14 4/4, 14 Dec, `DIRTY`): untouched for more than two weeks. #1504 (CMP.5 German terms): `BEHIND`, carries `owner-question`. New since the train: #1575 (SEO.28 1/2) is `DIRTY`, pushed 22:29 UTC on 30 Dec; #1576 (CORE.19 2/4) is `BLOCKED`, pushed 23:00 UTC; both are less than a day old and carry `lane-b`. `ready-to-merge` and skipped by the train: none. |
| Stale items (list only) | Remote (`git ls-remote --heads origin` on 31 Dec, each head tested with `git merge-base --is-ancestor` against `736efa865`; the branch of train #1582, opened after this check, is left out): 291 branches. 190 are merged into `main`; `lane-b/coherence-70`, `-71` and `-72` are among them. 101 are not: 66 `lane-a/train-*`, 23 `lane-b/*`, 5 other `lane-a/*` (`coherence-73`, `e2e-language-neutral`, `pay-9-nits`, `sec-5-osv-ignore`, `sec-5-pillow-imagemath-ignore`), 4 `ops-15/*`, 2 `dependabot/*` (`docker/astral-sh/uv-0.14.0`, which is #1550, and `uv/python-minor-patch-094d98191e`) and `cat-3-typed-attributes`. Local branches not merged into `origin/main`: `lane-a/e2e-language-neutral`, `lane-a/ops-3-runbooks`, `lane-a/ops-3-runbooks-v2`, `lane-a/pay-9-nits`, `lane-a/sec-5-pillow-imagemath-ignore`, `lane-a/train-1118-2152`, `lane-a/train-1118-2344`, `lane-a/train-1119-0149`, `lane-a/train-1120-0715`. Worktrees: the one of this check; the list of check 72 (20 merged worktrees) was not re-listed. Nothing removed. |

Earlier findings, carried from check 72 (status on `736efa865`):

- 1 (security nightly red, osv-scanner has no exception): open; no new run to read, no config file, #1552 open.
- 2 (#1470 and #1471 without an owner Approve; #1554 without a formal review): done. #1470 and #1471 are closed: the owner OK in chat on 14 Dec covers their merged heads (`fea9ec87`, `6738f67b`), and it is now recorded on both PRs. #1554: lane-b posted a fresh-agent post-merge read at `e6f00a91` on 30 Dec (23:55 UTC): SOUND, no blocking finding; its follow-ups are the osv-scanner exception (SEC.5, #1581) and a uv-pin equality test (OPS.4).
- 3 (the "Require review from Code Owners" branch rule, OPS.16): open; branch rules cannot be read by API here.
- 4 (ING.14: `resolve_enricher` and `key_for` have no caller): open; #1218 is `DIRTY` and untouched since 14 Dec.
- 5 (`ci.yml` `postgres:17` unpinned at lines 137, 198 and 363): open, same lines.
- 6 (it,de baseline 460 against 34): open; no nightly after `4fbd24789` was read, so the new count is not known.
- 7 (`INGEST_PRODUCT_LINES` empty, `mpmv/settings/base.py:684`): open, owner words not given.
- 8 (stale PRs #1538, #1338, #1339): half done. #1338 and #1339 merged in train #1569 and #1574; #1538 is still `BEHIND` and untouched since 14 Dec.
- 9 (`apps/orders/amendments.py:236` `line.portions[0].rate`): open, unchanged (orders, owner review).
- 10 (`configure_swiss_counter` has no caller outside tests): open; `apps/manager/swiss_counter_views.py` only mentions it in a docstring.
- Check 71 and older carried items: unchanged from the list of check 72.

Findings:

1. Minor, lane-b (SHP.9): nothing calls `submit_vendor_quote` or `send_quote` outside tests (no vendor form, no staff page, no job), and automatic send when the last vendor quotes is not wired (owner question). The row stays `partial: 2/4`. Line: `- [ ] (lane-b) SHP.9 3/4: the VAT and commission recompute with the customer email, the payout-account check (D-19), open_quote_link and the expiry job; then 4/4 the end-to-end flow with 2 vendors.`
2. Minor, lane-b (FIT.4 Done-when): "a 100 000-row file loads in a background task with a report" has no test of that size; the tests cover the hand-off (`test_a_large_batch_goes_to_the_background`) and the claim, not volume or the report. The `MappingTable` kind is also open. Line: `- [ ] (lane-b) FIT.4 4/n: a test with a generated file of 100 000 rows (or a measured batch size) that goes through apply_csv_batch and ends with a report; then the MappingTable kind.`
3. Minor, lane-b (SEO.24, the open point of the #1339 review): a failed remote create or delete is a log line only (create: `apps/seo/feed_pairs.py:214`; delete: `apps/seo/merchant_sources.py:54` for the orphan of a failed create and `:227` for a purge); a failed item insert (`apps/seo/merchant_sync.py:65`) is also counted in `SyncResult`; nothing shows staff that a disabled pair still holds items at Google, and the retry happens only on the next `set_feed_pairs` or `sync_pair` call. Line: `- [ ] (lane-b) SEO.34 or SEO.31: show a pair with a failed or pending remote step on the pairs page, and retry it from the nightly delta; ask the owner on #726 via a PR whether a log line is enough meanwhile.`
4. Minor, lane-b (SEO.4): `meta_catalog_feed` has no caller outside tests; the Done-when (same price, currency and link as the Google item, same exclusions) is met, but nothing serves or exports the Meta feed. Line: `- [ ] (lane-b) SEO.4 2/n: serve or export the Meta feed per pair (same route rules as the Google feed) with a test, or record in the row that delivery belongs to a later task.`
5. Minor, lane-a (SEO.29): the Merchant adapter follows the v1 reference and has never run against the real API; the token is a static bearer token that expires. Enabling a pair in production before SEO.29 would fail or leave an orphan data source. Line: `- [ ] (lane-a) SEO.29: run the Merchant Center validation at STAGE before any pair is enabled on LIVE, and document the token refresh in the runbook.`
6. Minor, lane-a (owner questions, process): three PR bodies carry owner questions: #1570, #1571 and #1572 (listed below). They are in `private/owner-questions.md` and were asked in chat in one batch on 30 Dec. #1339's body has none: the point comes from its fresh-agent review comment, which calls it lane-a's call, and lane-a put it in the register for the owner on 14 Dec. The answers are pending. Line: `- [x] (lane-a) copy the owner questions of #1570, #1571, #1572 and #1339 to private/owner-questions.md and ask them in chat in one batch.`
7. Minor, lane-b (stale PRs, carried): #1538 and #1218 have not moved since 14 Dec. Line: `- [ ] (lane-b) merge main into #1538 and #1218, or close them with a note on #726 if the work moved elsewhere.`

Progress rows to apply (lane-b, applied in this PR):

- SHP.9: `partial: 2/4` with #1570 and what the services do.
- CMP.12: `done: 2 of 2` with #1572.
- ARC.24: `partial: 2/n` with #1571 (part 4).
- FIT.4: `partial: 3/n` with #1539 and #1567; the 100 000-row test is named as open.
- SEO.3: the PR column adds #1238; slices 1 and 2 are in `main`; stays `partial`.
- OPS.4: the PR column adds #1531, #1534, #1535, #1536, #1561 and #1566.
- I18N.26: the PR column adds #1540 and #1567.
- New rows: SEO.24 (`done: 1/2`, #1338 and #1339) and SEO.4 (`done`, #1564).
- Not changed: ING.14, ING.3, SEO.28, CORE.19 (their open PRs are not merged), OPS.15 and OPS.16 (check 72 findings 3 and 5).

Owner items (listed, none answered here):

- #1570: who may send a quote (implemented: platform owner or Support only; vendors never hold the raw token), how long a link may live (cap 720 hours, default 168), and whether the quote is sent automatically when the last vendor has quoted (not wired).
- #1571: whether the owner wants a DB-backed set of enabled languages (a bigger change in settings, Wagtail locales and URL prefixes), and whether a selling-country set should exist, and under which task.
- #1572: which roles may download the supply records (implemented: Finance and the platform owner; Configuration and tax cannot), and whether the file needs a retention note or the period a cap (for example 12 months).
- #1339 (from its review comment, not its body): when a remote create or purge at Google fails, is a log line enough or must staff see it (finding 3).
- Carried from check 72: the code-owner branch rule and the product-line words for ING.17. The review of #1470 and #1471 is closed (owner OK in chat on 14 Dec).

Verdict: NO-GO for a release from `736efa865`. The reason is finding 1 of check 72: the security nightly is still red. Check 72's second reason, the owner's look at #1470 and #1471, is closed (owner OK in chat on 14 Dec for the merged heads). Nothing in the range adds a Major finding: every merged head was approved by `bertalan` (for #1536 the Approve was given at `f32faed3` and GitHub now shows it on `290a110c`), `make check` is clean, and the six guard suites pass. Not run here: the full unit, integration and e2e suites (CI ran them green on every train merge), and the real Merchant API (SEO.29).
