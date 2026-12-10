# 05 — Tax engine (VAT)

## 5.1 How it works today

Plugin `legacy-vendor-tax-override` (~2,100 lines) on top of the WooCommerce tax classes and the
WPFactory EU VAT plugin (VIES validation).

| PHP class | Role |
|---|---|
| `LEGACY_VTO_Tax_Handler` | Filters the tax class of each product (`override_product_tax_class`) and rewrites the VAT of shipping rates (`override_shipping_tax_for_package`, priority 300) |
| `LEGACY_VTO_Vendor_Settings` | Single read/write point for the vendor's tax meta; history (30 entries), review with email to the admin, regime suggestion, computation of EU distance sales for the €10,000 threshold |
| `LEGACY_VTO_WCFM_Integration` | Tax fields in the WCFM vendor form |
| `LEGACY_VTO_Admin` | "VAT Regime" column and filter, pending-review notice |
| `LEGACY_VTO_Country_Helpers` | Per-country help texts only (IT flat-rate regime (forfettario), §19 UStG, art. 293 B CGI…) |

Vendor meta: `_legacy_vendor_tax_exempt`, `_legacy_vendor_vat_regime` (`oss` | `domestic_only`),
`_legacy_vendor_tax_rate`, `_legacy_vendor_tax_label`, `_legacy_vendor_oss_since`, `_legacy_vendor_tax_history`,
`_legacy_vendor_tax_review`.

LIVE state: the vendors cover the `domestic_only`, `oss` and exempt (art. 74 c.1 lett. c DPR 633/72) regimes;
one does not have a tax profile yet.

**Fundamental weakness:** the plugin does not apply rates, it **picks a tax class** (`zero-rate`,
`reduced-rate`, standard, `iva-fissa-domestica`) and lets WooCommerce look up the amount in its own
table. As a result, export, reverse charge and publishing are indistinguishable (all `zero-rate`), there is a
silent fallback to an empty `reduced-rate`, and VAT on shipping is missing when the calculator creates
rates without taxes.

### Current decision tree (goods)

1. Exempt vendor → 0% (covers forfettario vendors and art. 74 publishing).
2. Billing country outside the EU → 0% (export).
3. B2B with a VIES-validated VAT number and a country different from the vendor's → 0% (reverse charge).
4. EU B2C with a `domestic_only` vendor → Italian 22% for any EU country.
5. EU B2C with an OSS vendor and a different country → standard rate of the destination country.
6. Otherwise the vendor's rate or the product's original class.

Shipping: same logic at package level; with mixed goods the shipping VAT is split
in proportion to the taxable amount per rate; the carrier flag `force_vat` always applies the VAT of the
vendor's country.

## 5.2 How it will work

### Models

```python
class TaxRate(Model):                          # rate table with validity periods
    country; territory (null, e.g. "ES-CN", "IT-LIVIGNO")
    category = CharField(choices=["standard", "reduced", "super_reduced", "zero", "books"])
    rate = DecimalField(7,4)                   # percentage, 4 decimals: 25.5 → 25.5000
    valid_from; valid_to; source ("ec_tedb", "manual")

class Territory(Model):                        # territories with a special VAT status
    code; country; postcode_patterns
    vat_status ("outside_vat_area", "own_rates", "special")  # "special": an explicit engine
    # rule decides (e.g. XI, D-02). Canary Islands, Ceuta/Melilla, Livigno, Campione, Åland,
    # Mount Athos, Büsingen, Heligoland…

class VendorTaxProfile(Model):                 # versioned: new row on every approved change
    vendor; regime = CharField(choices=["oss", "domestic_only", "exempt"])
    exempt_reason = CharField(choices=["art74_publishing", "flat_rate_forfettario", "other"], null=True)
    legal_note (translated)                    # e.g. bilingual art. 74 wording
    oss_registered_since; valid_from; valid_to; approved_by; requested_by
    # Consistent with Vendor.fiscal_regime (VEN.12), never duplicating it: RF19 (forfettario)
    # if and only if exempt with reason flat_rate_forfettario. RF20 (cross-border franchise,
    # VEN.18) takes any regime but that one, and the consistency check flags every RF20 profile
    # for a manual review until the tax advisor gives its VAT mapping.

class VatValidation(Model):                    # cache of VIES results, append-only
    vat_number (without prefix); country (ISO, GR not EL; or XI, TAX.19)
    result ("valid", "invalid", "unavailable")
    name; address; checked_at; request_id      # VIES answers only, no staff-recorded rows
```

Rates and vendor tax profiles are versioned like `PlatformOperator`: an exclusion constraint
forbids overlapping periods of the same key, and a change is a new row through an audited
service that closes the current one (TAX.1).

