# 11 — Marketplace regulatory compliance

> This document lists **product requirements** to implement. It is not legal advice: every
> item marked ⚖️ must be confirmed with a tax advisor or legal counsel (see [92-open-decisions.md](92-open-decisions.md)).

## 11.1 Current state

| Obligation | Today |
|---|---|
| DAC7 (vendor revenue reporting) | Data scattered across WCFM meta; no structured export |
| GPSR (product safety, since 2024-12-13) | **No fields** |
| E-invoicing of commissions | Outside the system |
| GDPR | Complianz for cookies; no export/erasure flow; LIVE dumps copied to STAGE |
| DSA (notices, transparency) | No dedicated flow |
| P2B (transparency towards vendors) | Terms in static pages |
| Omnibus (lowest price in 30 days, reviews) | Not handled (no structured promotions) |
| European Accessibility Act (since 2025-06-28) | Not assessed |
| Online withdrawal function (from 2026-06-19) | **Missing** |

## 11.2 Requirements

### Principle: non-fiscal documents only, platform duties are reporting and verification
Owner decision of 2026-11-07 (see [00](00-vision-and-review.md)). The marketplace issues no
invoices and keeps no bookkeeping, neither for the operator nor for vendors. It issues only
non-fiscal documents: per-vendor order confirmations for customers (ORD.9), commission statements
(CMP.2), payout statements and ledger extracts (VEN.9 dashboard, documents built by VEN.46). Each
one, as PDF and as data export, is labelled "Documento non fiscale / Non-fiscal document" in all
five interface languages, never uses an invoice numbering sequence, and has a stable reference ID
that the external invoice can cite.
Since D-48 (owner, 2026-11-16) the same data also flows automatically to the vendors' and the
operator's invoicing software (§Accounting connector below); the platform still issues no invoice.

The platform keeps its own legal duties, which are reporting and verification, not accounting:
DAC7 reporting (CMP.1), DSA notice and action and trader traceability (CMP.5, CMP.11), the GPSR
marketplace duties (CMP.3), the VAT records of facilitated supplies (CMP.12), and the marketplace
checks of the Batteries Regulation, PPWR and national EPR laws (CMP.11). The CMP.12 records are a
record-keeping duty: they are kept and given to the tax authorities on request. The platform
produces no VAT-return data, files no OSS or IOSS return and handles no deemed-supplier VAT (owner
decision 2026-12-07); each vendor files its own returns, and TAX.10 only exports the vendor's own
sales for that purpose. Obligations that belong
to the vendor are listed in the vendor obligations checklist and confirmed by the vendor under its
own responsibility (CMP.10).

### CMP.1 — DAC7 `[P1]`
- Dataset: owned by VEN.12 (see [04](04-vendors-commissions-ledger.md)). The vendor's legal
  identity holds the DAC7 fields, the seeded `LegalFieldRequirement` rows require them for a
  payout for every vendor, non-EU sellers included, and `engine.dac7_missing()` reports what is
  missing. CMP.1 does not collect or validate them again; it reads them.
- Aggregation per vendor and quarter from the ledger (consideration, commissions, number of transactions).
- `Consideration` (T-6, adviser opinion 2026-11-11) is the amount paid or credited to the vendor **net of the
  platform's fees and taxes**; the fees go in the separate `Fees` field. On a 100 order with a 10
  coupon and platform fees of 15 before the coupon: a vendor coupon gives Consideration 75 and Fees
  15; a Q-90 platform coupon (commission reduced by the coupon) gives Consideration 85 and Fees 5.
- Annual export in the format of the authority of the **platform's country of establishment**
  (`PlatformOperator`). For Italy (legislative decree 32/2023): XML schema DPI 1.0 sent to the
  Agenzia delle Entrate by 31 January of the following year, and the same information given to
  each reported vendor by the same date.
- Excluded sellers (directive (EU) 2021/514, verified 2026-11): a vendor of goods with fewer than
  30 sales **and** total consideration of €2,000 or less in the year is not reported. Reportable
  sellers are EU residents; non-EU vendors' data is collected anyway (owner decision) but not
  reported for goods.
- DAC7 is reporting, not accounting: the aggregates are read from the operational ledger.

### CMP.2 — Commission statement and data export `[P1]`
- Owner decision of 2026-11-07: the platform issues no commission invoices and has no e-invoicing
  channel. CMP.2 produces a **commission statement** (a pro-forma) per vendor and period from the
  operational ledger: commissions, payment fees, refunds and reversals, with the VEN.12 party data
  of the operator and of the vendor.
- The statement is a PDF per vendor language plus a data export (CSV and a structured JSON whose
  party block maps one to one to FatturaPA `CedentePrestatore`/`CessionarioCommittente` fields), so
  the operator's accountant or invoicing tool issues the invoice outside the platform. Statement
  and export are labelled "Documento non fiscale / Non-fiscal document, not an invoice" in all five
  languages, carry a stable reference ID (never an invoice number sequence), and carry the VAT
  rate or Natura and the invoice wording of each line per operator regime and vendor category
  (D-46), so the operator's own invoicing program issues the invoice from the export. The platform
  software still issues no invoice.
- The same data also leaves automatically through the accounting connector (CMP.23, CMP.35 to CMP.39, D-48): CSV and JSON are in CMP.2, and TSV, UBL-like XML and the platform-side statements are in CMP.23 and CMP.39 (P2).
- Invoices and receipts to customers are the vendor's (ORD.9 sends a non-fiscal order
  confirmation). ⚖️ The vendor contract states the boundary.
- Statement lines (adviser opinion 2026-11-11): the refund fee is a platform service with the commission's VAT
  treatment, on a line of its own (T-8). The refund fee is a consideration for the platform's own
  service, not an advance on the vendor's behalf (adviser 2026-11-15, confirming L-10). Commission given back before the period is invoiced shows
  as the gross commission line plus a negative "commission on refunded orders" line; after it is
  invoiced, either a credit note or a negative line on the next periodic statement referencing the
  earlier one. A platform coupon or platform-paid free shipping (Q-90 model, T-1 and T-5) reduces
  the commission; an excess over the order's commission is netted against the vendor's
  commissions of the period. The total of a period never goes below zero: an excess larger than
  the vendor's commissions of the whole period carries over to the next period as a vendor credit
  against future commissions, and no cash is paid out (owner, 2026-11-11).
- Statement content (tax adviser opinion 2026-11-15, D-46). MPMV produces a monthly commission
  statement per vendor; the invoice for the commission is issued by the operator's accounting system,
  outside the platform (D-46, owner decision 2026-12-07). That invoice is a monthly deferred summary
  invoice (art. 21 c. 4 D.P.R. 633/1972), issued by the 15th of the following month from the CMP.2
  export. The statement and export carry:
  1. the vendor's fiscal data: legal name, registered address, codice fiscale, VAT number with
     the country prefix and the VIES result (status and check date), SDI recipient code or PEC,
     and the fiscal category `IT_ORD`, `IT_FORF`, `EU_VIES` or `EXTRA_UE` (VEN.34);
  2. the statement ID and the period;
  3. the detail per event: order ID, order or refund date, taxable amount, commission, collection
     cost, plan fee, reversals (with the original order and its date) and refund fee;
  4. a summary per item ready for the invoice: commissions, collection costs and plan fees on
     separate lines, each with its VAT rate or Natura and the wording below.
- Invoice wording per operator regime and vendor category (exact Italian legal formulas from the
  adviser; the XML carries `RegimeFiscale`, `AliquotaIVA` and `Natura`):

  | Operator | Vendor category | Rate, Natura | Wording |
  |---|---|---|---|
  | RF19 | `IT_ORD`, `IT_FORF` | 0.00, N2.2 | "Operazione effettuata ai sensi dell'art. 1, commi da 54 a 89, della Legge 23 dicembre 2014, n. 190 – Regime forfetario. Compenso non soggetto a ritenuta d'acconto ai sensi dell'art. 1, comma 67, della Legge n. 190/2014." |
  | RF19 | `EU_VIES` | 0.00, N2.2 (never N2.1) | "Operazione effettuata ai sensi dell'art. 1, comma 58, della Legge 23 dicembre 2014, n. 190 – Regime forfetario. Non costituisce prestazione intracomunitaria in inversione contabile (reverse charge)." |
  | RF19 | `EXTRA_UE` | 0.00, N2.2 | "Operazione effettuata ai sensi dell'art. 1, commi da 54 a 89, della Legge 23 dicembre 2014, n. 190 – Regime forfetario. Operazione non soggetta ad IVA." |
  | RF01 | `IT_ORD`, `IT_FORF`, EU without a valid VIES result | 22% | none |
  | RF01 | `EU_VIES` | 0.00, N2.1, INTRA-1 quater | "Inversione contabile / Reverse charge ex art. 7-ter D.P.R. 633/1972 e art. 196 Direttiva 2006/112/CE" |
  | RF01 | `EXTRA_UE` | 0.00, N2.1 | "Operazione non soggetta ad IVA ex art. 7-ter D.P.R. 633/1972" |

- Stamp duty, operator in RF19 only: an invoice above EUR 77.47 gets the `DatiBollo` flag (`SI`,
  amount 2.00) and the wording "Imposta di bollo assolta in modo virtuale ai sensi dell'art. 6 del
  D.M. 17 giugno 2014.", plus a recharge line to the vendor "Addebito imposta di bollo assolta
  sull'originale (art. 6 D.M. 17/06/2014)", 2.00, rate 0.00, Natura N2.2 (not N1), set off
  against transfers (VEN.34).
- Refund reversals (adviser 2026-11-15): a reversal before the monthly invoice is a negative line
  on that invoice; after it, the export gives the data for a TD04 credit note (art. 26 c. 2) with
  the same rate or Natura as the original line and a reference to the original invoice.

### CMP.3 — GPSR `[P1]`
```python
class GpsrInfo(Model):                 # apps.compliance; product.gpsr (one-to-one)
    manufacturer_name
    manufacturer_address
    manufacturer_contact                # email or http(s) web address
    manufacturer_country                # outside the EU: EU responsible person mandatory
    eu_responsible_name
    eu_responsible_address
    eu_responsible_contact  # mandatory if the manufacturer is outside the EU
    product_identifiers(batch, model)   # plus Product.gtin and Product.mpn
    safety_documents(file)              # follow-up (private document storage, ARC.15)

class VendorGpsrDefaults(Model):        # same manufacturer and EU person blocks, per vendor
class GpsrSafetyText(Model):            # warnings and safety information, one row per language
class SafetyCase(Model):                # article 22: authority order or safety notice,
    kind; vendor; product; received_at; due_on; status; resolution; overdue_alerted_at
class CountryWarningLanguages(Model):   # platform data: country -> accepted warnings languages
```
- Vendor defaults fill a block (manufacturer, EU responsible person) the product leaves empty,
  one whole block at a time, never field by field. The catalog never imports compliance:
  compliance registers its check in `apps.catalog.publishing`, which the publishing services
  run before a product becomes published. A published product never silently loses its data: a
  product edit, a product GPSR write or a vendor defaults write that would remove mandatory data
  from a published product is refused (unpublish first), and a nightly job lists every published
  product that fails the check anyway (log error and one email a day to the staff alert
  address). Imports (MIG, CAT.10 pipelines) publish only through the catalog services, so the
  same checks apply.
- Working days are Monday to Friday; the day of receipt is day 0 and counts in business time
  (`BUSINESS_TIME_ZONE`). A receipt time in the future is refused. Public holidays are not skipped, which gives the earliest deadline (owner
  decision 2026-11-09); the engine keeps a holiday set, empty unless the
  `COMPLIANCE_PUBLIC_HOLIDAYS` setting lists dates.
- Visible on the product page with at least one product picture (article 19); **publication
  blocked** if mandatory fields are missing; the import contract requires them. Per-vendor defaults
  (the manufacturer often is the vendor). Warnings and safety information in the language of the
  destination country (owner decision 2026-11-09): when a product has warnings, sale into an EU or
  EEA country is blocked until the warnings exist in at least one of that country's accepted
  languages, so one German text unblocks DE, AT and LU at once. The country -> accepted languages
  map is platform data (`CountryWarningLanguages`), seeded from the official languages of the EU
  and EEA states and edited by staff through an audited service and the admin; the engine
  receives it as input and the services cache it per process (dropped on edit). The product stays
  published and on sale for the other countries. The check is registered in
  `apps.catalog.selling`, which the checkout calls per line; the product page and the checkout
  show a notice for a blocked country with links to the warnings in the languages that exist, and
  the vendor sees the countries the product is not sold into, with the languages that would
  unblock each. Whenever warnings exist the product page shows them: in the page language, else
  a language the destination accepts, else the primary language, else any, with a label saying
  which language it is.
- An overdue authority order or safety notice alerts staff once: an error in the log, an audit
  entry, an email to the operator's compliance address (else its support address) through the
  transactional outbox, and an in-app notice for the Catalogue and moderation role (CMP.26).
- Online marketplace duties of GPSR article 22, which apply whatever the platform's size: register
  on the Safety Gate portal with a single point of contact for authorities, and give consumers a
  single point of contact; act on an authority order without undue delay and within **2 working
  days**; handle a product safety notice (DSA article 16 channel, CMP.5) within **3 working days**;
  check Safety Gate alerts and take them into account; collect the trader's self-certification
  (CMP.10, CMP.11); suspend repeat offenders after a warning; cooperate on recalls, including
  contacting buyers.
- Rapid recall or removal procedure upon notice from the authorities or a safety report, with the
  working-day deadlines tracked per notice.

### CMP.4 — Operational GDPR `[P1]`
- Customer data export (JSON/PDF) and erasure (owner decision D-29, see "Retention per data
  type" below). A customer erasure anonymises the login profile and the non-fiscal data (carts,
  preferences, logs) and unsubscribes the user. It never touches concluded orders: the order
  snapshots stay unchanged until their retention period ends (GDPR article 17(3)(b)), the same
  restriction model as Q-16 for vendor owners. The user is told, at the request and in the
  confirmation, that the order data is kept for the legal period. The flow is CMP.30: a web
  flow in the customer area (not the vendor API) with a POST confirm and re-authentication;
  guests use a verified-email request. A request with open orders is accepted at once and
  completes when the last one closes (owner decision D-30, below).
- Vendor owners (owner decision Q-16, [02](02-core-identity-permissions.md)): an owner is a
  contractual party, so the owner membership is kept and the last owner is never removed. An
  erasure request from a closed vendor's owner restricts processing (GDPR article 18); data that
  the law requires us to keep stay for their retention period (GDPR article 17(3)(b), and
  17(3)(e) for contract evidence): contract and signature evidence, tax and DAC7 records, ledger
  entries and order records. Only data not covered by a retention duty is deleted or anonymised
  at once; the retention job anonymises the retained data when its period ends.