Owner decisions of 2026-11-08:

- **Staff-added profiles (MQ-1).** Staff keep the direct path that gives a vendor a tax profile
  from the admin, for example for a migrated vendor. It runs the same checks as approving a
  vendor's TAX.2 request (reviewer rules, consistency with the declared fiscal regime, the
  exemption country below), and the MFA step-up of the staff member at the moment of the change
  is recorded with the audit entry.
- **Exemption reasons belong to a country (MQ-3).** Every exemption reason is tied to the country
  whose law defines it, and a profile may use it only when that country is the country of the
  vendor's VAT registration. `art74_publishing` and `flat_rate_forfettario` are Italian reasons,
  so only vendors with an Italian VAT number can use them; a reason added later for an Austrian
  law would be for Austrian VAT numbers only. The generic `other` reason carries the country of
  the law its legal note cites (TAX.13).

Owner decision of 2026-11-09:

- **Existing `other` profiles (MQ-15).** No migration guesses the law country of a profile that
  already uses the `other` reason: staff read its legal note and enter the country. Until they
  do, the profile is incomplete and stays in the nightly inconsistency report and in the tax
  admin list (TAX.13).

### Engine contract

```python
@dataclass(frozen=True)
class TaxContext:
    on: date
    vendor_country: str
    vendor_profile: VendorTaxProfileSnapshot
    platform: PlatformOperatorSnapshot
    destination_country: str
    destination_postcode: str | None          # for special territories
    customer: Literal["b2c"] | B2BValidated   # B2BValidated(vat_country, vat_number, checked_at)
    rates: RateTable
    vendor_territory: str | None              # TAX.14: territory code of the vendor's establishment

@dataclass(frozen=True)
class TaxDecision:
    rate: Decimal                             # effective percentage, never a "class"
    reason: Literal["standard_destination", "domestic_vendor_country", "export",
                    "reverse_charge", "art74_publishing", "flat_rate_vendor", "exempt_other",
                    "outside_vat_territory"]
    nature_code: str | None                   # N1-N7 e-invoice nature, None when VAT is charged
    country_of_taxation: str | None
    legal_note_key: str | None                # text on the order document

def resolve_goods_tax(ctx: TaxContext, category: FiscalCategory) -> TaxDecision
def resolve_shipping_tax(ctx: TaxContext, goods: list[tuple[Decimal, TaxDecision]]) -> list[TaxPortion]
    """Splits the vendor's shipping in proportion to the taxable amount per rate of the goods."""
def distance_sales_eu(vendor, year) -> Decimal  # from the ledger, net of refunds, by vendor FK
def suggest_regime(vendor, year) -> Suggestion  # €10,000 threshold (from PlatformOperator, not a constant)
```

### New decision tree (goods)

```mermaid
flowchart TD
  A[Cart line] --> B{Exempt vendor?}
  B -- yes --> B1[0% · reason = art74_publishing / flat_rate_vendor · legal note]
  B -- no --> C{Destination outside the EU<br/>or territory outside the VAT area?}
  C -- yes --> C1[0% · export / outside_vat_territory]
  C -- no --> D{VIES-validated B2B<br/>and country ≠ vendor?}
  D -- yes --> D1[0% · reverse_charge · art. 196 note]
  D -- no --> E{Destination = vendor country<br/>or domestic_only regime?}
  E -- yes --> E1[vendor country rate by category]
  E -- no --> F[OSS: destination country rate by category]
```

The tree has no deemed-supplier branch: every vendor is established in the EU VAT area and ships
from inside it (D-21, [11](11-compliance.md) CMP.13, CMP.28). UK consumer consignments of £135 or
less never reach the tax engine, because checkout turns them into vendor requests (CMP.14). The
deemed-supplier rule (VAT directive art. 14a) applies only to sales by sellers not established in
the EU or to goods imported from outside the EU VAT area ⚖️, so while every vendor is established
in an EU country, outside any territory excluded from the VAT area, and dispatches from inside the
VAT area, the platform is never the supplier and the engine has no `deemed_supplier` outcome
(owner decision 2026-12-07, CMP.18, D-60). A vendor in the Canary Islands (Spain, outside the VAT
area) is kept out by CMP.28, not by the CMP.18 country guard. Admitting non-EU vendors or imported
low-value goods needs a new owner decision first.

Intended differences from today:

- The rate is a **number** with a `reason`: the vendor's OSS data export (TAX.10), non-fiscal documents and legal wordings are generated without ambiguity (the platform issues no invoices and files no VAT return, see [00](00-vision-and-review.md); each vendor files its own OSS return).
- The product's **fiscal category** (`standard`, `reduced`, `books`) selects the rate per country;
  no "below 15% = reduced" mapping.
- **Special territories** handled by postcode; Northern Ireland (`XI`) follows EU goods rules (D-02,
  decided: adviser opinion 2026-11-11; owner, 2026-11-11). A delivery to GB whose normalised postcode matches `^BT[0-9]`
  is jurisdiction `XI`. B2C is an EU distance sale counted in the vendor's EUR 10,000 EU threshold;
  above it (or by the vendor's option; vendor regime `oss`) the UK rate applies, reported through the vendor's EU OSS
  under code `XI`, with no UK registration. B2B with a VIES-valid `XI` number is an intra-EU exempt
  supply (`N3.2`, Intrastat `XI`) with proof of delivery kept; a GB-only number is B2C (TAX.18).
- **Outside-VAT-territory dataset** (TAX.7, needs human review): each territory is matched by an ISO-code form and by a French postcode form, because a buyer may supply either. Legal basis: Directive 2006/112/EC art. 6 (territories excluded from the Union VAT territory).
  - Saint-Martin: ISO `MF`; French postcode `97150`. The French part is an outermost region excluded from the VAT territory.
  - Saint-Barthélemy: ISO `BL`; French postcode `97133`. An overseas country and territory outside the EU since 2012.
  - Both resolve to 0% with reason `outside_vat_territory` (case T15).
- Country basis (D-01, decided by the owner on 2026-11-10): **delivery country** for B2C goods
  (VAT Directive art. 33, OSS since 2021). The billing country only validates B2B data: a
  validated business receiving goods in the vendor's country pays the vendor country's VAT. The
  basis is the named constant `GOODS_COUNTRY_BASIS` in the tax engine.
- Fail closed until built: a sale to a `special` territory raises a blocking error.
- Vendor territory (TAX.14, D-26.3): the context carries the code of the territory the vendor is
  established in, read from its registered office's postcode against the territory table (the
  same match as a delivery address; with no table row there is no territory). A vendor in a
  territory with rates of its own (Madeira, the Azores) charges that territory's rate wherever the
  tree applies the vendor country's rate: at home (mainland and other territories of its country
  included), as a `domestic_only` vendor abroad, for a business with a number of its own country
  (D-26.1) and in Northern Ireland. OSS, reverse charge, export and outside-VAT destinations are
  unchanged. A missing territory rate is a blocking error, never the mainland rate (T6). A vendor
  established outside the VAT area, in a `special` territory or in a territory unknown to the
  table still raises `UnresolvedTerritory` (CMP.28 refuses or reviews such vendors).
  - Place of supply (confirmed by the tax adviser, 2026-12-08): a sale within Portugal from a
    Madeira vendor is a domestic Portuguese supply taxed where the transport begins, so mainland
    and Azores consumers pay the Madeira rate. A `domestic_only` vendor under the EUR 10,000
    threshold stays taxable in the Member State of departure (Directive 2006/112/EC art. 59c):
    a Madeira vendor charges the Madeira rate to an Italian consumer, and an Italian vendor
    charges Italian VAT to a Madeira or Azores consumer (origin principle; the destination
    territory's rate never applies). An Italian vendor under OSS charges the Madeira rate to a
    Madeira consumer (destination principle, declared through the OSS under Portugal).
  - Symmetric case (owner decision, 2026-12-08, on the same principle: a domestic Portuguese
    supply with transport is taxed at the rate of the place where the goods are when transport
    starts, art. 32): a mainland Portuguese vendor charges the mainland rate to a consumer in
    Madeira or the Azores, never the territory's rate. Wherever the tree applies the vendor's
    rate, the delivery territory's rate never applies; only OSS uses a destination territory's
    own rate.
  - Known approximation: the territory that counts is where the goods physically leave (art. 32),
    not the registered office, and the EUR 10,000 threshold applies only to a vendor established
    in one Member State that ships from it. Until a ship-from location exists (CMP.17), the
    registered office's postcode is the proxy for the departure territory; a vendor whose goods
    leave from elsewhere is mis-taxed by this proxy.
  - Canary Islands vendors stay refused (fail closed): a B2C sale from there is an import into the
    EU VAT area, and for consignments up to EUR 150 sold through the platform the platform may be
    the deemed supplier (art. 14a(1)). The engine has no IOSS or deemed-supplier handling yet
    (CMP.18), so it never taxes such a sale.
- The carrier `force_vat` flag goes away (D-03, decided: adviser opinion 2026-11-11): shipping charged by the vendor
  always follows the goods' VAT treatment, and no "force VAT" or other treatment option is offered
  (TAX.17). The pro-rata split across rates, with the rounding cent on the largest base, is final.
- TAX.4 (D-03, confirmed by the adviser opinion 2026-11-11): `resolve_shipping_tax(ctx, goods, shipping)` makes shipping follow the goods, split by net goods amount per distinct decision, remainder on the largest share; the portions carry the goods' reason, legal note and nature code. A `tax_treatment` other than `follows_goods` raises `UnsupportedShippingTreatment`; TAX.17 removes the other values and the error. The input is a `ShippingChargeLike` protocol (`net`, `tax_treatment`) that SHP.3's rate satisfies; ORD.3 `build_checkout` wires it.
- VIES fails closed: VIES unavailable, invalid number or prefix different from the country →
  VAT applied; result saved in `VatValidation` and in the order snapshot.
- B2B in the same country as the vendor (including IT→IT) → VAT of the vendor's country.
- D-26 (owner, 2026-11-10): a business with a valid number of the **vendor's own country**
  receiving goods in another member state is charged vendor-country VAT (departure is the place of
  supply, art. 32; no intra-community exemption without a number of another member state, art. 138;
  confirmed by the advisor, D-28). A foreign EU number with delivery in the vendor's country is a domestic sale
  (vendor-country VAT, no reverse charge). The wording of an `other` exemption is the profile's
  translated `legal_note`, which must not be empty.
- D-28 (owner, 2026-11-10): the decision carries an exemption-nature code (Italian e-invoice
  `Natura`): `N3.2` for intra-EU B2B supplies (art. 138, IT art. 41 D.L. 331/93), and the other zero
  reasons map as in [tax-nature-codes](../dev/tax-nature-codes.md). `exempt_other` takes a
  structured nature (N1 to N7) plus the legal note; Italian vendors need both.
- Rates are updated from an official source (the Commission's TEDB) with staff review and validity
  periods; past orders keep the rates in their snapshot.

### Triangulation and declaration of intent (TAX.15, TAX.16, owner decision D-28, needs human review)

**Triangulation, art. 58 c.1 D.L. 331/93 (TAX.15).** Italian vendors only, never any other
country, where the first leg is a domestic taxable supply. The case is a vendor IT1 selling to
an Italian buyer IT2 who has the goods shipped directly to a consignee in another member state. It
applies only when the transport is **by or on behalf of IT1, or by platform logistics**. Pickup by
IT2, or a carrier that takes free orders from IT2, means Italian VAT. Checkout collects a tracked
declaration from IT2: the final consignee's name, the delivery address in the other member state,
a VIES-valid VAT number of the consignee, and an explicit request that IT1 ships there directly.
The decision carries nature code `N3.2` and IT1 keeps the proof of the direct transport (ORD.13).

**Declaration of intent, Italy (TAX.16).** Art. 8 c.1 lett. c D.P.R. 633/72, nature code `N3.5`.
The buyer (a habitual exporter) holds a status on the buyer side; checkout captures the
**telematic protocol number** of the buyer's declaration. Available to Italian vendors only.

**VIES validation log (TAX.5, D-28).** The log kept with the order holds date, time and the
consultation number (`requestIdentifier`), which VIES returns only when the requester's own VAT
number is sent, so the vendor's number is sent as requester. Fail closed stays.

## 5.3 Mandatory regression cases (from the audits)

| # | Case | Expected |
|---|---|---|
| T1 | B2B DE with valid VAT number, IT OSS vendor | 0% reverse charge, goods and shipping |
| T2 | VAT number `INVALID12345`, VIES down, different prefix | DE VAT 19% |
| T3 | B2B IT with valid VAT number, IT vendor | 22% |
| T4 | Exempt vendor with a leftover 22% rate | 0%, the exemption wins |
| T5 | Updated OSS rates (EE 24, FI 25.5, GR 24, LU 17, RO 21, SK 23) | read from the table with validity periods |
| T6 | Reduced category with no rate for the country | blocking configuration error, never a silent 0% |
| T7 | `domestic_only` B2C to DE/FR | 22% on goods and shipping |
| T8 | OSS vendor, B2C same country: shipping | VAT present (orders #10835, #11770) |
| T9 | Tests start from untaxed rates | the shipping calculator never produces VAT on its own |
| T10 | Mixed cart with an exempt vendor | exempt vendor's shipping 0%, others under their own regime |
| T11 | Package with 22% and 10% goods | shipping VAT split by taxable amount |
| T12 | Exempt B2B customer with a `domestic_only` vendor | no Italian VAT on shipping |
| T13 | Mixed EU quote with an exempt vendor | shipping quoted by the exempt vendor at 0% |
| T14 | Export outside the EU | 0% goods and shipping, export note |
| T15 | Canary Islands / Livigno / Åland | 0% outside_vat_territory |
| T16 | €10,000 threshold: distance sales with refunds | refunds subtracted, vendor from FK not from author |
| T17 | Order recalculation from the back office | uses the snapshot, not the current rules |
| T18 | Missing customer country | checkout blocked while missing, no silent default |

## 5.4 Tasks

| ID | Micro-task | Pri | Hours | Depends on | Done when |
|---|---|---|---|---|---|
| TAX.1 | TaxRate, Territory, versioned VendorTaxProfile, VatValidation models | P1 | 8 | ARC.7, VEN.1 | Migrations + admin |
| TAX.2 | Regime change workflow (vendor request → staff approval), history; a requested start date may be in the past (owner decision Q-77, 2026-11-13): the request is accepted, the reviewing staff member sees a warning listing the orders already placed since that date, which keep the old regime in their snapshot, and approves or rejects knowingly; the decision is audited | P1 | 6 | TAX.1 | Parity with VTO review; orders placed before a back-dated regime change keep their old regime in the snapshot, and the reviewer sees them listed |
| TAX.3 | `resolve_goods_tax` pure function + T1–T18 case table as parametrized tests | P1 | 12 | TAX.1 | 100% of cases green (T15 included: territories outside the VAT territory resolve to 0% with reason `outside_vat_territory`, using `is_outside_vat_territory` from TAX.7), 100% module coverage |
| TAX.4 | `resolve_shipping_tax` with proportional split | P1 | 6 | TAX.3 | T8–T13 green |
| TAX.5 | VIES client with cache, timeout, fail-closed | P1 | 6 | TAX.1 | Test with simulated VIES down |
| TAX.6 | Rate import from official source + staff review + validity periods; a new rate takes effect at midnight in the time zone of the rate's country, not the operator's (owner decision Q-51, 2026-11-13): staff enter only the date, and the engine converts it with the country's zone (for example Portugal one hour after Italy) | P2 | 8 | TAX.1 | Simulated update without touching past orders; a rate starting on 1 January in a country one hour behind Italy is not applied to an order placed at 00:30 Italian time |
| TAX.7 | Special territories by postcode (initial dataset) | P1 | 4 | TAX.1, TAX.11 | T15 green |
| TAX.8 | `distance_sales_eu` + `suggest_regime` from the ledger | P2 | 6 | VEN.4 | T16 green |
| TAX.9 | Cart tax simulator in admin and API (`/tax/simulate`) | P2 | 6 | TAX.4, SHP.4 | Staff simulate a mixed cart |
| TAX.10 | Vendor OSS data export (owner decision 2026-12-07: the platform is not the seller and files no VAT return; this replaces the platform's quarterly OSS report): per vendor and calendar quarter, the vendor's own B2C sales taxed in another member state (OSS regime), per destination country and rate, with the taxable amount and VAT of goods and shipping read from the order snapshots, refunds and amendments in the quarter they are made; CSV the vendor downloads from its shop space and staff can download for support, labelled "Documento non fiscale / Non-fiscal document"; the vendor files its own OSS return with it, the platform sends nothing to any tax authority and keeps no VAT books of the vendor's sales (the art. 242a records of CMP.12 are a separate record-keeping duty) | P2 | 5 | ORD.4 | A seed vendor's quarter export lists each destination country and rate with amounts equal to the order snapshots to the cent; a refund in the next quarter shows in that quarter; another vendor's orders and domestic sales are absent; the file carries the non-fiscal label; no platform-wide OSS report exists |
| TAX.11 | Shared postcode grammar for tax territories (coherence check 5): `Territory.postcode_patterns` validated and matched with `apps.core.postcodes` (SHP.12), data migration from the `a-b` range form to `a..b`, the tax-only pattern code removed | P1 | 2 | TAX.1, SHP.12 | A `22100-22199` pattern is refused with the `..` hint; stored rows are migrated; `9000..9999` is accepted and matches; Portuguese and Polish postcodes with a dash match as exact postcodes |
| TAX.12 | Consumer price display, go-live gate (Directive 98/6/EC, national consumer codes): B2C prices on cards, product pages, cart and feeds include VAT. The gross amount is what checkout will charge, through the TAX.3 tax engine with the vendor's regime: the destination country's rate for an OSS vendor, the vendor's country's rate for a domestic-only vendor, no VAT for an exempt vendor (owner decision 2026-11-16, "the real price": never a rate the vendor will not charge); shipping options and the checkout totals show VAT included too (Directive 2011/83 art. 6(1)(e)); the catalog's `book_art74` category is the engine's `books`; before the buyer picks a country, an estimated country is used (on a product page whose URL carries `?country=XX`, that country comes first for that page view only, SEO.22; the delivery country the buyer gave, else a geolocation header when one exists, else the active language's default country, else the operator's country) and every consumer price carries the note "Indicative price. Final amount at checkout." (owner wording, 2026-11-16, in the five languages). A net price (owner decision 2026-11-16) shows only to business buyers who opt in **and** have a verified VAT number (VIES for EU numbers, the equivalent check for other countries, TAX.5); everyone else, including a business buyer without a verified number, always sees VAT-inclusive prices. The catalog stays free of tax imports: a tax-side adapter or template tag supplies the gross amount. The owner confirmed the destination rate, the estimated country and the business opt-in on 2026-11-08 (MQ-12); the owner decided on 2026-11-21 to keep the language-country price estimate, so nothing changes here | P1 | 6 | TAX.3, TAX.5, CAT.8 | Regression tests for IT, DE and FR consumers (destination rate, the owner's note); a business buyer's net view after opt-in with a verified VAT number, and a buyer with an unverified, failed or missing number still sees VAT-inclusive prices (owner decision 2026-11-16); `on_request` products never priced; ROUND_HALF_UP per line; the catalog app has no tax import |
| TAX.22 | Business net view requires a verified VAT number (owner decision 2026-11-16; code change on top of the delivered TAX.12): `set_business_net_view` (`apps/tax/prices.py`) refuses to enable the net view unless the buyer has a stored VAT number with a valid TAX.5 (VIES for EU numbers) result; the opt-in is a switch in the customer account Preferences (ORD.11) and in the business details (ORD.25); the view is switched off again when the number stops being valid (a failed re-check, a number removed or changed); unverified, failed, missing and VIES-down numbers keep VAT-inclusive prices (fail closed); the existing test that enables the net view without a number is rewritten | P1 | 2 | TAX.12, TAX.5, ORD.25 | Integration tests: a buyer with a valid stored number can enable the net view and sees net prices; an unverified, a failed, a missing and a VIES-down number are each refused and keep VAT-inclusive prices; a number that later fails its re-check turns the net view off; the opt-in switch appears in the Preferences and in the business details |
| TAX.13 | Exemption reasons per country (owner decision MQ-3): each exemption reason declares the country of the law that defines it (IT for `art74_publishing` and `flat_rate_forfettario`; `other` stores the country of the law cited in its legal note), and the profile consistency check refuses a reason whose country differs from the country of the vendor's VAT registration, on the staff direct path and on TAX.2 approval alike; the check also runs on a VAT number change; staff enter the law country of existing `other` profiles by hand (MQ-15) | P1 | 3 | TAX.2, VEN.12 | An Italian vendor saves `art74_publishing`; a German vendor is refused `art74_publishing` and `flat_rate_forfettario`; a staff-added profile and an approved request give the same refusal; changing an exempt Italian vendor's VAT number to another country is reported; `other` without a country is refused; no data migration fills the country of an existing `other` profile, and such a profile stays in the inconsistency report until staff enter the country (owner decision MQ-15) |
| TAX.14 | Vendor territory in `TaxContext` (follow-up of TAX.3, D-26.3): the context carries the code of the territory the vendor is established in, read from its registered office's postcode against the territory table, so a vendor in a territory with rates of its own (Madeira, the Azores) charges that territory's rate wherever the tree applies the vendor country's rate (at home, as a `domestic_only` vendor abroad, D-26.1, Northern Ireland); a mainland Portuguese vendor delivering into Madeira or the Azores charges the mainland rate (place where transport starts, art. 32, owner decision 2026-12-08); a `domestic_only` vendor delivering into another country's own-rates territory charges its own rate (origin principle, art. 59c), under OSS that territory's rate; OSS, reverse charge, export and outside-VAT destinations are unchanged. The registered office's postcode is a known approximation of the departure territory (art. 32) until CMP.17's ship-from location exists. A vendor established outside the VAT area (the Canaries: import and deemed supplier, art. 14a(1), not handled yet), in a `special` territory or in a territory unknown to the table is still refused with `UnresolvedTerritory` (CMP.28 refuses or reviews it at onboarding) | P2 | 3 | TAX.3 | A vendor established in Madeira selling to mainland Portugal or the Azores gets the Madeira rate, to an Italian consumer under OSS the Italian rate and as a `domestic_only` vendor the Madeira rate; a mainland Portuguese vendor selling to a consumer in Madeira or the Azores charges the mainland rate (`OSS` and `domestic_only`); an Italian `domestic_only` vendor selling to a Madeira consumer charges Italian VAT and under OSS the Madeira rate (tests with distinct Madeira, Azores, mainland and Italian rates); the spec prose records the registered-office proxy as a known approximation; TAX.3's refusal is gone for it; a missing territory rate blocks and never falls back to the mainland rate (T6); a Canary Islands vendor is still refused with `UnresolvedTerritory`; the vendor territory comes from the territory table, not from a postcode guess |
| TAX.15 | Triangulation, art. 58 c.1 D.L. 331/93 (owner decision D-28): Italian vendors only; only when transport is by or on behalf of the vendor or by platform logistics; checkout collects a tracked declaration from the buyer (final consignee name, delivery address in the other member state, VIES-valid VAT number, explicit request for direct shipping); nature code `N3.2`; the vendor keeps proof of the direct transport (ORD.13) | P1 | 10 | TAX.3, TAX.5, ORD.5, ORD.13 | A non-Italian vendor never gets the triangulation outcome; buyer pickup or a carrier taking free orders from the buyer gives Italian VAT; a complete declaration with a VIES-valid consignee number gives 0% with `N3.2`; an invalid VAT number or a missing direct-shipping request gives Italian VAT; the declaration is stored with the order |
| TAX.16 | Declaration of intent, Italy (owner decision D-28, art. 8 c.1 lett. c D.P.R. 633/72): buyer-side status, checkout captures the telematic protocol number of the buyer's declaration; nature code `N3.5`; Italian vendors only | P2 | 6 | TAX.3, ORD.5 | An Italian vendor order with a protocol number gets 0% with `N3.5` and stores the number in the snapshot; a missing number gives Italian VAT; a non-Italian vendor never gets it |
| TAX.17 | Shipping VAT always follows the goods (D-03, decided: adviser opinion 2026-11-11; follow-up of TAX.4 and SHP.12): `ShippingMethod.tax_treatment` keeps only `follows_goods`; the `standard_rate` and `exempt` values and any "force VAT" carrier option are removed, with a data migration that sets every stored method to `follows_goods` and reports the rows it changed; `UnsupportedShippingTreatment` and its branch in `resolve_shipping_tax` go; the shipping configuration import (spec 06) refuses any other value; the pro-rata split by net goods amount, rounding cent on the largest base, is final; the PR is flagged for human review (tax code) | P1 | 3 | TAX.4, SHP.12 | No model choice, Manager form or import accepts a treatment other than following the goods (tests); the data migration turns a seeded `standard_rate` method into `follows_goods` and lists it in its report; an import row with `exempt` is refused with a clear message; T8–T13 stay green; `UnsupportedShippingTreatment` no longer exists |
| TAX.18 | Northern Ireland goods rules (D-02, decided: adviser opinion 2026-11-11; owner, 2026-11-11: open Northern Ireland now; replaces the blocking error for `XI` of TAX.3 and TAX.7): a delivery country GB with a normalised postcode matching `^BT[0-9]` resolves to jurisdiction `XI`; B2C is an EU distance sale of goods counted in the vendor's EUR 10,000 EU threshold (TAX.8), and above it, or by the vendor's option, the UK VAT rate applies, reported through the vendor's EU OSS under code `XI` (TAX.10), with no UK registration; B2B with a VIES-valid number with prefix `XI` is an intra-EU exempt supply (nature `N3.2`, Intrastat `XI`) and the vendor keeps proof of delivery; a GB-only VAT number is treated as B2C; the CMP.14 UK lead-only rule never applies to an `XI` delivery; the PR is flagged for human review (tax code); **superseded in part by TAX.21** (tax adviser, 2026-11-13): a vendor without OSS below the threshold gets its domestic regime's treatment (an RF19 forfettario 0 % N2.2, not its country's rate), and a vendor without OSS above the threshold is blocked for B2C to XI; TAX.21 changes the code already on main | P1 | 6 | TAX.3, TAX.5, TAX.7 | Regression cases: a `BT1 1AA` B2C delivery below the threshold gets the vendor's domestic rate and the same above the threshold gets the UK rate with OSS code `XI`; a `BT` B2B delivery with a VIES-valid `XI` number gets 0% with `N3.2` and Intrastat `XI`; a GB-only number on a `BT` delivery is B2C; a GB postcode not matching `^BT[0-9]` stays under the UK rules (CMP.14); lowercase and spaced `bt1 1aa` matches after normalisation; the `XI` blocking error is gone |
| TAX.19 | XI VAT numbers: store `VatValidation` for `XI` (follow-up of TAX.18): `VatValidation.country` accepts the Northern Ireland code, `XI` joins `VIES_COUNTRIES` and `normalize_country` is not asked about it, with a migration and a `build_tax_context` integration test for a VIES-valid `XI` number (until then `verify_vat_number('XI', ...)` returns "not in VIES", so a `BT` B2B customer is treated as B2C) | P1 | 3 | TAX.18 | A VIES-valid `XI` number is stored and verified, `build_tax_context` yields a reverse-charge decision with `N3.2` for a `BT` B2B delivery; `verify_vat_number` still never raises |
| TAX.20 | RF20 cross-border SME franchise in the tax engine (tax adviser opinion 2026-11-13, Q-87; Directive (EU) 2020/285, D.P.R. 633/1972 artt. 70-terdecies to 70-duovicies, AdE circular 13/E of 2025-12-16): two levels; the operator's country and the platform's own position come from `current_operator()`, never a literal (the IT, DE, ES, FR and AT cases are test data); shipping follows the goods (TAX.17) in every case. Level 1, where a B2C distance sale is taxed: below the EU 10,000 EUR distance-sales threshold and without the destination option, in the vendor's country under its **domestic** regime; above it or with the option, in the arrival state. Level 2, in the arrival state: RF20 (0 %, natura N2.2) only when that state is an active exemption state on the vendor's EX number, otherwise the arrival state's rate through OSS (or a local VAT number), and **the order is blocked** when the vendor has neither. A B2B sale under the franchise is never an intra-EU supply: 0 %, N2.2, never N3.2, no Intrastat (art. 41(2-bis) D.L. 331/1993). Vendor data: domestic regime and cross-border franchise as **two separate fields** (an Italian company can be RF01 at home and RF20 abroad), the EX number (normalised, `^[A-Z]{2}[A-Z0-9]{4,18}EX$`, EL for Greece), the exemption states with valid_from, valid_to and verification time, OSS yes or no, and the 10,000 EUR threshold or destination option declaration. Checks: the vendor declares and updates its states (indemnity clause); a **platform threshold guard** suspends RF20 for the vendor (all states at 100,000 EUR of EU sales on the platform in the calendar year, one state at that state's national threshold) and notifies the vendor and staff; a verification on the Commission's SME-on-the-web tool at activation and each quarter, with the result and time stored on the tax snapshot. Italy admits only natural persons established in another member state to the franchise in Italy (art. 70-quaterdecies): a foreign company with IT as an exemption state is refused. The marketplace is never a deemed supplier for EU-established vendors. Order recap and the vendor's billing summary show the EX number, RF20, N2.2, the exemption state and the legal wording. Until this task is done, RF20 vendors stay on request and flagged for manual review (adviser: the prudent choice) ⚖️ (T) rules given by the tax adviser | P1 | 16 | TAX.3, VEN.18, VEN.25 | The adviser's five cases of vendor A, plus the RF01-company and Austrian cases below, pass as a regression table: DE consumer 0 % RF20 N2.2 with the EX wording; ES consumer 21 % via OSS, blocked without OSS or an ES VAT number; IT consumer under the domestic forfettario 0 % RF19 N2.2 with the stamp-duty note; DE business 0 % N2.2 not N3.2 with the art. 41(2-bis) wording; FR consumer above the FR threshold 20 % via OSS; an Italian RF01 company with RF20 for DE pays 22 % on an Italian sale and 0 % in DE; an Austrian company with IT as exemption state is refused, an Austrian natural person is accepted; the threshold guard suspends RF20 at 100,000.00 EUR on the very order that crosses it; an SME-on-the-web result is stored with its time |
| TAX.21 | Northern Ireland follow-up (tax adviser opinion 2026-11-13, D-02 bis; extends and corrects TAX.18; the operator's country from `current_operator()`; shipping follows the goods, TAX.17): B2C to XI with the vendor in OSS: UK rate (20 % standard) declared in OSS under `XI`; without OSS and **below** the EU 10,000 EUR distance-sales threshold: the treatment of the vendor's **domestic** regime (an Italian RF01 vendor 22 %, an Italian forfettario RF19 0 % N2.2); without OSS and **above** the threshold, RF20 included: **the order is blocked**, because RF20 does not apply to Northern Ireland (Commission explanatory notes on the SME scheme, 2024-10-24); B2B to a valid XI VAT number: an ordinary vendor 0 % N3.2 with Intrastat, a franchise vendor (RF19 or RF20) 0 % N2.2 without Intrastat ⚖️ (T) rules given by the tax adviser | P1 | 5 | TAX.18, TAX.20 | The adviser's six-row matrix for Northern Ireland passes as a regression table, including the block for a vendor without OSS above the threshold and the RF19 0 % N2.2 case below it |