- Record of processing activities and sub-processors (Stripe, carriers, email provider, each AI provider the operator enables as its own entry (ING.14; providers chosen by vendors appear as one generic entry, "AI provider chosen directly by the vendor (not a sub-processor of the platform)": the vendor is controller and the platform the vendor's processor for that routing only, under the CMP.42 annex), hosting, geocoding providers and map tile upstream of [15](15-events.md)),
  retention per data type, DPA.
- No tracking pixels in emails without consent (Garante privacy, provision 284 of 2026-04-17,
  compliance from about 2026-10-29): transactional and service emails (ARC.16, CMP.10 reminders)
  carry no open-tracking pixel; marketing emails carry one only with consent, revocable on its own.
- Non-production environments only with synthetic or anonymized data (today LIVE is cloned to STAGE).
- Cookie consent through the `ConsentProvider`; analytics is provider-neutral (Matomo by default for this operator, Google Analytics 4 optional), and Consent Mode applies to GA4 and any remaining Google advertising or Merchant tags (see [10](10-content-seo-ai.md)). Matomo may run without consent under counsel's conditions of 2026-11-17 (spec 10, Consent), on every language except German (owner decision 2026-11-17).

### Order data retention and archive (owner decision D-29)
- Legal basis: GDPR article 6(1)(c) and 17(3)(b); VAT directive 2006/112/EC article 242a;
  regulation (EU) 282/2011 article 54c; Italian civil code article 2220; DPR 633/72 article 39.
- **Every order record is kept 10 years from the end of the calendar year of the order**, B2C and
  B2B alike. The fiscal snapshot fields (name or company, VAT and tax ids, billing and shipping
  addresses, email, goods description, VIES log with time and consultation number, proof of
  dispatch) are immutable for that period: the ORD.2 trigger allows no rewrite.
- The only way to change a retained order is the ORD.2 scrub service (`AuditLog`, `dry_run`):
  (a) early minimisation after the active phase (default 24 months, configurable) drops the
  non-fiscal fields, such as the carrier contact phone and support notes; (b) final
  anonymisation on 31 December of year 10 replaces the personal fields with fixed placeholders
  or hashes and keeps amount, country and rate. Both run as scheduled jobs (CMP.29).
- Archive phase (the `restricted_tax_only` state, from the end of the active phase to year 10):
  masked in the ordinary vendor and support UI; the personal fields are visible only to the
  vendor owner, the vendor "accounting" role and the platform Tax/Audit permission, and every
  access is audited (ORD.14).
- **Order privacy lifecycle (owner decision D-30)**, driven by `Order.privacy_status` and
  `Order.tax_retention_until` ([07](07-cart-orders-payments.md)):
  - `active`: from order build until 24 months (configurable) or an account erasure, whichever
    comes first.
  - `restricted_tax_only`: personal fields are masked (for example `j***@example.com`) in every
    ordinary UI and API. In clear only for the vendor owner, a vendor role "accounting"
    (assigned by the owner) and the platform Tax/Audit permission (a CORE.18 role). Every
    in-clear view writes an `AuditLog` entry with actor, order, time and reason. Non-fiscal
    fields (carrier phone, delivery notes) are dropped on entry.
  - `anonymized`: from the day after `tax_retention_until` in the business time zone (D-31),
    or at once for orders never paid (draft, payment failed). Personal fields get fixed
    placeholders; transport-proof files that hold names or signatures are deleted from the
    private bucket; amounts, countries, dates, rates and nature codes stay, so the ledger,
    payouts and the CMP.12 records stay consistent. The run is audited.
  - The vendor's fiscal evidence package (order snapshot, VIES log, transport proofs) is
    downloadable while the order is `active` or `restricted_tax_only` (ORD.15). The platform
    issues no invoices, so there are none in it.
  - Account erasure with open orders (in shipment, return or withdrawal window, open
    dispute): the request is accepted at once, never refused with an error (GDPR answers are due
    within a month). Login is blocked, marketing removed, saved carts, addresses and payment
    methods deleted; the rest completes automatically when the last open order closes and the
    user is told so. Concluded orders go to `restricted_tax_only` at once. The confirmation
    email is sent before the address is removed, with the article 17(3)(b) wording as a
    translatable template. Third parties (email provider, any CRM or analytics added later) are
    revoked.
  - Legacy orders (MIG.4): older than 10 years are imported already `anonymized`, between 2 and
    10 years `restricted_tax_only`, under 2 years `active`; the dates come from the original
    order date.
- Payment data: never a full card number (Stripe holds it); the issuer country or IP country is
  kept only as location evidence (article 24b of regulation (EU) 282/2011).
- The privacy policy states the period (CMP.31).

#### Retention per data type

| Data | Legal basis | Period | End action |
|---|---|---|---|
| Order snapshot (`Order`, `VendorOrder`, `OrderLine`: amounts, country, rate, nature code, commission rule) | GDPR 6(1)(c), 17(3)(b); c.c. art. 2220 | 10 years from the end of the calendar year of the order (`tax_retention_until`), which is the year of its latest tax date: the payment, or an amendment taxed later ([07](07-cart-orders-payments.md)); `active`, then `restricted_tax_only`, then `anonymized` | Personal fields anonymised from the day after `tax_retention_until`, at once for never-paid orders; amounts, countries, dates, rates and nature codes kept |
| Invoice and fiscal fields (name or company, VAT and tax ids, billing and shipping addresses, email, goods description) | VAT directive art. 242a; DPR 633/72 art. 39; c.c. art. 2220 | 10 years from the end of the calendar year; immutable | Final anonymisation (placeholders or hashes) |
| VIES log (consultation time, number and the name VIES returned) | Reg. 282/2011 art. 54c; DPR 633/72 art. 39 | 10 years from the end of the calendar year of the order | Final anonymisation |
| Proof of dispatch (place of dispatch and arrival, carrier reference; transport-proof files in the private bucket) | Reg. 282/2011 art. 54c; VAT directive art. 242a | 10 years from the end of the calendar year of the order | Fields anonymised; files with names or signatures deleted |
| Non-fiscal order fields (carrier contact phone, support notes) | Contract performance, then none | Active phase, 24 months after the order (configurable) or until an account erasure | Dropped on entry to `restricted_tax_only` |
| Account profile (login, name, phone, language, MFA) | GDPR 6(1)(b) | While the account exists | Anonymised on erasure (at once, or when the last open order closes); the order snapshots are untouched except for the move to `restricted_tax_only` |
| Carts, preferences, logs | GDPR 6(1)(b) and (f) | While the account exists; logs per the operations retention setting | Deleted on erasure, together with saved addresses and payment methods |
| Contract evidence (vendor contracts, signatures, timestamp tokens) | GDPR 17(3)(e); limitation period | Whole relationship plus 10 years (proposed default) | Files deleted by the retention job |
| CMP.12 records (art. 242a facilitated supplies) | VAT directive art. 242a; Reg. 282/2011 art. 54c | 10 years from the end of the year of the transaction (the latest tax date of the order, as `tax_retention_until`); no separate copy, the records are read from the order snapshots | Anonymised with the order snapshot by the retention job (amounts, countries, dates, rates and nature codes kept); outside erasure |
| API mutation log (key id, vendor, endpoint, method, status, time, IP address; no body, token or personal data) | GDPR 6(1)(f), security and accountability of the API | 12 months from the call (owner decision Q-14, CORE.29) | Deleted by the nightly job `api.purge_mutation_log`; outside erasure, which it does not hold |
| Payment data | GDPR 6(1)(b) and (c) | Stripe holds the card; we keep the payment reference per the order snapshot, and the issuer or IP country only as location evidence for the order period | Anonymised or deleted with the order |

### CMP.5 — DSA and P2B `[P1]`
- DSA (regulation (EU) 2022/2065) duties of every hosting service and online platform, whatever
  its size, so P1 for go-live: points of contact for authorities and for users (articles 11, 12),
  terms with the content moderation rules (article 14), a form for reporting illegal content and
  unsafe products (notice and action, article 16) with tracking, a statement of reasons to the
  vendor for every restriction (article 17), and notification of suspected criminal offences
  (article 18). Notices can target products, vendor storefronts and event pages; hiding an event
  after a notice unpublishes it through the events service ([15](15-events.md), EVT.11).
  Part 1 (D-27): the authority contact languages are an official language of the operator's
  country plus English (article 11(3)); the platform terms and the ranking page exist in every
  configured language, and the terms carry tagged sections for restrictions, moderation policy,
  internal complaint handling (article 20) and out-of-court redress (article 21); `golive_readiness`
  checks them with the native and counsel reviews.
- Micro and small platforms are exempt from DSA articles 19–32 (articles 19 and 29) and from the
  transparency report (article 15(2)), until 12 months after they stop being small. The marketplace
  duties of articles 30–32 are still built at go-live (CMP.11), because GPSR article 22 and the
  Batteries and PPWR marketplace checks rely on them and the exemption ends as the platform grows.
- P2B (regulation (EU) 2019/1150): statement of reasons on a restriction or suspension and 30
  days' notice before termination (article 4), ranking parameters (article 5, dedicated page),
  any differentiated treatment (article 7) and the data access policy (article 9) described in the
  vendor terms. The internal complaint system and mediators (articles 11, 12) are not required for
  a small enterprise. Versioned vendor terms with tracked acceptance and 15 days' notice of changes
  are VEN.5 and VEN.13 to VEN.16.
  Part 4 (termination): staff give a vendor notice that its whole service ends; the notice carries
  the reasons (it is the statement of reasons) and takes effect at least 30 days later
  (`TERMINATION_NOTICE_DAYS`, never below 30; the database refuses less). Only an exception from a
  closed list (legal or regulatory obligation, repeated infringements of the terms, illegal
  content) allows a shorter notice. The vendor is emailed in its language (English fallback), keeps
  selling, sees the reason and can download its data during the notice; staff can withdraw the
  notice; an hourly job closes the vendor through the vendor closure service at the effective time,
  never earlier. Giving or withdrawing a notice is a group 2 session-level action
  (`termination_notice`, CORE.25) of the platform owner (read for catalog staff).
- Vendor clause (j), "Regime fiscale, bollo e IVA sui corrispettivi" (tax adviser opinion
  2026-11-15, D-46; document 2, section 3). The Italian text is the adviser's short version:
  "Commissioni, costi d'incasso, canoni e costi di rimborso si intendono al netto dell'IVA e di
  ogni imposta di legge. Finché il Gestore opera in regime forfetario (L. 190/2014), le fatture al
  Venditore non recano IVA e, per importi superiori a EUR 77,47, includono l'addebito
  dell'imposta di bollo di EUR 2,00. In caso di passaggio del Gestore al regime IVA ordinario per
  legge, opzione o cambio di forma giuridica, agli importi pattuiti si applica automaticamente
  l'IVA di legge (22% per Venditori italiani; inversione contabile ex art. 7-ter D.P.R. 633/1972
  o art. 196 Dir. 2006/112/CE per Venditori UE VIES) dalla data di efficacia del nuovo regime (art. 3, par. 4, lett. a, Reg.
  UE 2019/1150)."
  The consolidated opinion of the evening of 2026-11-15 added "o art. 196 Dir. 2006/112/CE" and
  places clause (j) among the onerous clauses that need specific approval (the second box, artt.
  1341 and 1342 c.c.; VEN.13, VEN.14).
- Vendor clause (k), "Cessione del contratto e subentro" (consolidated tax and legal opinion of
  2026-11-15, evening; D-46 point 11). It lets a successor operator established in the EU take
  over the vendor contracts without new signatures (runbook: ARC.35). It needs specific approval
  (the second box, artt. 1341 and 1342 c.c.). The Italian short text, drafted from the opinion's
  clause and pending the CMP.24 counsel approval of the exact wording:
  "Il Venditore presta fin d'ora il proprio consenso, ai sensi dell'art. 1407, comma 1, c.c., alla
  cessione del presente contratto a un nuovo Gestore stabilito nell'Unione europea, anche al di
  fuori di una cessione d'azienda (art. 2558 c.c.). La cessione ha effetto decorsi almeno 15
  giorni dalla comunicazione al Venditore su supporto durevole (art. 3, par. 2, Reg. UE
  2019/1150). Alla data del subentro il Venditore collega il proprio account Stripe Connect al
  nuovo Gestore; fino al collegamento i trasferimenti restano sospesi. Ciascun Gestore emette le
  fatture e adempie agli obblighi DAC7 per il proprio periodo di competenza."
- Customer-terms article "Order changes after payment and before shipping" (joint tax and legal
  opinion of 2026-11-16, D-47; requirements in [07](07-cart-orders-payments.md) §Order amendments,
  contract clauses). The counsel-approved Italian wording, "Modifiche all'ordine dopo il pagamento
  e prima della spedizione":
  "1. *Modifiche minori.* Prima dell'affidamento della merce al corriere, il Venditore o la
  Piattaforma possono apportare modifiche non peggiorative per il Cliente (quali il cambio di
  vettore a parità di costo o a costo inferiore con tempi di consegna equivalenti, correzioni
  dell'indirizzo di consegna richieste dal Cliente all'interno del medesimo Stato, ovvero la
  riduzione del prezzo o l'eliminazione di articoli divenuti indisponibili con rimborso automatico
  immediato della differenza). In caso di indisponibilità parziale, il Cliente mantiene la facoltà
  di annullare gratuitamente prima della spedizione anche la parte residua dell'ordine, ottenendo il
  rimborso integrale.
  2. *Modifiche sostanziali e consenso espresso.* Qualsiasi modifica che incida sugli elementi
  essenziali del contratto (quali la proposta di un articolo sostitutivo, un aumento del prezzo, una
  variazione significativa dei tempi di consegna o un cambio del paese/territorio fiscale di
  destinazione) costituisce una proposta di modifica contrattuale che richiede l'accettazione
  espressa del Cliente entro 72 ore dall'invio della comunicazione su supporto durevole. Il silenzio
  del Cliente equivale in ogni caso a rifiuto.
  3. *Effetti del rifiuto o della mancata risposta.* In caso di rifiuto o di mancata risposta entro
  72 ore, la proposta di modifica decade senza alcun onere per il Cliente e resta fermo l'ordine
  originario. Qualora il Venditore non possa evadere l'ordine alle condizioni originarie, l'ordine
  viene annullato e al Cliente viene rimborsato senza indebito ritardo — e comunque entro 14 giorni
  — l'intero importo pagato sullo stesso mezzo di pagamento utilizzato."
- Vendor clause (l), "Modifiche agli ordini pagati" (Changes to paid orders; joint tax and legal
  opinion of 2026-11-16, D-47; counsel's draft letter is the next free one after (k)).
  Counsel's final Italian wording (counsel 2026-11-16):
  "Prima della spedizione, ogni modifica sostanziale dell'ordine (articolo sostitutivo, aumento di
  prezzo, ritardo significativo o cambio di paese di consegna) ha valore di mera proposta e diviene
  efficace solo se accettata espressamente dal Cliente entro 72 ore; il silenzio vale come rifiuto.
  In caso di rifiuto o mancata risposta, il Venditore è tenuto a evadere l'ordine originario ovvero
  ad annullarlo con rimborso integrale al Cliente e applicazione del costo di rimborso. È vietato al
  Venditore proporre sistematicamente aumenti di prezzo dopo il pagamento; la violazione di tale
  divieto costituisce grave inadempimento ai sensi della clausola (m) e può comportare la
  sospensione dell'account. L'eventuale rettifica di fatture già emesse resta a carico esclusivo
  del Venditore."
  The text first cited the suspension clause as "[x]" because the vendor terms had no lettered
  suspension clause ((a) to (k) contain none). Counsel 2026-11-16: the sanction stays in the
  general suspension clause and (l) only refers to it, so that clause is now clause (m) below and
  (l) cites "(m)". The (l) wording is final only together with the (m) wording (CMP.24), and the
  CMP.40 publish guard refuses any terms version that still carries a placeholder such as "[x]".
  The sanction stays in clause (m) itself: predetermined grounds and a statement of reasons on a
  durable medium (P2B article 4, above); clause (l) only names the breach. Staff read the ORD.22 per-vendor
  metric (price-increase proposals and acceptance rate).
  Counsel 2026-11-16 answered the open (L) point: clause (l) is in the list approved with the
  second signature (artt. 1341 and 1342 c.c.), named by letter and title ("(l) Modifiche agli
  ordini pagati"), never by an omnibus reference; it goes in the second signature block, the
  approval sheet and the specific approval screen like (j) and (k) (VEN.13, VEN.14).

- Vendor clause (m), "Limitazione, sospensione e cessazione" (Restriction, suspension and
  termination; lane-a 2026-11-17 from counsel's 2026-11-16 answer on (l), D-47; wording approved
  by counsel 2026-11-18). The next free
  letter after (l). It is the general clause that clause (l) and any other breach refer to; the
  sanctions live here and nowhere else in the vendor terms. Content:
  - Grounds: a serious breach of the vendor terms or of the law, with a non-exhaustive list of
    examples: the systematic post-payment price increases banned by clause (l) ("bait pricing",
    ORD.22 metric), fraud or attempted fraud, illegal content or unsafe or non-compliant products
    (DSA notice and action, GPSR), repeated late shipping, and problems with the payment account
    (Stripe Connect account restricted or closed, a negative balance not covered by the SEPA debit
    of clause (e)).
  - Statement of reasons on a durable medium, given before or at the latest when a restriction or
    suspension takes effect, with the specific facts and the ground (P2B article 4(1) and (2); DSA
    article 17).
  - Termination of the whole service with at least 30 days' notice on a durable medium with the
    reasons (Part 4 above, `TERMINATION_NOTICE_DAYS`), except the article 4(4) cases: a legal or
    regulatory obligation, an imperative reason under national law, repeated infringement of the
    terms. In those cases too the reasons reach the vendor on a durable medium without undue delay
    (P2B article 4(4), third subparagraph; counsel 2026-11-18). The article 4(5) exception (reasons
    withheld under a legal ban or an ongoing investigation) is not written into the clause
    (counsel: not needed).
  - The vendor's right to clarify the facts and contest the measure through the internal
    complaint system (P2B article 4(3) and article 11; the DSA article 20 complaint channel is
    built from the start, so the platform offers it even though article 11 does not bind a small
    enterprise); a measure withdrawn on complaint is lifted without undue delay.
  - Effects of a suspension: the vendor's listings are hidden, no new orders are accepted, paid
    open orders are fulfilled by the vendor or cancelled with a full refund (refund fee per clause
    (f)), transfers follow the ledger and set-off rules of clauses (e) and (f) with amounts held
    to cover refunds and disputes on open orders, the API keys stay read-only (D-44, CORE.31); the
    suspension lifts when the cause is removed (VEN.1 `suspended` to `active`).
  Clause (m) is a clausola vessatoria (art. 1341 comma 2 c.c. names the power to withdraw from or
  suspend the contract): it goes in the second-signature list by letter and title ("(m)
  Limitazione, sospensione e cessazione"), the approval sheet and the specific approval screen
  like (j), (k) and (l) (VEN.13, VEN.14). A vendor on an older version re-signs it together with
  (l) in the same new version, with the 15 days' notice (VEN.16).
  Counsel 2026-11-18 confirmed the three points: the text complies with P2B article 4 and can go
  to production with the one addition to paragraph 3 below; (m) is a clausola vessatoria (power to
  suspend, withdraw or terminate, and the precautionary hold on transfers in paragraph 5) and is
  listed by letter and title in the second signature block next to (l); one new contract version
  carries both (l) and (m), with the 15 days' notice and one new double signature, and a trial
  vendor may waive the notice when signing (P2B article 3(2), third subparagraph), as for (l).
  ⚖️ Italian wording, **approved by counsel 2026-11-18** (CMP.24):
  "(m) Limitazione, sospensione e cessazione. 1. Il Gestore può limitare, sospendere in tutto o in
  parte o cessare la fornitura dei servizi al Venditore in caso di grave inadempimento al presente
  contratto o di violazione di legge, tra cui, a titolo esemplificativo e non esaustivo: la
  proposta sistematica di aumenti di prezzo dopo il pagamento vietata dalla clausola (l); la frode
  o il tentativo di frode; la pubblicazione di contenuti illegali o l'offerta di prodotti illegali,
  non sicuri o non conformi; ritardi ripetuti nella spedizione degli ordini; la limitazione o la
  chiusura del conto di pagamento collegato o il mancato ripianamento di un saldo negativo.
  2. Il Gestore comunica al Venditore su supporto durevole, prima o al più tardi nel momento in cui
  la limitazione o la sospensione ha effetto, la motivazione della decisione, con i fatti o le
  circostanze specifici e il motivo tra quelli del paragrafo 1 (art. 4, parr. 1 e 2, Reg. UE
  2019/1150). 3. La cessazione dell'intera fornitura dei servizi è comunicata con la motivazione e
  con almeno 30 giorni di preavviso su supporto durevole, salvo che il Gestore sia soggetto a un
  obbligo legale o regolamentare di cessarla prima, eserciti un diritto di recesso per un motivo
  imperativo previsto dal diritto nazionale o dimostri che il Venditore ha violato ripetutamente le
  presenti condizioni; anche nei casi in cui il preavviso di 30 giorni non si applica, il Gestore
  fornisce comunque al Venditore la motivazione su supporto durevole senza indebito ritardo (art.
  4, par. 4, Reg. UE 2019/1150). 4. Il Venditore può chiarire i fatti e
  contestare la decisione tramite il sistema interno di gestione dei reclami; se la decisione è
  revocata, il Gestore ripristina il Venditore senza indebito ritardo. 5. Durante la sospensione le
  offerte del Venditore non sono visibili e non sono accettati nuovi ordini; gli ordini già pagati
  sono evasi dal Venditore oppure annullati con rimborso integrale al Cliente e applicazione del
  costo di rimborso (clausola (f)); i trasferimenti al Venditore seguono le clausole (e) e (f) e il
  Gestore può trattenere gli importi necessari a coprire rimborsi e contestazioni sugli ordini
  aperti; le chiavi API restano attive in sola lettura. La sospensione cessa quando ne è rimossa
  la causa."

### Vendor contracts: language and acceptance evidence
- The vendor contract follows the vendor's language (EN, IT, DE, FR, ES), one text per language,
  and each version declares a prevailing language that wins in case of discrepancies; the clause
  is printed in every rendered PDF. Without a text in the vendor's language the vendor accepts the
  English text and explicitly acknowledges it. Details in [04](04-vendors-commissions-ledger.md).
- Acceptance online is a simple electronic signature under eIDAS (email one-time code plus MFA
  step-up), with the exact personalized PDF, its SHA-256 hash and an RFC 3161 timestamp.
- Double signature for onerous clauses (owner decision of 2026-11-07). Under articles 1341 comma
  2 and 1342 of the Italian civil code, clausole vessatorie in standard terms drafted by one party
  have no effect unless the other party approves them specifically in writing; this applies
  between businesses, so to vendor contracts. Templates and vendor clauses mark them (VEN.13), the
  PDF has a second signature block with the formula "Ai sensi e per gli effetti degli artt. 1341
  e 1342 c.c. si approvano specificamente le clausole n. ..." and the vendor approves them online
  in a second act, separate from the acceptance of the whole contract, with its own one-time
  code (VEN.14). The evidence of both acts is stored and timestamped. Re-acceptance of an older
  version (counsel 2026-11-16): a new or changed unfair-terms clause, such as clause (l), needs a
  new double signature, completed as today with the FEA/FEQ or the paper original, plus the 15
  days' notice on a durable medium (P2B article 3(2)); silence after the notice is not enough for
  a clause under art. 1341 comma 2. Counsel also offered a waiver sentence that would make the
  version effective at once (P2B article 3(2)); the owner chose not to use it (2026-11-16), so a
  vendor on an older version, the trial vendors included, re-signs both acts and the new
  version takes effect only after the 15 days' notice (VEN.16).
- Completing the specific approval. The specific approval counts as completed only when the
  vendor signs with a qualified or advanced electronic signature (VEN.17) or sends the paper
  original signed by hand, checked and approved by staff on receipt (VEN.16). Until then a
  pending requirement with a deadline and a consequence applies, and the contract text warns the
  vendor about it. Staff can require a qualified signature per version or per vendor.
- ⚖️ Legal risk, recorded as it is (not legal advice). A simple electronic signature such as the
  email one-time code has an evidentiary value that the judge assesses freely (CAD, legislative
  decree 82/2005, article 20 comma 1-bis), and case law is not uniform on whether it satisfies the
  written specific approval of article 1341. A qualified or advanced electronic signature
  satisfies the written form under the same article, and so does the paper original signed by
  hand. The online record of both acts remains evidence of the vendor's intent, but until one of
  the two routes is complete the marked clauses may be held ineffective while the rest of the
  contract stands. The owner's legal counsel must confirm the approach, the list of marked
  clauses, the text of the clause that warns the vendor, and whether to exclude the paper route
  and make the qualified signature mandatory.
- Retention: the PDF, the evidence package, the timestamp tokens, any signed upload and the scan
  of a paper original are kept in
  the private bucket for the whole vendor relationship and then for the retention period (proposed
  default: 10 years after the relationship ends, the ordinary limitation period in Italy ⚖️). The
  signer's personal data in the evidence are kept on the basis of establishing and defending legal
  claims (GDPR article 17(3)(e)), so a CMP.4 erasure request does not delete them; the CMP.4
  retention job deletes the files when the period ends. Evidence files are append-only and are
  never rewritten. Paper originals are kept in the physical archive recorded by staff for the
  same period.
- Timestamps come from a TSA behind the `TimestampAuthority` interface; the choice between a free
  TSA and a qualified one is an owner decision.

### CMP.6 — Consumer rights `[P1]`
- **Online withdrawal function** (EU directive 2023/2673, amending directive 2011/83/EU, applies
  from 2026-06-19; Italy: article 54-bis of the Codice del Consumo, legislative decree 209/2025, GU
  2026-01-08): button "withdraw from contract here" (IT "recedere dal contratto qui") clearly
  visible for the entire withdrawal period, minimal data, confirmation "confirm withdrawal" (IT
  "conferma recesso"), acknowledgement on a durable medium with content, date and time; the
  pre-contractual information says where the function is (article 49(1)(h)). ⚖️ Counsel checks the
  label in DE, FR and ES against each destination country's transposition.
- Online marketplace information (article 49-bis Codice del Consumo, from the Omnibus directive):
  on each offer, whether the vendor is a trader (its own declaration, CMP.10), that consumer law does
  not apply when it is not, the ranking parameters, and how obligations are split between vendor
  and platform.
- Legal guarantee notice: the harmonised notice on the legal guarantee of conformity and, where a
  vendor offers one, the harmonised label for a commercial durability guarantee (directive (EU)
  2024/825, Implementing Regulation (EU) 2025/1960, both from 2026-09-27; Italy: legislative decree
  30/2026) shown in the pre-contractual information.
- Pre-contractual information per language; legal guarantee; 14-day withdrawal by consumer country.
- Geo-blocking: no discrimination based on residence in the countries served.
- Omnibus: strikethrough price = lowest price in the last 30 days (price history in `catalog`);
  information on how reviews are verified.
  - Decided (owner, 2026-11-11): a variant's own price override wins over the product's sale; a
    sale never reaches an overridden variant (a vendor who wants it discounted sets that variant's
    price separately). The reference price follows the same rule.
  - Decided (owner, 2026-11-11): history stores the list price as entered (net); the reference
    price is converted at display time with the same tax decision as the price shown.

### CMP.7 — European Accessibility Act `[P1]`
- E-commerce services fall under the EAA. Service **microenterprises** (fewer than 10 employees
  and turnover or balance sheet ≤ €2M) are exempt (D-15, decided: adviser opinion 2026-11-11), so a micro-enterprise
  operator is exempt; the platform keeps WCAG 2.2 AA anyway because non-micro vendors have their
  own duties, and the vendor terms make vendors provide accessible descriptions and attachments (CMP.5).
- Recommendation: design to **WCAG 2.2 AA (EN 301 549 V4.1.1)** anyway. It costs little if done
  from the start, it is a de facto requirement for growth, and vendors with more than 10 employees may
  ask for it. Published accessibility statement.
- Standard version: EN 301 549 V4.1.1 (published 2026-09-02) moves to WCAG 2.2 A/AA and maps to
  the EAA. It still awaits citation in the Official Journal (expected late 2026); until then V3.2.1
  (WCAG 2.1 AA) is the legal reference. WCAG 2.2 AA covers 2.1 AA (except the removed 4.1.1
  Parsing), so the 2.2 target meets both.
- Automated audit: axe-core with the `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa` and `wcag22aa`
  tags on the key pages, reusing the THM.5 harness; the manual review covers what axe cannot
  check (focus not obscured, consistent help, redundant entry, accessible authentication). Theme
  rules are in [14](14-frontend-themes.md) 14.6.

### CMP.8 — AI-generated content `[P1]`
- AI Act (regulation (EU) 2024/1689, article 50 from 2026-08-02, as amended by regulation (EU)
  2026/1744). The marking duty of article 50(2) falls on the AI provider. As deployer, the platform
  must disclose AI-generated or AI-edited realistic images that could falsely appear authentic
  (deep fakes, article 50(4)): a product image produced or altered by AI carries a visible "AI
  generated" or "AI edited" label and the same flag in its metadata. AI-written product text
  reviewed by a person under editorial responsibility needs no label; the origin is tracked in
  `ProductTranslation` (`machine` / `reviewed`), and unreviewed machine text is never published as
  if reviewed.
- AI literacy (article 4, from 2025-02-02, as amended): staff who review AI drafts get a short
  documented briefing on the tool's limits.
- Vendor texts follow the ECGT bans on generic environmental claims (directive (EU) 2024/825, from
  2026-09-27): the enrichment policy (ING.5) never generates them.

### CMP.10 — Vendor obligations checklist with self-attestation `[P1]`
Owner decisions of 2026-11-07. The platform does not fulfil the vendor's own legal obligations
and does not check them one by one. It tells each vendor which obligations apply to it and asks
the vendor to answer each one under its own responsibility; the record of what the platform told
the vendor, and when, is evidence that the vendor was informed.

- **Obligations are data.** `VendorObligation` rows form a versioned checklist edited by staff and
  audited: code, title and explanation in the five interface languages, legal basis, competent
  authority, applicability (vendor country, EU or non-EU, legal form, product categories,
  destination countries), reminder settings and an optional consequence. The legal wording of
  every obligation and of the reminder emails is marked (L): the team drafts it and legal counsel
  approves it through CMP.24 before it reaches production ⚖️.
- **Three answers per binding obligation**: "yes, compliant"; "no"; "in progress", which requires
  an expected completion date. Each answer is a new append-only `ObligationAttestation` row with
  timestamp, checklist version, actor (user and VendorMember role) and an AuditLog entry; an answer
  is never overwritten. A new checklist version asks the vendor to re-attest the changed items.
- **Reminders**, all service emails through ARC.16 in the vendor's language (no marketing consent
  needed, no tracking pixel), each with a one-click link to that checklist item:
  - "In progress": a reminder a configurable lead time before the expected date, repeated at a
    configurable cadence, asking the vendor to review its profile data and update the answer. If
    the date passes and the answer is still "in progress", another reminder is sent and the vendor
    is flagged to staff.
  - "No": periodic reminders at a cadence set per obligation, with a global default. The message
    asks, in substance: "Did you know about this obligation? When do you plan to comply, to avoid
    sanctions from the competent authority or suspension of your marketplace account?" Sanctions
    are mentioned generically, naming the competent authority and the legal basis, never amounts.
    Suspension is mentioned only if a consequence is configured for that obligation. When the
    answer changes to "in progress" with a date, or to "yes", the "no" reminders stop and the
    date-based reminders take over.
  - After a configurable number of unanswered reminders the vendor is flagged to staff.
  - Every reminder sent is logged: an AuditLog entry plus the email outbox record.
- **Consequences**: by default a reminder and a staff flag. Each obligation can also carry an
  optional consequence (warn, block payouts, block sales, suspend) applied through the VEN.16
  deadline and consequence mechanism, audited and reversible by staff.
- **Staff view** of open answers: "no", "in progress", overdue dates and flagged vendors, with
  filters by obligation and country.
- **Platform duties are not self-attestations.** The DAC7 dataset, the DSA article 30 trader
  traceability data and KYC (Stripe) keep their blocking rules in the VEN.12 payout requirement
  table and in VEN.5 activation. The DSA article 30(1)(e) self-certification (the vendor offers
  only products that comply with Union law), which GPSR article 22, Batteries article 62(6)(b) and
  PPWR article 45(4) also require, is collected on the same screen but is a condition of
  activation, not a three-answer item. EPR registration numbers that the law asks the platform to
  obtain are CMP.11.

Seed obligations (first checklist version; staff can add more):

| Code | Obligation | Applies to | Legal basis (Italian authority as example) |
|---|---|---|---|
| VAT | VAT registration in the vendor's country; OSS for EU B2C distance sales above €10,000 a year | Every vendor; OSS for EU vendors selling to other member states | Directive 2006/112/EC art. 59c and Title XII; tax authority of the vendor's country (IT: Agenzia delle Entrate) |
| DISPATCH | Goods are dispatched from inside the EU VAT area, with no drop-shipping from outside it (a non-EU country, or a territory outside the VAT area such as the Canary Islands), while the platform admits only EU-established vendors (D-21) | Every vendor | Directive 2006/112/EC art. 14a(1); the platform would otherwise be the deemed supplier (CMP.13) |
| INVOICE | Issue the invoice or receipt for every sale, including the e-invoicing mandate of the vendor's country: IT SDI (B2B since 2019); BE Peppol (B2B from 2026-01-01); PL KSeF (2026-02-01 large, 2026-04-01 others, micro 2027-01-01); FR (receipt for all and issuing for large and mid-size from 2026-09-01, issuing for SMEs from 2027-09-01); DE (receipt from 2025-01-01, issuing from 2027-01-01 above €800,000 turnover and from 2028-01-01 for all); HR (B2B from 2026-01-01); intra-EU B2B e-invoicing in EN 16931 with digital reporting from 2030-07-01 (ViDA, directive (EU) 2025/516) | Every vendor | National VAT law; tax authority of the vendor's country |
| CONSUMER | 14-day withdrawal, refunds, legal guarantee of conformity | Every vendor selling to consumers | Directive 2011/83/EU, directive (EU) 2019/771; IT: Codice del Consumo, AGCM |
| GPSR | Manufacturer and, for non-EU manufacturers, EU responsible person data and safety information for each product | Vendors of consumer products | Regulation (EU) 2023/988; market surveillance authority (IT: MIMIT) |
| BATTERIES | Battery producer registration in each country of sale, an authorised representative where not established, battery labelling | Vendors of batteries or of products containing batteries | Regulation (EU) 2023/1542 arts 13, 55, 56; IT: legislative decree 29/2026, RENAP register |
| WEEE | WEEE producer registration in each country of sale, information on take-back | Vendors of electrical and electronic equipment | Directive 2012/19/EU; IT: legislative decree 49/2014, Registro AEE |
| PACKAGING | Packaging EPR registration in each country of sale | Vendors shipping goods in packaging | Regulation (EU) 2025/40 arts 44, 45 (from 2026-08-12); IT: CONAI |
| TYRES | End-of-life tyre (PFU) contribution and registration | Vendors selling tyres into Italy | Legislative decree 152/2006 art. 228, D.M. 182/2019; MASE |
| OILS | Used oil consortium membership and contribution | Vendors selling lubricating oils into Italy | Legislative decree 152/2006 art. 236; CONOU |
| CONFORMITY | Product-specific conformity: PPE marking for protective clothing and gloves, UNECE R22.06 approval for helmets, type approval for regulated vehicle parts | Vendors in those categories | Regulation (EU) 2016/425; UNECE R22; regulation (EU) 168/2013 |
| GREEN | No generic environmental claims or uncertified sustainability labels in product texts | Every vendor | Directive (EU) 2024/825; IT: Codice del Consumo arts 21–23, AGCM |
| DATA | Pre-contractual data information for connected products | Vendors of connected products | Regulation (EU) 2023/2854 art. 3(2) |

### CMP.11 — Marketplace verification duties: DSA trader traceability and EPR checks `[P1]`
- **DSA article 30 (KYBC)**: before a vendor can sell, the platform holds its name, address,
  telephone and email, identity document, payment account (Stripe), trade register entry where
  registered, and the self-certification (CMP.10); it makes best efforts to check them (VIES, trade
  register where available) and suspends a vendor whose data is inaccurate. Name, address,
  contacts, trade register number and self-certification are shown to consumers on the vendor's
  offers. The data is kept at least 6 months after the relationship ends.
- **DSA article 31 (compliance by design)**: the vendor interface collects the pre-contractual,
  product identification, safety and labelling information (CMP.3, battery and packaging labels,
  EPR numbers, Data Act information for connected products); an offer is checked for completeness
  before it goes live, and random checks against Safety Gate follow.
- **DSA article 32**: when the platform learns that an illegal or unsafe product was sold, it
  informs the buyers of the last 6 months (the illegality, the vendor's identity, the remedies), or
  publishes the notice when it has no contact.
- **Product liability** (directive (EU) 2024/2853, products placed on the market after 2026-12-08):
  the platform can identify the vendor and its EU economic operator within one month of a request,
  and product pages never present an offer as the platform's own (DSA article 6(3)).
- **EPR registration checks**: per vendor, per EPR stream (batteries, packaging, WEEE; tyres and
  oils for Italy) and per destination country, the registration number and the vendor's
  self-certification. Required by Batteries article 62(6) (from 2025-08-18) and PPWR article
  45(4) (from 2026-08-12) for platforms within DSA Chapter III Section 4, and by national laws in
  destination countries (DE: ElektroG 6(2), VerpackDG 13(4), BattDG; FR: Code de
  l'environnement L.541-10-9, where an unchecked marketplace takes on the seller's EPR obligations;
  ES: RD 1055/2022, RD 27/2021). Product categories map to EPR streams; an offer is not sold into a
  country whose check is active and for which the vendor has no registration number. The checks
  are configurable per country and stream.
- **Activation per country is an owner decision** (owner answer to Q-67, 2026-11-07). The checks
  are built at go-live and every country starts **off**. Turning a country's check on or off is a
  two-step flow: a staff operator proposes it (country, streams, reason, legal basis), and a
  platform owner (spec [02](02-core-identity-permissions.md)) approves or rejects it; the proposer
  can never approve their own proposal. Both steps write an AuditLog entry, and the setting shows
  its approval record (proposer, approver, dates, reason). ⚖️ The owner decides country by country
  on legal counsel's advice: whether the EU checks bind a small platform, and whether the national
  checks bind a foreign marketplace.

### CMP.12 — VAT records of facilitated supplies `[P1]`
- A platform that facilitates supplies must keep records of them (article 242a of directive
  2006/112/EC, article 54c(2) of implementing regulation (EU) 282/2011): vendor name, postal and
  electronic address or website, VAT or tax number, bank account if available, description of the
  goods, value, place of dispatch and arrival, time of supply, order number. They are kept 10
  years from the end of the year of the transaction and made available electronically on request.
- Built from the order snapshots (ORD.2) and the VEN.12 identity: an export per vendor and period,
  and a retention rule that keeps the data out of CMP.4 erasure. This is a record, not bookkeeping.
- The supplier's name, VAT number, country, registered office and contact e-mail are frozen in the
  vendor order's `vendor_snapshot` at order build, so a later profile change never alters an old
  period. Orders built before the registered office and e-mail were frozen are never rewritten:
  for them the export reads both from VEN.12 at export time. A legacy order imported later froze
  the profile of the import day, not of the order day. The `supplier_contact_source` column says
  which (`order`, `vendor_profile_at_import`, `vendor_profile_at_export`,
  `erased_at_anonymisation`). The office and e-mail of a sole proprietor are personal data kept
  only for the tax retention: anonymising the order after `tax_retention_until` drops both from
  `vendor_snapshot` (the database allows only that change, and only on an anonymised order),
  keeping the name, VAT number and country. An anonymised order exports both cells empty
  (`erased_at_anonymisation`), and its tax code and IBAN too, never today's VEN.12 profile. The tax code and the IBAN are never
  copied into the order (encrypted at rest, SEC.3): the export reads them from VEN.12.
- **What stays and what goes (owner decision 2026-12-07).** Keeping these records is a duty of
  every electronic interface that facilitates supplies, like DAC7 reporting, and it does not depend
  on the deemed-supplier rule: CMP.12 keeps them and exports them to the tax authorities on
  request. What is removed is the platform producing VAT-return data (OSS union or IOSS returns)
  and handling deemed-supplier VAT (CMP.18): the platform files no VAT return, and the vendor's own
  OSS return is fed by the TAX.10 data export.

### Deemed-supplier rules: decision D-21
Under article 14a of the VAT directive the platform itself becomes the VAT supplier when a vendor
not established in the EU sells goods already in the EU to consumers (widened from 2027-01-01 by
directive (EU) 2025/516), or when goods are imported in consignments of €150 or less. Similar rules
make the platform liable in the UK (consignments of £135 or less sold to UK consumers) and in
Switzerland (article 20a of the Swiss VAT act, from CHF 100,000 a year of small consignments).
These flows conflict with the no-invoicing principle. Owner decisions of 2026-11-07 (D-21, owner
answers to Q-65 and Q-66):

- **EU**: at go-live only vendors established in the EU can sell (CMP.13). Non-EU vendors (for
  example from Serbia or China) come later; the opening is designed now as P2 rows CMP.17 to
  CMP.22 and switched on only with the tax advisor ⚖️ (L). Owner decision 2026-12-07: the
  platform is not the seller, so the deemed-supplier flows are removed while every vendor is
  established in an EU country and dispatches from inside the EU VAT area (CMP.18, D-60). The
  rule applies only to sales by sellers not established in the EU or to imported goods ⚖️;
  admitting non-EU vendors needs a new owner decision first. A vendor in an EU country but in a
  territory outside the VAT area (the Canary Islands) is CMP.28's case.
- **United Kingdom**: B2C consignments to Great Britain of £135 or less are not sold on the
  platform. The buyer sends an order request to the vendor, who completes the sale outside the
  platform (CMP.14). ⚖️ (L) The tax advisor confirms before go-live that this design is not
  "facilitating" the supply under the UK online marketplace rules.
- **Switzerland**: a yearly counter of small consignments with alerts to the owner (CMP.15); the
  response at the threshold is decided with the tax advisor ⚖️ (L) (CMP.16).

### CMP.13 — Vendor establishment gate `[P1]`
- `PlatformOperator.allowed_vendor_countries`: the set of ISO 3166-1 countries where a vendor may
  be established, seeded with the EU-27 from the shared country constants (never a literal list in
  application code). It is changed only through
  `core.services.set_allowed_vendor_countries(countries, *, actor, reason, dry_run)`. The caller
  needs the platform owner permission (spec [02](02-core-identity-permissions.md)), which this task
  adds. The service creates a new `PlatformOperator` version, writes an AuditLog entry with the
  set before and after and the reason, and returns a `ChangeSet` that also lists the active vendors
  outside the new set. Shrinking the set suspends nobody: staff decide on the vendors listed.
- `engine.vendor_establishment(vendor)` is a pure function of the VEN.12 identity. It returns the
  registered office country and the country of the permanent establishment, when there is one. A
  vendor is admissible when one of them is in the allowed set. ⚖️ Evidence of a permanent
  establishment is checked by staff with the tax advisor's criteria.
- VEN.5 activation (`onboarding` → `active`) calls `assert_establishment_allowed(vendor)`, which
  refuses with a clear message naming the country. Applications from other countries can still be
  received and kept. When an active vendor's registered office or permanent establishment moves
  out of the set, staff get a flag and decide.
- Goods must also be dispatched from inside the EU VAT area: an import in a consignment of €150
  or less makes the platform the deemed supplier whoever the vendor is ⚖️ (for example an EU
  vendor that drop-ships from a non-EU warehouse, or ships from the Canary Islands, which are in
  Spain but outside the VAT area). At go-live this is a vendor declaration in the contract and
  a seed obligation of the CMP.10 checklist; CMP.17 later stores the ship-from country as data.

### CMP.14 — UK low-value consumer orders as vendor requests `[P1]`
- Scope: buyers in Great Britain who are not businesses, for each vendor consignment (the
  `VendorOrder` package) whose goods are worth £135 or less (intrinsic value, without transport
  and insurance unless they are part of the price). Northern Ireland (`BT` postcodes) follows D-02 (EU goods rules, TAX.18) and is outside this rule. The value is
  converted from EUR at the HMRC monthly exchange rate, kept as data. A buyer is B2B when a UK
  VAT number passes the HMRC check, through a client behind the same interface as the VIES client
  of TAX.5.
- Checkout turns such a consignment into **"send request to vendor"**. It reuses the quote request
  entry point and the vendor notifications of SHP.9 and SHP.10, but creates a `VendorLead`, not an
  order. The buyer sees a clear notice: the platform does not sell these goods, the vendor will
  contact them, and any sale is between the buyer and the vendor. Other vendors' consignments in
  the same cart stay normal sales.
- No Stripe charge, no `Order`, no ledger row and no commission. The platform sets no terms of
  sale and takes no part in payment or delivery: its role is lead referral only.
- The buyer's contact data goes to the vendor only after the buyer confirms it on the request
  screen (transparency notice, and consent where needed under GDPR). The transfer is logged, and
  the lead is in the CMP.4 export, erasure and retention rules.
- The vendor gets the request by email and in the vendor area, and contacts the buyer directly.
- The customer terms (CMS legal pages) say the platform is not a party to these sales.
- The rule is data (destination country, buyer type, value threshold and currency, validity),
  changed through an audited service; the seed row is Great Britain, B2C, £135. CMP.16 can add a
  Swiss row without code changes.
- Goods already in the UK sold by an overseas seller also make the marketplace liable, whatever
  their value. The CMP.13 dispatch rule (goods leave from inside the EU) keeps them out.
- UK orders above £135 stay normal platform sales. The buyer is told before payment that UK import
  VAT and duty are charged at delivery (DAP), unless the vendor's shipping method is marked as
  duties paid (DDP); the flag is stored per method.
- ⚖️ (L) The tax advisor confirms before go-live that the "no facilitation" test holds for this
  design: HMRC treats an operator that only lists, advertises or redirects, with no further
  involvement, as outside the online marketplace rules.

### CMP.15 — Swiss small-consignment counter `[P1]`
- A running counter per calendar year of the platform's turnover from small consignments to Swiss
  consumers: consignments whose computed Swiss import tax is CHF 5 or less (inclusive, computed to
  the cent), converted to CHF at the Swiss federal tax administration's published rate, kept as
  data. It is measured against the CHF 100,000 deemed-supplier threshold of article 20a of the
  Swiss VAT act.
- Destinations **Switzerland and Liechtenstein** both count: they form a single VAT and customs
  territory (article 3 letter a of the Swiss VAT act). The value of a consignment is goods plus
  transport, without subtracting partial refunds.
- The legal reference date of a consignment is the date of supply (shipping or import). The yearly
  alert counter uses the payment date, which is acceptable for an alert; the difference matters
  only around the year boundary.
- Alerts by email to the owner and staff at configurable levels (default 70% and 90%), once per
  level and year. The levels are changed through an audited service.
- The response at the threshold is CMP.16.

### CMP.16 — Swiss threshold response `[P2]`
- ⚖️ (L) Decided with the tax advisor before the counter reaches the threshold. The options are
  to register for Swiss VAT as the supplier of small consignments (against the no-invoicing
  principle, with recurring costs) or to switch Swiss small consignments to the CMP.14
  lead-only flow by adding a Swiss rule row. The second option needs only configuration, a
  checkout test and the matching terms text.

### Opening to non-EU vendors `[P2]`
Designed now, implemented later (D-21). None of this is active at go-live: CMP.13 keeps non-EU
vendors out, and the CMP.18 guard (D-60) makes `set_allowed_vendor_countries` refuse any country
outside the EU. The guard wins over the setting: the owner cannot widen the allowed set to a
non-EU country from the Manager. Admitting non-EU vendors needs a new owner decision, with the tax
advisor, and then a code change that lifts the guard. Each row is switched on by its own setting,
off by default. Owner decision 2026-12-07: no row of this section other than the CMP.18 guard (P1)
starts without that new decision, because a seller not established in the EU selling goods already
in the EU, or an import of €150 or less, would make the platform the deemed supplier ⚖️, against
the principle that the platform is not the seller.

- **CMP.17 — Non-EU origin in shipping.** The ship-from country is stored per shipping method or
  stock location and travels with the package to the tax and shipping engines. It decides whether a
  sale is an import or a supply of goods already in the EU. Zones, indicative delivery times and
  extra days for customs are configured per origin, on top of the shipping methods and special
  areas of SHP.12 and SHP.14.
- **CMP.18 — No deemed-supplier flows (owner decision D-60, 2026-12-07: vendors only in EU
  countries; replaces the deemed-supplier VAT flows).** The platform is not the seller and does
  no bookkeeping, so it never becomes the VAT supplier and produces no OSS or IOSS return data.
  The deemed-supplier rule (article 14a) applies only to goods already in the EU sold by a seller
  not established in the EU (article 14a(2)) and to goods imported from outside the EU VAT area
  in consignments of €150 or less (article 14a(1)) ⚖️ (scope to be confirmed by the tax
  advisor). While every vendor is established in the EU VAT area and dispatches from inside it,
  neither case can arise: the tax engine has no `deemed_supplier` outcome and the ledger no
  `deemed_vat` kind. CMP.18 makes the country part hold in code: `set_allowed_vendor_countries`
  (CMP.13) refuses a country outside the EU with a message that a new owner decision is needed,
  the Manager config page warns about a stored non-EU code and a system check reports it (P1 row
  CMP.18). The guard checks countries only. A vendor established in an EU country but in a
  territory outside the EU VAT area (the Canary Islands, and any other such TAX.7 territory)
  passes it, so CMP.28 stops that vendor at onboarding. The checkout block is a separate P2 row,
  CMP.43: a package dispatched from outside the EU VAT area (a non-EU country, or a TAX.7
  territory outside the VAT area) in a consignment of €150 or less is blocked at checkout once
  CMP.17 stores the ship-from location. Until then the DISPATCH obligation of CMP.10 covers it,
  and the row stays deferred while every vendor is established in the EU VAT area. If non-EU
  vendors are ever admitted, a new owner decision, with the tax advisor ⚖️ (L), comes first.
- **CMP.19 — Imports above €150.** Before payment the buyer sees who pays
  import VAT, customs duty and the carrier's clearance fee: at delivery (DAP, the default) or
  included in the price (DDP, flag per shipping method, shared with CMP.14). Consignments of €150
  or less from outside the EU VAT area are not sold (CMP.43), so no IOSS number is recorded and
  the €3 low-value duty and €2 handling fee of the EU customs reform never apply (owner decision
  2026-12-07).
- **CMP.20 — GPSR for products of non-EU manufacturers sold by non-EU vendors.** A product of a
  non-EU manufacturer needs an economic operator established in the EU (GPSR article 16, Market
  Surveillance Regulation article 4): manufacturer, importer, authorised representative or
  fulfilment service provider. CMP.3 already collects and shows the EU responsible person. CMP.20
  adds its type, its EU country and evidence of the mandate or contract. A non-EU vendor cannot be
  the importer itself. A listing without a valid EU operator is blocked, on the import pipelines
  too.
- **CMP.21 — DSA trader traceability for non-EU traders, and sanctions screening.** The article 30
  data of CMP.11 for traders outside the EU: identity document, trade register of the vendor's
  country where one exists, best-effort checks without VIES, and documents kept in their original
  language with staff notes. The spec had no sanctions screening. CMP.21 adds it: the vendor and
  its legal representative are screened against the EU consolidated financial sanctions list at
  activation and on every list update, matches go to staff review, and countries under
  comprehensive EU restrictions are never in the allowed set. It is a prerequisite for the first
  non-EU vendor.
- **CMP.22 — Stripe Connect for non-EU vendor countries.** Which vendor countries an EU platform can
  onboard as connected accounts, and which can receive only cross-border payouts under the
  recipient service agreement, is kept as data and checked against Stripe at review time
  (UNCERTAIN for Serbia and China). Charges and transfers stay in EUR, the payout currency and its
  conversion follow the Stripe account. A country without support keeps the vendor `on_request`
  (the D-19 pattern) or out of the allowed set. Builds on VEN.6 and PAY.3. If multi-currency is
  enabled (D-50, [19](19-multi-currency.md)), the charge and transfer currency for a vendor whose
  currency is not EUR is D-51 and this item is revisited in CUR.16.

### Accounting connector: data flow to invoicing software (D-48) `[P1]` (CMP.39 is P2)
Owner decision of 2026-11-16 (D-48), extending the owner answer to Q-68 (2026-11-07). The platform
still issues no invoices, for vendors or in its own name (the principle above; a commissionaire
model where the platform buys and resells is out). Instead it gives an **automatable data flow**
so that each vendor issues its own invoices, credit notes and debit notes from its own invoicing
software without retyping, and the operator's accountant gets commissions and plan fees the same
way. The connector is a set of formats, an API, webhooks and a return path:

- **Formats (CMP.23).** Per `VendorOrder` version: CSV, TSV, JSON and an XML close to UBL with
  its own document type and root element, mapped to the EN 16931 business terms (seller and buyer
  parties, lines, VAT category and rate, `tax_on`, totals). Refunds (PAY.4) and amendments
  (ORD.20) are exported as **variation documents** that reference the order version they change,
  with the ORD.20 difference statement as their lines. Every file is labelled
  "Documento non fiscale / Non-fiscal document, not an invoice", carries a stable reference ID
  and never an invoice number, so no tool takes it for an issued invoice.
- **Contract (CMP.35).** Public, versioned field mappings (MPMV field to FatturaPA element and to
  EN 16931 BT code) with sample files built from seed data, in `docs/accounting/v1/`. Format
  `v1` is stable: only compatible changes (new optional fields, new enum values announced in the
  changelog); a removal or a change of meaning needs `v2`, served in parallel for at least
  12 months (proposed default, to be confirmed by the owner).
- **Read API (CMP.36).** `/api/v1/accounting/` on the CORE.7 skeleton: vendor orders, refunds,
  amendments and statements of the key's vendor, with incremental sync ("changed since" cursor),
  stable IDs and pagination, so an importer that runs twice creates no duplicates.
- **Webhooks (CMP.37).** Signed outgoing notifications to an endpoint the vendor registers: order
  paid, refund or return, amendment applied, statement ready. They carry IDs and the cursor only;
  the receiver reads the data through the API.
- **Return path (CMP.38).** The vendor's invoice, credit-note or debit-note number and date linked
  to the order version, through the API or a Manager form. It is a reference only: reconciliation
  ("paid orders without an invoice reference"), the ORD.15 evidence pack and the ORD.20
  `invoice_issued_at` warning. The platform never validates it with SDI and never stores the
  invoice file. Tax adviser opinion 2026-11-17 (D-48 (b)): the reference is a descriptive record
  with no DAC7 effect and no e-archiving duty under D.M. 17/06/2014, since the platform neither
  issues nor stores the document; the number, date and kind are kept with the order-version
  snapshot under the order's 10-year tax retention.
- **Platform side (CMP.39).** The commission statements (CMP.2) and plan-fee statements (VEN.19)
  in the same formats and through the same API with a platform key, for the operator's
  accountant.

Rules for every part: tenant isolation (a vendor key reads and writes only its own vendor's data,
CORE.13), the CORE.12 rate limits with their own scope counters, `AuditLog` on every mutation
and on every read of personal data, the D-44 behaviour of suspended vendors (read only), and **no
personal data beyond what an invoice needs**: buyer name or company name, billing address, VAT
number or codice fiscale, SDI code or PEC for an Italian business buyer; no phone, no delivery
contact beyond the delivery address of the goods, no email, no payment details. Orders in
`restricted_tax_only` follow the ORD.14 masking for keys without the accounting role, and
`anonymized` orders return only their non-personal fiscal fields. Access goes through one
entitlement check, `accounting_connector_enabled(vendor)`. The connector is a **paid module** (owner,
D-48 (a), 2026-11-16): the check is `plan_allows(vendor, "accounting_connector")` (VEN.19, ARC.33), a
feature key in `VendorPlan.features` of the vendor's plan. At launch plans are not billed (D-04), so
which plans include the module is a plan setting the platform owner configures; the check stays a
single function. The read API (CMP.36), the return path (CMP.38) and the webhooks (CMP.37) all go
through it: a vendor whose plan lacks the module gets 403 on every accounting route and no webhook
delivery is made. Data already exported stays the vendor's, and losing the entitlement keeps the
vendor's endpoints and references (VEN.19). The module's terms (CMP.24 wording) state that the
sync of the vendor's document references serves administrative reconciliation only and does not
replace the vendor's own legal duty to keep its invoices (tax adviser opinion 2026-11-17).

### CMP.24 — Approval of legal wording `[P1]`
- Owner answer to Q-70 (2026-11-07): the team and the agents draft the legal wording, and legal
  counsel approves it. Vendor contracts already have their own versioning and approval (VEN.13);
  CMP.24 covers every other text marked (L): obligation texts and reminder emails (CMP.10), the
  non-fiscal label, pre-contractual and marketplace information (CMP.6), withdrawal labels and
  emails (ORD.8), the CMP.14 notices, and legal notices in emails.
- Each (L) text, in every language, stores a version (SHA-256 hash of the text), its draft author
  (person or agent) and the counsel approval (approver name or role, date, approved hash). gettext
  keys carry an `(L)` context; database texts carry the same fields.
- A text whose current hash has no matching approval cannot be published to production. The
  release check fails on it, and a production system check refuses to start. STAGE shows the text
  with a "pending legal approval" marker. Approvals are audited.
- Placeholder publish guard (CMP.40, lane-a 2026-11-17, after the "[x]" in clause (l)): a vendor
  contract version (VEN.13) or a customer-terms version cannot be published, and cannot be
  approved under CMP.24, while any of its language texts contains an unresolved placeholder.
  The patterns are a configurable list (default: `[x]`, `[X]`, `[Nome Piattaforma]`, `[ID]`);
  the VEN.13 merge-field syntax is not a placeholder and is ignored. The refusal names the text,
  the language and each match.

### Regimes reviewed and not applicable at launch
Checked on 2026-11-07 ([regulatory check](../dev/regulatory-check-2026-11.md)); reassess at every
regulatory check and when the platform grows.

- NIS2 (directive (EU) 2022/2555, Italy legislative decree 138/2024): online marketplaces are in
  Annex II, but only medium and large entities are in scope (50 staff or more, or turnover and
  balance sheet above €10M). Out of scope at launch.
- Cyber Resilience Act (regulation (EU) 2024/2847): the marketplace software is a service, not a
  product with digital elements, and a mere marketplace is not a distributor. Vendors selling
  connected products have distributor duties from 2027-12-11 (a CMP.10 item to add then).
- DAC8 (directive (EU) 2023/2226): crypto-asset service providers only. Not applicable.
- PSD3 and the Payment Services Regulation: provisionally agreed on 2025-11-27, not yet published;
  application about 21 months after publication. Stripe is the licensed provider; D-08 is decided
  (adviser opinion 2026-11-11): no PSD2 licence while every customer payment goes through Stripe Connect.
- ViDA (directive (EU) 2025/516): Single VAT Registration from 2028-07-01, intra-EU digital
  reporting and e-invoicing from 2030-07-01, both vendor duties. The article 14a change from
  2027-01-01 is not expected to apply while CMP.13 admits only vendors established in the EU VAT
  area (CMP.18, CMP.28) ⚖️ (the tax advisor confirms); admitting non-EU vendors needs a new owner
  decision.
- EU customs reform: a €3 duty per item on low-value consignments from 2026-07-01 (regulation (EU)
  2026/382) and a €2 handling fee per item from 2026-11-01 apply to imports only. At go-live D-21
  admits only EU-established vendors, and consignments of €150 or less from outside the EU are not
  sold (the DISPATCH obligation of CMP.10, later the CMP.43 checkout block; CMP.19), so they do not
  apply.

### CMP.28 — Vendors in special territories `[P1]` (follow-up of D-26.3, D-28)

- **Madeira and the Azores** are inside the EU VAT area with their own rates (for example 22% and
  16% standard), so B2B intra-EU sales from there follow the normal VIES rules.
- **The Canary Islands** are in Spain, an EU country, but outside the EU VAT area (IGIC, 7%
  standard). Goods sent from there into the VAT area are a VAT import, with customs formalities. A
  B2C consignment of €150 or less from there is an import under article 14a(1), and a vendor
  established there may count as not established in the EU for article 14a(2) ⚖️: either case
  would make the platform the deemed supplier, which the owner decision of 2026-12-07 (CMP.18)
  rules out. The CMP.18 guard checks countries only, so it lets a Canary Islands vendor through
  (country ES); the onboarding gate below is what stops it, and the CMP.43 checkout block covers a
  package dispatched from there. Whether onboarding refuses such a vendor outright or may admit one
  after manual review is still open for the owner.
- TAX.7's seeded territories must match this: the Canaries out, Madeira and the Azores in with
  their own rates.
- Vendor onboarding (the CMP.13 gate) refuses an establishment in an out-of-VAT territory, or
  routes it to manual review.
- A Madeira or Azores vendor's orders are taxed with its territory rates through TAX.14 (vendor
  territory in `TaxContext`). A vendor established outside the VAT area (the Canaries) or in a
  `special` territory is still refused by the tax engine with `UnresolvedTerritory`: a Canaries B2C
  sale is an import, possibly with the platform as deemed supplier for consignments up to EUR 150
  (Directive 2006/112/EC art. 14a(1)), and no IOSS or deemed-supplier handling exists yet (CMP.18).
- TAX.14 reads the vendor territory from the registered office's postcode. The territory that
  counts is where the goods leave (art. 32), so once CMP.17's ship-from location exists the vendor
  territory must come from it.

## 11.3 Tasks

| ID | Micro-task | Pri | Hours | Depends on | Done when |
|---|---|---|---|---|---|
| CMP.1 | DAC7 quarterly aggregates + annual export, reading the dataset and completeness from VEN.12; a confirmed operator-owned vendor's sales follow D-22 (not reported, VEN.26); `Consideration` (T-6, adviser opinion 2026-11-11) is the amount paid or credited to the vendor net of the platform's fees and taxes, and the fees go in the separate `Fees` field; the PR is flagged for human review (DAC7); a refund marked "outside the platform" (D-41) does not reduce the reported consideration (confirmed by the tax advisor, 2026-11-13: the report covers what passed through the platform's payment system; vendor clause (i), CMP.5) | P1 | 12 | VEN.5, VEN.4, VEN.12 | Test export validates against the Agenzia delle Entrate DPI XML schema and is checked by the advisor; excluded sellers (under 30 sales and €2,000 or less) are left out; each reported vendor gets its data; regression cases (T-6): on a 100 order with a 10 coupon and fees of 15 before the coupon, a vendor coupon reports Consideration 75 and Fees 15, and a Q-90 platform coupon reports Consideration 85 and Fees 5; an order line marked refunded outside the platform keeps its consideration in the DAC7 aggregate |
| CMP.2 | Non-fiscal commission statement (pro-forma) per vendor and period from the ledger, with VEN.12 party data, as PDF per language and CSV/JSON export mappable to FatturaPA fields; no invoice issuing, no e-invoicing channel; statement lines (adviser opinion 2026-11-11, T-8, T-1, T-5): the refund fee as a platform service line of its own with the commission's VAT treatment; commission given back before the period is invoiced as the gross line plus a negative "commission on refunded orders" line; after invoicing, a credit note or a negative line on the next statement referencing the earlier one, both supported; a platform coupon or platform-paid free shipping reduces the commission and an excess over an order's commission is netted against the vendor's commissions of the period; the total of a period never goes below zero, and an excess larger than the whole period's commissions carries over to the next period as a vendor credit against future commissions, never paid out in cash (owner, 2026-11-11); statement content (tax adviser opinion 2026-11-15, D-46): the vendor's fiscal data (legal name, address, codice fiscale, VAT number with prefix and VIES result, SDI code or PEC) and fiscal category `IT_ORD`, `IT_FORF`, `EU_VIES` or `EXTRA_UE` (VEN.34); the statement ID and period; the detail per event (order ID, order or refund date, taxable amount, commission, collection cost, plan fee, reversals with the original order and date, refund fee); a summary per item with the VAT rate or Natura and the exact Italian wording per operator regime and vendor category of the CMP.2 section table; in RF19 the `DatiBollo` flag on a statement above EUR 77.47 and the stamp duty recharge line (2.00, Natura N2.2); a reversal before the monthly invoice as a negative line, after it the data for a TD04 credit note referencing the original invoice; the monthly invoice is issued by the 15th of the following month by the operator's own invoicing program from this export, never by the platform software | P1 | 8 | VEN.4, VEN.12 | A seed vendor's statement and export are labelled "Documento non fiscale / Non-fiscal document, not an invoice" in all five languages, carry a stable reference ID and no invoice number sequence, and their totals match the ledger; a refund before invoicing gives a gross commission line and a negative "commission on refunded orders" line; a refund after invoicing can produce either a credit note or a negative line that references the earlier statement; the refund fee is a separate line; a platform coupon larger than its order's commission reduces the other commissions of the period; no period total is negative; regression case: an excess larger than a period's commissions leaves that period at zero, is carried as a vendor credit, reduces the next period's total by the remainder, no payout or cash line is created, and no period total is negative; the export carries the vendor's fiscal data, category and VIES result, the statement ID and period, the per-event detail and the per-item summary; in RF19 an Italian vendor's lines are 0.00 N2.2 with the RF19 Italian-vendor wording, an `EU_VIES` vendor's N2.2 with the RF19 EU wording, and a statement of 77.48 or more gets `DatiBollo` and the 2.00 N2.2 recharge line while one of 77.47 gets neither; in RF01 an Italian vendor's lines are 22%, an `EU_VIES` vendor's 0.00 N2.1 with the reverse-charge wording and the INTRA-1 quater flag, an `EXTRA_UE` vendor's 0.00 N2.1 with the not-subject wording; a refund after the invoice gives TD04 data with the original invoice reference and the original rate or Natura |
| CMP.3 | `GpsrInfo` with per-vendor defaults, publication block, product page with picture, recall procedure; GPSR article 22 marketplace duties: points of contact, authority orders within 2 working days, safety notices within 3 working days, Safety Gate checks, repeat-offender suspension | P1 | 12 | CAT.1 | Product without GPSR cannot be published; a safety notice and an authority order show their working-day deadline and an overdue one alerts staff |
| CMP.4 | GDPR: customer export and erasure that anonymises the profile and non-fiscal data and never touches concluded orders (D-29), sub-processor register, retention job; erasure for a closed vendor's owner as restriction plus deletion of the data not under a retention duty (Q-16) | P1 | 12 | ORD.2 | Erasure request on a seed order; an erasure request from a closed vendor's owner keeps the membership, contract evidence, DAC7, ledger and order records, deletes the rest, and the retention job anonymises the kept data once the period ends (test with a frozen clock) |
| CMP.5 | DSA duties of every platform (points of contact, terms, notice and action, statement of reasons, criminal offence notification) and P2B (reasons for restrictions, 30 days' notice of termination, ranking page, differentiated treatment and data access in the terms); vendor terms acceptance is VEN.5, VEN.13 to VEN.16; contract clauses (adviser opinion 2026-11-11; owner, 2026-11-11), each stated in the terms as a requirement: customer terms (a) payment through the platform discharges the customer's debt towards the vendor (Italian civil code art. 1188, D-08); (b) compatibility data of the garage is declared by the vendor, the platform does not guarantee it, and for a consumer customer an incompatibility with what was declared is a conformity defect (Codice del consumo art. 129 and following) borne by the vendor (Q-G8); (c) a description of the Garage filter (Q-G2); vendor terms (d) the platform does not provide payment services; Stripe provides the payment service under its Connected Account Agreement, which the vendor accepts by authorising collection through the platform (D-08); (e) the vendor agrees to contractual set-off of commissions, collection costs, amounts refunded to customers and refund fees against transfers (art. 1252), with SEPA debit under its mandate for a negative balance (D-08); (f) the refund-fee clause of VEN.33: Stripe's actual cost of the refund plus the exact EUR 2.00 fixed part, the platform-error exception and 15 days' notice of a change (L-10), with no sentence letting the vendor pass the fee on to consumers (owner's legal review 2026-11-13, Codice del consumo artt. 56-57); (g) vendors provide descriptions and attachments accessible within the meaning of the accessibility legislation (Legislative Decree 82/2022, D-15); (h) the vendor answers for its declared compatibility and indemnifies the platform against third-party claims (Q-G8); (i) for the annual DAC7 report (Legislative Decree 32/2023) the platform reports only the consideration and refunds that pass through its own payment system, so a refund the vendor makes outside the platform (D-41) does not reduce the reported amount and the vendor documents it in its own accounts (tax advisor, 2026-11-13: the reported figure is what the platform paid or credited, and a self-declared outside refund would expose the platform to the art. 12 penalties for an inaccurate report); (j) "Regime fiscale, bollo e IVA sui corrispettivi" (tax adviser 2026-11-15, D-46): all the platform's fees are net of VAT and statutory charges; while the operator is in the flat-rate regime (RF19) its invoices carry no VAT and the EUR 2.00 stamp duty on an invoice above EUR 77.47 is charged to the vendor on the same invoice and set off against transfers; when the operator leaves RF19 the same amounts become the taxable base and statutory VAT (22% for Italian vendors, reverse charge for EU vendors) applies automatically from the legal date of the new regime, without the 15 days' P2B notice, because it is a legal obligation (art. 3(4)(a) Reg. (EU) 2019/1150); (k) "Cessione del contratto e subentro" (consolidated tax and legal opinion 2026-11-15, D-46): the vendor's prior consent (art. 1407 comma 1 c.c.) to the assignment of the contract to a new operator established in the EU, also outside a transfer of business (art. 2558 c.c.), effective at least 15 days after notice on a durable medium (art. 3(2) P2B); at the takeover the vendor reconnects its Stripe Connect account to the new operator, and transfers stay suspended until it does; each operator handles its own invoicing and DAC7 for its own period (runbook ARC.35); (l) "Modifiche agli ordini pagati" (Changes to paid orders; joint tax and legal opinion 2026-11-16, D-47): a substantial change before shipping is only a proposal, effective on the customer's express acceptance within 72 hours, silence is a refusal; on refusal the vendor ships the original order or cancels it with a full refund and the refund fee; the anti-abuse rule (no systematic price increases after payment; a breach may lead to restriction or suspension under P2B, with a statement of reasons); the correction of invoices already issued is the vendor's alone; clause (l) is among the clauses of the second signature (artt. 1341 and 1342 c.c.; counsel 2026-11-16), its text cites the vendor-terms suspension clause (m), and a vendor on an older version re-accepts it with a new double signature (VEN.16); (m) "Limitazione, sospensione e cessazione" (Restriction, suspension and termination; lane-a 2026-11-17 from counsel's 2026-11-16 answer, D-47; Italian wording approved by counsel 2026-11-18): the general clause the (l) breach refers to, with the grounds of a serious breach (examples: the (l) bait-pricing abuse, fraud, illegal content or products, repeated late shipping, payment-account problems), the statement of reasons on a durable medium at or before the measure takes effect (P2B article 4(1) and (2)), 30 days' notice for termination of the whole service except the article 4(4) cases, where the reasons still reach the vendor without undue delay, the vendor's right to clarify through the internal complaint system (P2B articles 4(3) and 11) and the effects of a suspension (listings hidden, no new orders, paid open orders fulfilled or refunded, transfers per the ledger and set-off rules, API read-only per D-44); customer terms also carry two articles on reviews (counsel 2026-11-13, spec 16 §16.3 and §16.9): "Review invitations and opt-out" (the invitation as legitimate interest with the soft opt-in of art. 130(4), the opt-out at checkout and in every email, one invitation only, no promotion in the "Delivered" email) and "Verified reviews and moderation" (the legal basis, the nickname consent, the free licence to publish and translate, reports with a specific reason under DSA article 16, statement of reasons under article 17, no removal for a low rating), and customer terms also carry the article "Order changes after payment and before shipping" (joint opinion 2026-11-16: minor changes, substantial changes with express acceptance within 72 hours and silence as refusal, effects of a refusal with a full refund without undue delay and within 14 days); the Italian wording of (a) to (h) is the owner's legal review of 2026-11-13, of (i) the tax advisor's, of (j) the tax adviser's of 2026-11-15 with "o art. 196 Dir. 2006/112/CE" added by the consolidated opinion, and of (k) drafted from the consolidated opinion, of (l) and of the customer article "Order changes after payment and before shipping" counsel's of 2026-11-16 (CMP.5 section); vendor onboarding collects, separately from the acceptance of the whole contract, the specific approval of the onerous clauses (art. 1341 comma 2 c.c., a second tick, VEN.13 and VEN.14 marking and flow), naming at least the platform's non-liability for declared compatibility and the indemnity ((b) and (h)) and the set-off, SEPA debit and refund fee ((e) and (f)), and, per the consolidated opinion of 2026-11-15, the regime and VAT clause (j) and the assignment clause (k), and clause (l), approved with the second signature (counsel 2026-11-16, D-47), and clause (m), a clausola vessatoria under art. 1341 comma 2 c.c. (power to suspend or withdraw), in the same list; the "How we rank results" page describes the Garage filter (Q-G2) | P1 | 11 | VEN.5 | A notice gets a tracked outcome and the vendor a statement of reasons; a termination cannot take effect before 30 days from its notice; the customer and vendor terms versions in force carry clauses (a) to (m) and the customer article "Order changes after payment and before shipping" in the five languages, each with its CMP.24 approval record; the vendor contract version with clauses (d) to (m) marks the compatibility non-liability and indemnity, the set-off, SEPA debit and refund-fee clauses, clause (j), clause (k), clause (l) "Modifiche agli ordini pagati" and clause (m) "Limitazione, sospensione e cessazione" as clausole vessatorie, and a vendor cannot activate until it has given their specific approval as a separate act from the acceptance of the whole contract (art. 1341 comma 2 c.c.); clause (f) has no sentence letting the vendor pass the refund fee on to consumers; the ranking page describes the Garage filter; clause (j) states that the fees are net of VAT, the RF19 stamp duty recharge above EUR 77.47 and the automatic statutory VAT from the legal date of a new regime without the 15 days' notice, and its Italian text cites "art. 7-ter D.P.R. 633/1972 o art. 196 Dir. 2006/112/CE"; clause (k) states the prior consent to assignment to an EU operator (art. 1407 comma 1 c.c., also outside art. 2558 c.c.), the 15 days' notice on a durable medium, the Stripe reconnection with transfers suspended until it is done, and invoicing and DAC7 by period; clause (l) states that a substantial change is only a proposal needing express acceptance within 72 hours with silence as refusal, the vendor's duty to ship the original order or cancel with a full refund and the refund fee, the ban on systematic post-payment price increases as a serious breach under clause (m) with suspension under P2B, and that correcting invoices is the vendor's, and its text contains no "[x]" or other placeholder (CMP.40); clause (m) states the grounds with the (l) abuse among the examples, the statement of reasons on a durable medium at or before the measure takes effect, the 30 days' notice of termination with only the article 4(4) exceptions and the reasons without undue delay in those cases too, the clarification through the internal complaint system and the effects of a suspension (listings hidden, no new orders, open orders fulfilled or refunded, transfers per the ledger rules, API read-only); the customer article states the three paragraphs (minor changes and cancelling the rest, substantial changes with express acceptance within 72 hours on a durable medium and silence as refusal, a refusal leaving the original order or a full refund without undue delay and within 14 days on the same means of payment); statements of reasons are visible to the vendor in the Manager (shop.statements), read only, scoped to its own notices, with no notifier identity (DSA art. 17(3)(b)) |
| CMP.6 | Online withdrawal, 30-day price history (Omnibus), pre-contractual information, marketplace information (art. 49-bis Codice del Consumo), harmonised legal guarantee notice | P1 | 10 | ORD.2, CAT.1 | Correct strikethrough price in tests; every offer shows the vendor's trader status and the split of obligations; checkout shows the harmonised legal guarantee notice |
| CMP.7 | Automated accessibility audit in CI (axe, WCAG 2.2 AA tags) + manual review + statement; D-15 decided (adviser opinion 2026-11-11): a micro-enterprise operator is exempt from the EAA and the platform keeps WCAG 2.2 AA anyway; the vendor accessibility clause is in CMP.5 | P1 | 8 | THM.5 | Zero axe violations with the `wcag22aa` tag on key pages; manual review recorded; statement published |
| CMP.8 | AI Act transparency: "AI generated" or "AI edited" label and metadata flag on AI-produced product images, origin tracking of AI text, staff AI literacy briefing | P1 | 4 | CAT.4, ING.5 | An AI-edited image shows its label on the product page and in its metadata; unreviewed machine text cannot be published as reviewed |
| CMP.9 | WCAG 2.2 SC 3.3.8 (accessible authentication) on the authentication templates of CORE.4 and CORE.5: paste allowed in every password and code field, `autocomplete` tokens (`current-password`, `new-password`, `one-time-code`, `username webauthn`), passkeys offered, Turnstile without a puzzle | P1 | 3 | CORE.4, CORE.5, THM.3 | e2e test pastes a password and a TOTP code; the template lint finds the `autocomplete` tokens; Turnstile runs in managed or invisible mode |
| CMP.10 | Vendor obligations checklist with self-attestation: versioned `VendorObligation` data with applicability rules, three answers (yes, no, in progress with date) as append-only attestations, date-based and "no" reminders with one-click links, staff flags after N unanswered reminders, optional VEN.16 consequence per obligation, staff view of open answers, seed obligations; email wording approved by counsel through CMP.24 (L); reminder emails link through CORE.15 secure action links | P1 | 24 | VEN.12, VEN.16, ARC.16, ARC.9, CORE.9, SEC.4, CORE.15 | A seed vendor sees only the obligations that apply to it; an "in progress" answer without a date is refused; changing an answer adds a row and an AuditLog entry; a "no" answer sends reminders at the configured cadence that stop when the answer becomes "in progress" or "yes"; an overdue date and N unanswered reminders flag the vendor to staff; every reminder is in the audit log and the outbox; suspension is mentioned only when a consequence is configured |
| CMP.11 | DSA articles 30–32 (trader data, display on offers, compliance by design, buyer notification) and EPR registration checks per vendor, stream and destination country (Batteries art. 62(6), PPWR art. 45(4), DE/FR/ES national checks), vendor identification on request for product liability; per-country activation off by default, proposed by staff and approved by a platform owner, both steps audited | P1 | 19 | VEN.12, CMP.3, CMP.10, CAT.1, CMP.13 | An offer in a category mapped to an EPR stream is not sold into a country whose check is active without the vendor's registration number there; every country's check is off until a platform owner approves a staff proposal, the proposer cannot approve it, both steps are in the audit log and the setting shows who approved it and when; the trader data shows on the offer; an illegal-product decision produces the list of buyers of the last 6 months to inform |
| CMP.12 | VAT records of facilitated supplies (art. 242a VAT directive, art. 54c Reg. 282/2011): export per vendor and period, 10-year retention outside CMP.4 erasure; a record-keeping duty of the platform like DAC7, independent of the deemed-supplier rule, given to the tax authorities on request; no VAT-return data (owner decision 2026-12-07) | P1 | 4 | ORD.2, VEN.12 | The export of a seed period holds every field of article 54c(2) and an erasure request leaves the records in place |
| CMP.13 | Vendor establishment gate (D-21): `PlatformOperator.allowed_vendor_countries` seeded with the EU-27, changed only through an audited service with the platform owner permission and limited to EU countries by the CMP.18 guard (D-60: the guard wins, widening the set to a non-EU country needs a new owner decision and a code change); `vendor_establishment()` from the VEN.12 registered office and permanent establishment; VEN.5 activation refused outside the allowed set | P1 | 5 | VEN.5, VEN.12, ARC.7, SEC.4 | A vendor with its registered office in a non-EU country (RS, CN) and no permanent establishment in the allowed set cannot be activated and gets a clear message, while an IT vendor can; the default set is the EU-27; changing the set writes an AuditLog entry with before and after, a dry run writes nothing, and a user without the platform owner permission is refused |
| CMP.14 | UK B2C consignments of £135 or less per vendor as lead-only `VendorLead` requests (D-21): checkout notice, no charge, no order, no ledger or commission, buyer contact passed to the vendor only after confirmation and logged, vendor email and vendor area entry, HMRC VAT number check for B2B, HMRC monthly rate as data, rule rows as data; DAP or DDP notice per shipping method for UK orders above £135; ⚖️ (L) tax advisor confirms the no-facilitation test before go-live | P1 | 12 | ORD.3, SHP.9, SHP.10, TAX.5 | A GB consumer cart with a £100 consignment from one vendor and a £200 one from another creates one lead and one paid order; the lead has no PaymentIntent, ledger row or commission; the vendor receives the request only after the buyer confirms the data transfer, and the transfer is in the audit log; a buyer with a valid UK VAT number pays normally; the £200 order shows the DAP notice |
| CMP.15 | Swiss small-consignment counter: yearly turnover of consignments to Swiss and Liechtenstein consumers (one VAT territory) with import tax of CHF 5 or less, CHF rate as data, alerts to owner and staff at configurable levels (default 70% and 90% of CHF 100,000), levels changed through an audited service | P1 | 4 | ORD.2, ARC.9, ARC.16 | Seed orders above and below the CHF 5 import tax limit count correctly, Liechtenstein included; crossing 70% and then 90% sends one alert each, once a year; the counter restarts on 1 January |
| CMP.16 | Swiss threshold response, ⚖️ (L) decided with the tax advisor: Swiss VAT registration as supplier, or a Swiss row in the CMP.14 lead-only rules | P2 | 3 | CMP.14, CMP.15 | With the Swiss rule active, a Swiss consumer's small consignment becomes a lead and a larger one stays a normal order; the customer terms mention Switzerland |
| CMP.17 | Non-EU origin in shipping: ship-from country per shipping method or stock location passed to the tax and shipping engines, zones, indicative delivery times and customs extra days per origin, built on SHP.12 and SHP.14; the ship-from location also replaces the registered-office postcode as the source of TAX.14's vendor territory (the departure place of art. 32 Directive 2006/112/EC) | P2 | 6 | SHP.3, SHP.4, SHP.12, SHP.14, CMP.13 | A package shipped from RS to IT carries its origin to the tax context and shows the customs extra days; a method without a ship-from country is refused; a vendor registered in mainland Portugal shipping from a Madeira location is taxed with the Madeira rate |
| CMP.18 | EU-only vendor establishment countries, the guard (owner decision D-60, 2026-12-07; replaces the deemed-supplier VAT flows of D-21): the platform is not the seller, never becomes the VAT supplier and produces no OSS or IOSS return data; the rule (VAT directive art. 14a) applies only to sellers not established in the EU or to goods of €150 or less imported from outside the EU VAT area ⚖️ (scope confirmed by the tax advisor), so it cannot arise while every vendor is established in the EU VAT area and dispatches from inside it; the guard checks countries only, so a vendor in an EU country but in a territory outside the VAT area (the Canary Islands) is stopped by CMP.28, not here; `set_allowed_vendor_countries` (CMP.13) refuses a country outside the EU with a message that a new owner decision is needed, the Manager config page warns when the stored set holds a non-EU code, and a system check reports it; no `deemed_supplier` tax outcome and no `deemed_vat` ledger kind; admitting non-EU vendors needs a new owner decision | P1 | 3 | CMP.13 | Adding a non-EU country (for example RS) to the allowed set is refused with the message and leaves the set and the audit log unchanged; an EU country is still accepted; a stored non-EU code shows the Manager warning and the system check; the tax engine and the ledger have no deemed-supplier outcome or kind |
| CMP.19 | Imports into the EU above €150: buyer information on import VAT, duty and carrier clearance fee, DAP (default) or DDP per shipping method; consignments of €150 or less from outside the EU VAT area are not sold (CMP.43), so no IOSS number, €3 low-value duty or €2 handling fee is handled (owner decision 2026-12-07) | P2 | 8 | CMP.18, CMP.43, CMP.14, CMP.6, ORD.3 | A €300 import shows the DAP charges before payment and a DDP method shows none; a €100 consignment from outside the EU VAT area is blocked by CMP.43 and no order stores an IOSS number |
| CMP.20 | GPSR for non-EU vendors: EU economic operator (GPSR art. 16, Market Surveillance Regulation art. 4) with type, EU country and mandate or contract evidence on `GpsrInfo`; a non-EU vendor cannot be its own importer; listing blocked without it, pipelines included | P2 | 6 | CMP.3, CMP.13 | A non-EU vendor's product of a non-EU manufacturer without a valid EU operator cannot be published or imported, with one it shows the operator on the product page |
| CMP.21 | DSA art. 30 trader traceability for non-EU traders (identity document, third-country trade register, checks without VIES, documents in the original language) and EU consolidated financial sanctions screening of the vendor and its legal representative at activation and on each list update, matches to staff review | P2 | 8 | CMP.11, CMP.13, ARC.9 | A non-EU test vendor cannot be activated without its article 30 data; a name on a test sanctions list blocks activation and opens a staff review; a list update re-screens active vendors |
| CMP.22 | Stripe Connect for non-EU vendor countries: supported connected-account and cross-border payout countries (recipient service agreement) as data, EUR charges and transfers, payout currency per account; an unsupported country keeps the vendor `on_request` | P2 | 6 | VEN.6, PAY.3, CMP.13 | A vendor from a country marked unsupported cannot sell online and shows as on request; a supported cross-border country gets a recipient account and its EUR transfers reconcile with the ledger |
| CMP.23 | Accounting connector 1/5, export formats (owner decision 2026-11-16, D-48; promoted from P2 and widened, owner answer to Q-68; §Accounting connector): per `VendorOrder` version a non-fiscal order-data export mapped to the EN 16931 business terms (seller and buyer parties, lines, VAT category, rate and `tax_on` per tax portion, shipping, totals) as CSV, TSV, JSON and a UBL-like XML with its own document type and root element; refunds (PAY.4) and applied amendments (ORD.20) as variation documents that reference the order version they change, with the ORD.20 difference statement as their lines; every file labelled "Documento non fiscale / Non-fiscal document, not an invoice", a stable reference ID, never an invoice number; format `v1` in every file; pure builders in `engine.py` over the snapshots (no live references); buyer fields limited to what an invoice needs (name or company, billing address, VAT number or codice fiscale, SDI code or PEC), never phone, email or payment details; ORD.14 masking applies; download from the vendor order page in the shop space, each download audited | P1 | 12 | ORD.2, ORD.14, ORD.20, PAY.4, VEN.12 | A seed order's export in each of the four formats maps parties, lines, VAT category, rate and totals to the listed BT codes and the four formats carry the same values; a partial refund and an applied amendment each give a variation document that references the original version and whose totals equal the difference statement; every file carries the non-fiscal label, the reference ID, `v1` and no invoice number; the XML is refused as an invoice by an EN 16931 validator; no file contains the buyer's phone, email or payment data; a key or member without the accounting role gets the masked buyer fields of a `restricted_tax_only` order; each download is in the `AuditLog`; money matches the snapshot to the cent (`Decimal`, `ROUND_HALF_UP` per line) |
| CMP.24 | Approval of (L) legal wording: per text and language a version hash, draft author (person or agent) and counsel approval (approver name or role, date, approved hash) for gettext keys with an `(L)` context and database texts; release check and production system check refuse unapproved texts; STAGE shows a pending marker; approvals audited | P1 | 6 | I18N.7, ARC.16, SEC.4 | Changing an approved (L) text in any language makes the release check fail until a new approval matches its hash; production refuses to start with an unapproved text; STAGE shows the marker; each approval is in the audit log |
| CMP.25 | Activation gate for platform duties (coherence check 5): an `activation` purpose in `LegalFieldRequirement` seeded with the DSA article 30 trader data (name, address, telephone, email, trade register entry where registered), the article 30(1)(e) self-certification recorded as an append-only acceptance with text hash, both checked by the VEN.5 activation next to the CMP.13 gate; DAC7 data still blocks payouts only; CMP.11 keeps the checks, display on offers and EPR | P1 | 4 | VEN.5, VEN.12, CMP.13 | An EU vendor missing its telephone, its trade register entry (when registered) or the self-certification cannot be activated and gets the reason; a complete vendor is activated; missing DAC7 data does not block activation; the self-certification row stores version, language and hash |
| CMP.26 | GPSR follow-ups of the owner decisions 2026-11-09 (CMP.3): the checkout refuses a line whose product `apps.catalog.selling.sale_blockers` blocks for the delivery country and shows `{% product_destination_notice %}` (ORD.3, ORD.5); the product page includes the notice for the visitor's country (CAT.7); a Manager shop space page lists the vendor's products with the country languages their warnings miss (`vendor_warnings_language_gaps`, CORE.17); an in-app notice in the Manager platform space for the Catalogue and moderation role when a safety case is overdue; open points of the CMP.3 review: link the notice only to languages in which the product page is published, a composite foreign key `(product, vendor)` on `SafetyCase` as in the catalog, `no` vs `nb`/`nn` matching for Norway, and Northern Ireland (GPSR applies, ships as `GB`, not checked) | P1 | 6 | CMP.3, ORD.3, ORD.5, CAT.7, CORE.17 | A cart line with warnings only in German cannot be checked out to a French-only country and the checkout shows why, with a link to the German warnings; the same cart checks out to a German-speaking country; the vendor's Manager page lists the missing country languages; an overdue safety case shows a notice to a Catalogue and moderation user and not to a Finance user |
| CMP.27 | Remainder of CMP.3 article 22 duties (spec 11 CMP.3: "check Safety Gate alerts and take them into account", "suspend repeat offenders after a warning", "cooperate on recalls, including contacting buyers", "rapid recall or removal procedure"): a periodic check of published products against EU Safety Gate alerts with a staff review queue; a repeat-offender rule (a warning first, then vendor suspension, with the thresholds as platform data and every step in the `AuditLog`); a recall procedure that removes or blocks the product, lists affected orders and notifies the buyers through the transactional outbox, with the working-day deadlines tracked per notice | P2 | 12 | CMP.3, CMP.26 | A Safety Gate match opens a review item; a vendor with repeated confirmed cases gets a warning and then a suspension, each audited; a recall blocks the product, lists the affected orders and sends the buyer notices once |
| CMP.28 | Vendors in special territories (D-28, follow-up of D-26.3): Madeira and the Azores are inside the VAT area with their own rates, the Canary Islands are in Spain but outside the VAT area (IGIC; goods sent from there into the VAT area are a VAT import, so a B2C consignment of €150 or less, art. 14a(1), or a vendor counted as not established in the EU, art. 14a(2) ⚖️, would make the platform the deemed supplier, which CMP.18 rules out; the CMP.18 country guard lets such a vendor through as ES, so this gate is what stops it, and whether it refuses outright or allows manual review is open for the owner); TAX.7's seeded territories match this; vendor onboarding refuses an establishment in an out-of-VAT territory or routes it to manual review (CMP.13) | P1 | 5 | CMP.13, TAX.7, TAX.14, VEN.12 | A vendor with a Canary Islands establishment cannot be activated automatically (refused or sent to manual review); a vendor in Madeira or the Azores passes the gate and its orders are taxed with its territory rates through TAX.14's vendor territory (a vendor established in the Canaries or in a `special` territory is still refused by the tax engine with `UnresolvedTerritory`); the seeded territories show the Canaries out of the VAT area and Madeira and the Azores in |
| CMP.29 | Order retention jobs (D-29, D-30, D-31) on the ORD.2 scrub service, scheduled in the business time zone with dry-run reports and an `AuditLog` entry per run, following the `privacy_status` states: `active` to `restricted_tax_only` after the active phase (setting, default 24 months), dropping the non-fiscal fields (carrier phone, delivery notes) on entry; `restricted_tax_only` to `anonymized` from the day after `tax_retention_until`, and at once for orders never paid (draft, payment failed), with fixed placeholders and deletion of transport-proof files that hold names or signatures from the private bucket, keeping amounts, countries, dates, rates and nature codes; no job touches the fiscal fields before its period | P1 | 10 | ORD.2, CMP.4, ARC.9, ARC.27 | With a frozen clock a seed order is `active` at 23 months, `restricted_tax_only` at 25 months (setting changed in the test) with the carrier phone and delivery notes dropped, keeps the fiscal fields until 31 Dec of year 10, is still `restricted_tax_only` on that day and `anonymized` on the day after with amount, country, rate and nature code intact; a draft and a payment-failed order are anonymised at once; a transport-proof file with a name is deleted; ledger, payout and CMP.12 totals are identical before and after anonymisation; `dry_run` changes nothing and lists the orders; each run is in the `AuditLog`; the immutability trigger still refuses a direct update |
| CMP.30 | Customer account erasure (D-30; spec 02 covers only the vendor-owner flow of Q-16, so CORE has no task for it): a customer-area web flow with a POST confirm and re-authentication, a verified-email request for guests; always accepted, never refused with an error: login blocked, marketing removed, saved carts, addresses, payment methods, preferences and logs deleted, the profile anonymised, concluded orders moved to `restricted_tax_only` at once and never otherwise touched; with open orders (in shipment, return or withdrawal window, open dispute) the rest completes automatically when the last one closes and the user is told so; the confirmation email goes out before the address is removed with the article 17(3)(b) wording as a translatable template; third parties (email provider) revoked; audited | P1 | 10 | CMP.4, ORD.2, ORD.11, ORD.14, ARC.16 | A customer with two concluded orders erases: profile anonymised, cart, addresses and preferences gone, email unsubscribed, both orders `restricted_tax_only` with their amounts unchanged, confirmation email sent before the address is removed and stating the retention period; a guest erases through a verified-email request; a customer with an open order is accepted, blocked from login, and the erasure completes when the order closes; no refusal path; the audit entry holds no personal data |
| CMP.31 | Privacy-policy retention line (D-29, D-30) as a CMS-managed legal text requirement: the `LegalPage` privacy policy must contain "order, billing, shipping and VAT-validation data are kept 10 years from the close of the fiscal year…" with the legal basis and the account-erasure behaviour (orders kept restricted for the legal period), in all five languages; the period shown comes from the same setting as the CMP.29 jobs; wording approved through CMP.24 (L) | P1 | 2 | CMS.5, I18N.9, CMP.24, CMP.4 | The privacy page of a seed site renders the retention line in each language with the configured years; publishing the privacy page without the line is refused by the release check; the line text is an (L) text needing CMP.24 approval |
| CMP.33 | Data export step-up parity (follow-up of CMP.4 and CMP.30; proposal A of the #266 question, recommended and pending lane-a confirmation): the customer self-service data export (`download_data`) requires a fresh second factor when the account has one, like the account erasure of CMP.30, because the export holds all personal data; an account without a second factor keeps the password re-authentication; the check uses the same fresh-factor helper as erasure (one place, one freshness window), never a weaker path for the export; the refusal is audited without personal data | P2 | 3 | CMP.4, CMP.30, ARC.16 | A customer with a second factor who sends the password alone gets the step-up page and no export; with a fresh factor the export downloads; a customer without a second factor still exports with the password; a stale factor (past the window) is asked again; the export and erasure share one helper (test of both); the refusal writes an `AuditLog` entry without personal data |
| CMP.34 | RF19 revenue thresholds (D-46, tax adviser opinion 2026-11-15): while `current_operator().tax_regime` is RF19, the gross platform revenue of the calendar year is tracked from the ledger on a cash basis and before Stripe costs (commission, collection cost, order-handling, plan and refund fees and stamp duty recharges as collected, less reversals; the vendors' sales never count, D-46 (1)); staff (the platform owner and the Configuration and tax role) get a Manager alert and an email, once per level and year, audited: at a warning level (an operator setting, ARC.7; default **EUR 75,000**, owner decision 2026-11-16), at **EUR 85,000** (exit from the flat-rate regime from the next year: plan the RF01 `PlatformOperator` version for 1 January) and at **EUR 100,000** (immediate exit: the invoice that crosses it already carries VAT, so the owner must switch to RF01 at once with a new `PlatformOperator` version); nothing is tracked or alerted under RF01; the PR is flagged for human review (tax) | P1 | 4 | VEN.4, ARC.7, VEN.34 | Tests cover the three alert levels (EUR 75,000, EUR 85,000 and EUR 100,000, owner decision 2026-11-16; the default warning level is 75,000): revenue just below each level alerts nothing, the order that crosses a level alerts once and a later order in the same year does not alert again, and a new calendar year starts from zero; a fee not yet collected does not count and a reversal reduces the total; Stripe costs are not deducted; with the operator in RF01 nothing is alerted at any amount |
| CMP.35 | Accounting connector 2/5, public format contract (owner decision 2026-11-16, D-48; §Accounting connector): `docs/accounting/v1/` with one mapping table per document (vendor order, variation document, commission statement, plan-fee statement): MPMV field, type, required or optional, FatturaPA element path, EN 16931 BT code, notes; a JSON Schema per JSON document and an XSD for the XML; sample files in all four formats generated from seed data by a management command and committed; a vendor guide "connect your invoicing software" (download, API, webhooks, return path); versioning policy: `v1` stable, only compatible changes (new optional fields, new enum values with a changelog entry), anything else needs `v2` served next to `v1` for at least 12 months | P1 | 6 | CMP.23, CMP.2 | A CI test regenerates the sample files and fails when they differ from the committed ones; every sample validates against its schema; a contract test fails when a `v1` field is removed, renamed or changes type; every field the exporters write appears in a mapping table and every mapping row is written by an exporter; the samples contain no real names, tax ids or credential-like values |
| CMP.36 | Accounting connector 3/5, read API with incremental sync (owner decision 2026-11-16, D-48; §Accounting connector): `/api/v1/accounting/vendor-orders`, `/refunds`, `/amendments` and `/statements` (list and detail) on the CORE.7 skeleton, scope `accounting:read` on a vendor key (CORE.13), the key's vendor only; `accounting:read` and `accounting:write` join `VENDOR_GRANTABLE_SCOPES` (CORE.14) and `accounting:platform:read` stays platform-only; an append-only `AccountingChange` feed holding only IDs, versions and timestamps, never personal data, so it survives the D-29/D-30 anonymisation, written in the same transaction as each paid order, refund, applied amendment and issued statement; an opaque `changed_since` cursor over that feed that advances only past changes older than a settle window (default 5 s), so a late commit is never skipped; cursor pagination (default 100, max 500); stable public IDs per document and version; `?format=json\|csv\|tsv\|xml` returning the CMP.23 documents; the importer contract "upsert by ID and version" in the CMP.35 guide; a scope counter of its own in `API_RATE_LIMIT_SCOPES` (CORE.12); a suspended vendor's key keeps reading (D-44); one entitlement check `accounting_connector_enabled(vendor)` = `plan_allows(vendor, "accounting_connector")`, a paid module (D-48 (a), owner 2026-11-16) shared by CMP.36 to CMP.38; every read that returns unmasked buyer fields is audited per page | P1 | 12 | CORE.6, CORE.7, CORE.12, CORE.13, CORE.14, CMP.2, VEN.19, CMP.23 | A vendor key never reads another vendor's documents, by list, detail or cursor (negative tests); a key without `accounting:read` gets 403; a vendor key cannot be issued `accounting:platform:read`; the `AccountingChange` rows contain no personal data and are unchanged after a customer erasure; two transactions committing out of order are both returned by the next sync; syncing twice from the same cursor returns the same IDs and versions, and a simulated importer that upserts by ID and version ends with no duplicates; pages are complete and disjoint under concurrent writes; the rate limit answers 429 in RFC 9457 format on its own counter; a suspended vendor reads and a write scope answers 403; a vendor whose plan lacks the `accounting_connector` feature gets 403 on every accounting route and enabling it on the plan opens access without a code change, and the same check guards CMP.37 and CMP.38; unmasked reads are in the `AuditLog` |
| CMP.37 | Accounting connector 4/5, signed outgoing webhooks to vendors (owner decision 2026-11-16, D-48; §Accounting connector): `VendorWebhookEndpoint` per vendor (HTTPS only, the URL resolved and refused when it points to a private, loopback or link-local address, also at each delivery, SEC.9), events `order.paid`, `order.refunded` (refund or return), `order.amendment_applied`, `statement.ready`; the payload carries the event ID, type, time, document IDs and versions and the CMP.36 cursor, never personal data; an outbox row written in the same transaction as the event (the ARC.16 pattern) and delivered by the task queue; header `MPMV-Signature: t=<unix time>,v1=<HMAC-SHA256 over "t.body">` with a per-endpoint secret shown once and stored encrypted at rest (HMAC needs the secret back; never in the `AuditLog`, in logs or in API responses after creation), rotation with the old secret still valid for 24 hours; replay protection documented for the receiver (5-minute tolerance and the unique event ID) and a reference verifier in the CMP.35 guide; retries with exponential backoff for 24 hours, then the delivery is marked failed; after 10 consecutive failed deliveries the endpoint is disabled and the vendor owner is emailed; delivery log in the shop space (time, event, attempt, status code, duration, the first 1 KB of the answer stored and shown escaped as plain text, as untrusted data that may hold personal data, and purged after a retention period, default 30 days) with a manual redelivery; endpoint create, change, secret rotation and redelivery are owner-role actions with `dry_run` and `AuditLog` | P1 | 14 | ARC.16, CMP.2, CMP.36, CORE.17, ORD.20, PAY.4 | An event becomes a delivery only if its transaction commits; a test receiver verifies the signature, and a body changed by one byte, a timestamp older than 5 minutes or a repeated event ID is refused by the reference verifier; a URL resolving to a private or loopback address is refused at registration and at delivery; a receiver failing with 500 gets retries with growing delays and the 10th consecutive failure disables the endpoint and emails the owner; after a rotation both secrets verify for 24 hours, then only the new one; no payload contains a name, address, email, phone or tax id; a vendor never sees another vendor's endpoints or deliveries (negative test); every endpoint change is in the `AuditLog`; the secret appears neither in the `AuditLog` nor in the logs nor in any API response after creation; a stored delivery answer is rendered escaped and removed after the retention period; no webhook is delivered for a vendor whose plan lacks the module (events queued meanwhile are not sent), and enabling it on the plan starts deliveries without code changes |
| CMP.38 | Accounting connector 5/5, return path for the vendor's invoice reference (owner decision 2026-11-16, D-48; §Accounting connector): `VendorInvoiceReference` (vendor order and version, kind invoice, credit note or debit note, number, date, optional total, source `api` or `manager`, actor), append-only with an explicit correction that supersedes an entry; `POST /api/v1/accounting/vendor-orders/{id}/invoice-references` with scope `accounting:write`, idempotent on (vendor order, kind, number) and on `Idempotency-Key`, `?dry_run=true`, RFC 9457 errors; the same in a Manager form on the vendor order page for members with `VendorAction.ORDERS` or the accounting role; the first invoice reference sets ORD.20's `invoice_issued_at`; the references appear in the ORD.15 evidence pack and in the CMP.36 documents; a reconciliation view and export: paid order versions without a reference after N days (default 15), references whose total differs from the version total, variation documents without a credit or debit note; reference only: no invoice file, no SDI check, no DAC7 effect and no e-archiving duty (tax adviser opinion 2026-11-17, D-48 (b)); the number, date and kind are stored with the order-version snapshot under the 10-year tax retention of the order (D-29) and survive the personal-data scrub; the module's terms (CMP.24 wording) say that the sync of the vendor's document references serves administrative reconciliation only and does not replace the vendor's own legal duty to keep its invoices | P1 | 8 | CMP.36, ORD.15, ORD.20, CORE.17 | Posting the same reference twice creates one entry; a dry-run writes nothing and returns the change; a correction supersedes the entry and both stay in the history; a vendor key cannot attach a reference to another vendor's order (negative test) and a suspended vendor's key gets 403; the first reference sets `invoice_issued_at` and the amendment screen shows the ORD.20 warning; the evidence pack lists the references; the reconciliation view lists a paid seed order without a reference and one whose total differs; every create and correction is in the `AuditLog`; a vendor whose plan lacks the module gets 403 on the invoice-reference route and form; a reference keeps its number, date and kind after the order's customer data are erased, until the order's tax retention ends; the module's terms page shows the reconciliation-only sentence |
| CMP.39 | Accounting connector, platform side (owner decision 2026-11-16, D-48; §Accounting connector): the commission statements (CMP.2) and the plan-fee statements (VEN.19) in the CMP.23 formats (CSV, TSV, JSON, UBL-like XML labelled not an invoice) with the CMP.35 mappings; read through `/api/v1/accounting/platform/statements` with the CMP.36 cursor on a platform key (no vendor) with scope `accounting:platform:read`, issued only by the platform owner; a monthly bundle per period (one archive with every vendor's statements and a summary) for the operator's accountant, ready by the 5th of the following month so the CMP.2 summary invoices can be issued by the 15th; downloads and key issuance audited | P2 | 8 | CMP.2, VEN.19, CMP.35, CMP.36 | A seed period's bundle holds one statement per vendor in the four formats and its totals match the ledger and the CMP.2 statements to the cent; a plan-fee statement maps to the same fields as the CMP.2 commission lines; a vendor key gets 403 on the platform routes and a platform key without the scope gets 403; the cursor returns a statement corrected after issue as a new version; every file carries the non-fiscal label and no invoice number; downloads are in the `AuditLog` |
| CMP.40 | Placeholder publish guard for terms versions (lane-a 2026-11-17, after the "[x]" cited in vendor clause (l), D-47; spec 11 §CMP.24): a vendor contract version (VEN.13) or a customer-terms version cannot be published or approved (CMP.24) while any of its language texts contains an unresolved placeholder; the patterns are a configurable list (default `[x]`, `[X]`, `[Nome Piattaforma]`, `[ID]`), the VEN.13 merge-field syntax is ignored, and the refusal names the text, the language and each match | P1 | 3 | VEN.13, CMP.24 | Publishing a vendor-terms or customer-terms version whose text in any language contains "[x]", "[X]", "[Nome Piattaforma]" or "[ID]" is refused with the text, language and match named, and a test pins it; a pattern added to the configured list is refused the same way; a version with only merge fields and no placeholder publishes; the CMP.5 clause (l) text cites "(m)" and passes |
| CMP.41 | Trader contact in the withdrawal information (owner decision 2026-11-19, German model withdrawal information, Art. 246a EGBGB Anlage 1 Gestaltungshinweis 2, model form Anlage 2; follow-up of CMP.6 and of the I18N model-text PR #832 point 3): each seller is a separate contract, so the withdrawal pages, the checkout legal recap (ORD.17) and the order confirmation page and per-seller confirmation email (the durable medium the withdrawal text points to) give per seller the trader name, the geographic address (registered office), the telephone and the email, from one pure helper; a phone number is required for every seller at onboarding (owner decision 2026-11-22, superseding the optional phone of 2026-11-19), so the withdrawal information always shows one and no number is ever invented | P1 | 3 | CMP.6, ORD.17 | Integration tests: the withdrawal acknowledgement page, the legal step, the confirmation page and the confirmation email show the address, phone and email per seller; a seller without a phone shows no phone line and keeps the address and email; the new strings are translated into it, de, fr and es |
| CMP.42 | Vendor data processing annex for the vendor-chosen AI provider (counsel 2026-11-30, ING.14): an art. 28 GDPR annex to the vendor terms in which the platform is the vendor's processor only for routing enrichment calls to the provider the vendor chose and for keeping its key encrypted, while for everything else platform and vendor stay independent controllers; it states subject matter, duration, data (product data and, for EVT.18 translation drafts, the vendor's event texts; personal data only as point (n).3 allows), instructions with the duty to warn of an unlawful one (art. 28(3) last subparagraph), confidentiality, art. 32 security, the platform's own hosting as its sub-processor under a general authorisation with notice, assistance, breach notice (art. 33(2)), deletion of the key at the end, and audits; the vendor-chosen provider is never the platform's sub-processor; counsel approved both the Italian wording of vendor-terms clause (n) and of this annex on 2026-11-30 (the CMP.24 approval records are per language and separate: IT approved; EN, DE, FR and ES pending translator review; general authorisation compliant with art. 28(2); the text archive stays for the contract term as part of the catalogue service; the annex is a legal duty with no onerous clause, so it needs no second signature and acceptance of clause (n) is enough); counsel approved the same day, Italian only, the extension of clause (n) and the annex to the vendor's event texts (EVT.18), which enters the first published version; the text is versioned per language with a CMP.24 approval record and accepted together with clause (n) (ING.14) | P2 | 2 | CMP.24 | The vendor terms version carrying clause (n) links the annex in the five languages, each with its CMP.24 approval record; the ING.14 acceptance screen shows the annex and the stored acceptance records the annex version; no annex text contains a placeholder |
| CMP.43 | Checkout block for imports of €150 or less (owner decision D-60, 2026-12-07; split from CMP.18; stays deferred while every vendor is established in the EU VAT area and dispatches from inside it): once CMP.17 stores the ship-from location, a package dispatched from outside the EU VAT area (a non-EU country, or a TAX.7 territory outside the VAT area such as the Canary Islands, matched on the ship-from country and postcode) in a consignment of €150 or less (the import and IOSS case, VAT directive art. 14a(1) ⚖️) is blocked at checkout with a message, using the ORD.43 block codes; until then the DISPATCH obligation of CMP.10 covers it | P2 | 3 | CMP.17, CMP.18, ORD.43, TAX.7 | A €100 package shipped from RS to IT is blocked at checkout with a message and the other vendors' packages are unchanged; a €100 package shipped from a Canary Islands postcode (ES 35xxx) to IT is blocked the same way; a €200 package from RS is not blocked by this rule; a package dispatched from inside the EU VAT area (mainland ES, Madeira) is never blocked |
