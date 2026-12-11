# 19 — Multi-currency: preparation now, vendor currencies later

Owner decisions of 2026-12-07, in four steps that this document folds into one design:

1. **Approved:** one money formatter for every page and email, always showing the currency of
   the amount it formats.
2. **New:** the platform supports several currencies. It stays in Europe and keeps the EU VAT
   rules that already govern it, but it will have vendors established in EU countries with their
   own currency (HUF, PLN, CZK, SEK, DKK, RON and the like) who sell into the euro area. The
   owner's example: "I should be able to sell in Hungarian forints to Germany or Italy."
3. **Correction (overrides parts of step 2):** the platform does no accounting and issues no
   invoices (spec 00, D-46, D-48). Vendors are the sellers; their invoices, VAT, OSS returns and
   bookkeeping are theirs. So the platform design has **no** VAT-on-invoice currency rules, no
   OSS return currency, no FX gain/loss accounts and no "base amount" in the ledger. DAC7
   reporting by the platform stays as it is today.
4. **Final (overrides the timing of steps 2 and 3): prepare the system for multi-currency, take
   notes only, and stay on EUR for now.** Ready now are only preparatory tasks with no change of
   behaviour: the single formatter, a money value that carries its currency, and one source for
   the currency (`apps/core/money.py`, still a code constant). Everything else below is a design
   note with deferred task rows, blocked by D-50 ("when to enable multi-currency").

The model the owner wants: **each vendor chooses its own currency** and prices in it; the
**platform owner chooses a display currency** (usually EUR, possibly USD); the shop shows every
vendor price **in the vendor's currency next to an indicative conversion** into the display
currency, for example "4 500 Ft (≈ 11,61 €)", with the rate date. Charging is a separate,
later step and waits for D-51.

Status:

| Phase | Tasks | State |
|---|---|---|
| 0. Preparation, EUR only, no behaviour change | CUR.1, CUR.2 (formatter, one currency source, literal guard), CUR.3 (money value, in slices) | **Ready now**, no blocking decision |
| 1. Currency registry and vendor currency | CUR.4 to CUR.6 | Deferred: D-50, then D-55 |
| 2. Display currency and reference rates | CUR.7 to CUR.9 | Deferred: D-50, then D-52 to D-54 |
| 3. Side-by-side display | CUR.10 to CUR.14 | Deferred: D-50 (through phases 1 and 2) |
| 4. Charging in the vendor currency | CUR.15 to CUR.19, CUR.21 | Deferred: D-50, then D-51 and D-56 |
| Later | CUR.20 (buyer currency switch, P3) | Deferred: D-50, D-52 |

The phases are ordered so that the first end-to-end goal, once D-50 opens them, is a vendor
pricing in HUF whose products buyers in Germany and Italy can see with an indicative euro figure
(phases 1 to 3), and then buy (phase 4). Decisions D-50 to D-56 are in
[92](92-open-decisions.md).

## 19.1 What exists today

| Place | What it does |
|---|---|
| `apps/core/money.py` | `CURRENCY = "EUR"` as a code constant; `to_decimal`, `round_line` (2 decimals, `ROUND_HALF_UP`), `sum_lines`. No money type: amounts are bare `Decimal` and the currency is implied |
| `apps/ledger/engine.py` | Redefines `CURRENCY = "EUR"` instead of importing it; `check_currency` refuses any other currency; `LedgerEntry.currency` defaults to it; `ledger/settlement.py` refuses a payment whose currency is not EUR |
| `apps/payments/stripe_engine.py` | Already currency-generic: `minor_exponent`, `to_minor`, `from_minor`, `round_to_currency`, a `ZERO_DECIMAL` set (JPY and others). Callers always pass EUR. The set misses some zero-decimal currencies the provider lists and has no rule for currencies the provider treats in a special way (HUF among them); this is checked against the provider's documentation in CUR.4 |
| `apps/catalog/models.py` | `PriceHistory.currency` exists (default `"EUR"`, a check constraint on three capital letters); `catalog/engine.py` and `catalog/services.py` pass `CURRENCY` |
| Orders | `Order`, `VendorOrder` and `OrderLine` store amounts with no currency field; `orders/services.py` creates the payment in `CURRENCY` |
| Payments | The payment record stores a currency |
| Formatting, three styles | `apps/orders/ui/present.py` `money()` gives "€ 12,50"; `apps/orders/customer_views.py` `_money` gives "12.50 EUR"; catalog, CMS and events templates give "EUR 12,50" or "Price (EUR)" through a `currency` context variable and `tax/templatetags/consumer_prices.py`. More private `_money` helpers: `orders/amendment_notices.py`, `orders/notifications.py`, `manager/amendment_views.py`, `manager/staff_draft_views.py`. Some email templates write "EUR" literally (for example `orders/templates/email/orders/vendor_amendment_applied/body.html`); the shop money statement uses `floatformat` with no currency |
| Spec | Spec 01 conventions say "explicit EUR currency"; the ARC.24 "Currency" page is "EUR, read-only until a multi-currency task exists"; CMP.22 says "EUR charges and transfers, payout currency per account" |

`apps/ledger/engine.py` `money()` and `apps/compliance/commission_statement.py` `money()` are
rounding helpers, not formatters; they stay (CUR.1 renames them only if the name clashes).

## 19.2 Concepts and scope

| Concept | Meaning | Where it comes from |
|---|---|---|
| **Vendor currency** | The currency a vendor prices in. Its prices, shipping rates and coupons are entered, stored and snapshotted in it | `Vendor.currency` (CUR.5), one per vendor (D-55) |
| **Display currency** | The currency of the indicative conversion shown next to vendor prices | Later `current_operator().display_currency` (CUR.7, D-52); until then `core.money.CURRENCY` (EUR) |
| **Charge currency** | The currency the buyer is charged in | Open: D-51. The natural default is the vendor currency |
| **Payout currency** | The currency the vendor's connected account pays out in | The provider account (CMP.22); follows from D-51 |
| **Reference rate** | A stored daily rate used only for the indicative conversion | `ExchangeRate` (CUR.8), source and staleness per D-53 |

Rules:

- **An amount never travels without its currency.** Code passes `Money(amount, currency)` or an
  explicit pair; a bare `Decimal` is allowed only inside one currency's computation (an engine
  working on one vendor package).
- **No sum across currencies is ever stored or shown as a real figure.** A cart, a dashboard or an
  export that spans currencies shows one figure per currency; any single cross-currency total is
  an indicative conversion and is labelled as such ("≈", "indicative", with the rate date).
- **The conversion is indicative.** It informs; it is never the price of the contract, never the
  base of a commission, a fee, a tax computation or a ledger entry.
- **Snapshots, not live references.** An order stores the currency of each vendor package and,
  for display, the indicative rate it showed (id, value, source, date). A later rate import changes
  nothing on a placed order.
- **The ledger records amounts as they are.** The `ledger` app is the platform's internal record
  of money flows (sales collected, commissions, fees, refunds, transfers, payouts) so it can
  settle and pay vendors; it is not statutory bookkeeping. Each entry keeps the amount and the
  currency of the flow it records. Balances are per vendor and per currency; nothing converts them.
- **Money rules stay** (spec 01): `Decimal`, never floats; `ROUND_HALF_UP` per line, to the
  rounding step of the line's currency (19.4); `dry_run=True` with a `ChangeSet` on mutating
  services; `AuditLog` on sensitive mutations (display currency, enabled currencies, a vendor's
  currency, a manual rate correction).
- **No currency literal** in application code, as no country literal (spec 01). Today the one
  source is the constant `CURRENCY` in `apps/core/money.py` (owner, 2026-12-07: EUR stays, kept a
  code constant); every other module imports it, `ledger.engine` included. Once phase 1 opens,
  the currency comes from the amount, the vendor, the order snapshot or `current_operator()`. A
  guard test (CUR.2) enforces it.

Out of scope (owner correction): vendor invoices and their currency and VAT conversion rules, OSS
returns, the vendors' bookkeeping, FX gain or loss accounting, and any "base currency" amount in
the ledger. The platform's own DAC7 reporting (CMP.1) does not change; 19.9 lists the one
constraint it must keep (never add amounts in different currencies).

## 19.3 Preparation: money value, single formatter, one currency source (CUR.1 to CUR.3, ready now)

```python
# apps/core/money.py
@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal            # refuses float (to_decimal)
    currency: str              # ISO 4217, three capital letters; today always CURRENCY

def format_money(value: Money, *, locale: str | None = None, style: str = "symbol") -> str
    # number format of the locale (grouping, decimal mark), the currency's own symbol where it is
    # unambiguous in that locale, otherwise the ISO code; symbol placement from the locale's
    # pattern (CLDR); decimals from CLDR until the registry (CUR.4, 19.4). locale=None: the active
    # language (pages) or the recipient's language (emails). style="code": the ISO 4217 code in
    # the symbol's place ("1.250,00 EUR" in it, "EUR 1,250.00" in en).
def format_indicative(value: Money, *, locale: str | None = None) -> str   # "≈ 11,61 €" (CUR.9)
```

- Template filter `{{ amount|money:currency }}` and tag `{% money value %}` in a `core` template
  library; emails use the same library. The private `_money` helpers and `present.money` go.
- CLDR data gives the locale patterns. Babel (BSD) is the proposed dependency; an implementer may
  instead keep a small pattern table for the enabled languages (it, en, de, fr, es) if the outputs
  match. Either way a unit test pins the output per language for EUR, HUF and JPY.
- Placement (owner, 2026-12-07): the page language decides, never the currency, and there is no
  per-language override. Italian, German, French and Spanish put the symbol after the figure
  ("1.250,00 €"; French groups with a narrow space); English puts it before ("€1,250.00"). This is
  the CLDR pattern, which matches the EU Interinstitutional Style Guide. The common Italian shop
  form "€ 1.250,00" is not used.
- The space between figure and symbol or code is a no-break space (U+00A0, or the CLDR character),
  so the symbol never wraps alone onto the next line on a narrow screen.
- Symbol or code: shop pages, cart and checkout use the symbol (`style="symbol"`). Order and
  amendment emails, plain-text exports (CSV, statements) and API text use the ISO code
  (`style="code"`), which stays unambiguous where symbols are shared (`$`, `kr`) and survives any
  encoding. The platform issues no invoices (vendors do), so no invoice format is defined here.
- Visible change: today's "€ 12,50" and "12.50 EUR" become the locale's pattern. The PR shows
  e2e screenshots of the cart, an order email and a product page in Italian and English so the
  owner sees the result.
- Accessibility: the currency is never conveyed by the symbol alone where the symbol is ambiguous
  (`kr`): the formatter then uses the ISO code. An indicative figure has a text equivalent
  ("approximately") for screen readers (spec 14, WCAG 2.2 AA).
- CUR.1 changes no amount and no behaviour other than the text: every amount is still EUR.
- **One currency source** (CUR.2): `apps/core/money.py` `CURRENCY` stays a code constant (owner,
  2026-12-07); `ledger.engine`, `ledger.settlement`, the `PriceHistory.currency` default and
  `catalog.engine` import it instead of repeating `"EUR"`. The literal guard keeps it that way.
- **Money value in small slices** (CUR.3): engines and services keep computing on `Decimal` inside
  one currency, but the values that leave them for presenters, emails, statements and API
  serializers become `Money`, so no caller relies on an implicit EUR. One PR per slice of about
  400 lines: (a) orders presenters, notices and emails; (b) ledger statements and the Manager
  money views; (c) catalog, CMS and events price contexts; (d) API and MCP serializers, where the
  wire format already carries a currency field or gains one in a backwards-compatible way. No
  model, migration or stored value changes. If a slice grows past that size, it is split again
  rather than widened.

## 19.4 Currency registry and rounding (CUR.4)

A small table in `core` (data, not settings), seeded from ISO 4217 for the currencies the
platform may enable:

| Field | Meaning |
|---|---|
| `code` | ISO 4217 |
| `exponent` | ISO minor-unit exponent (EUR 2, JPY 0); storage scale and provider minor units |
| `rounding_step` | The step a computed line is rounded to with `ROUND_HALF_UP`: `0.01` for EUR; for HUF the proposal is `1` (prices and lines in whole forints; to confirm in D-55) |
| `display_decimals` | Decimals the formatter shows (HUF 0 under the proposal) |
| `provider_rules` | Provider-specific rules (zero-decimal list, special cases), checked against the provider documentation when the task is built; `payments.stripe_engine` reads them instead of its own `ZERO_DECIMAL` set |

`MoneyField` stays `DecimalField(12, 2)`: two decimals hold every enabled currency (HUF and JPY
amounts are stored as whole numbers with `.00`). A new `CurrencyField` (3 capital letters, check
constraint, choices from the registry) sits next to every money field that can be in a currency
other than the operator's display currency.

## 19.5 Vendor currency (CUR.5, CUR.6)

- `Vendor.currency`: chosen at onboarding from the operator's enabled vendor currencies (D-55);
  default EUR. Existing and migrated vendors are EUR (spec 13: the legacy shop is EUR only).
- Changing it is a staff action behind an MFA step-up with an `AuditLog` entry, allowed only when
  the vendor has no open order, no open amendment, no unsettled balance and no active promotion;
  prices are re-entered by the vendor (no automatic conversion of a price list). The exact rule is
  D-55.
- Product and variant prices, `PriceHistory`, imports (spec 08: a feed price in another currency is
  refused, not converted), the vendor API and MCP read and write prices in the vendor currency
  and return the currency code with every amount.
- Shipping (spec 06): `cost_net`, `surcharge_net`, the free-shipping threshold and special-area
  fixed amounts of a vendor's methods are in the vendor currency; the free-shipping threshold is
  compared with the package total in that same currency. Platform rate templates (ARC.25 step 6)
  exist per currency; a vendor whose currency has no template sets its own rates.
- Cross-vendor bundles (CAT.16, CAT.17): all components of a bundle share one currency in v1; a
  bundle across currencies is refused at creation.
- Until charging exists (CUR.15 to CUR.18), a product of a vendor whose currency is not the
  charge currency of the platform today (EUR) is shown with its price but **cannot be bought
  online**: it behaves as `on_request` (the D-19 pattern), with a notice. This keeps CUR.5 to
  CUR.14 useful and safe on their own.

## 19.6 Display currency and reference rates (CUR.7, CUR.8, CUR.9)

- `PlatformOperator.display_currency` (versioned, like the other operator fields) and
  `PlatformOperator.enabled_vendor_currencies`. The ARC.24 "Currency" page becomes editable
  through the ARC.24 flow (dry-run preview, MFA step-up, new version, AuditLog). The setup
  wizard (ARC.25) step 4 sets the display currency, default EUR. Whether a buyer may switch the
  display currency is D-52 (CUR.20, P3).
- `ExchangeRate` (append-only): `source`, `base` (the source's base, EUR for the ECB),
  `quote`, `rate` (`DecimalField(18, 8)`), `rate_date`, `fetched_at`, a checksum of the raw
  document. A daily job on the ARC.9 scheduler fetches the source (D-53; proposal: the ECB euro
  foreign exchange reference rates, published on TARGET working days) through a `RateSource`
  interface, so another source is a new adapter. A cross rate (HUF to USD) goes through the
  source base, computed at 8 decimals.
- **Staleness guard:** when the newest rate for a pair is older than the D-53 limit, the shop
  shows the vendor price alone (no conversion, no cross-currency indicative total), the filters
  and sorting fall back as in CUR.10, and platform staff get an alert. The vendor price is never
  hidden because of a missing rate.
- A staff correction of a rate (a wrong import) is a new row with a reason, behind an MFA step-up,
  with an AuditLog entry and a dry-run preview of how many cached figures it changes.
- `convert_indicative(value: Money, to: str, rate: ExchangeRate) -> IndicativeMoney`, pure, in
  `core/engine` style: `value.amount / rate`, `ROUND_HALF_UP` to the target's rounding step; the
  markup of D-54 (proposal: none) applied before rounding; `IndicativeMoney` keeps the rate id,
  value, source and date. Example: HUF 4 500 at 387.65 HUF per EUR = 11.6084 → EUR 11.61.

## 19.7 Side-by-side display (CUR.10 to CUR.14)

- **Catalog** (spec 03): product page, cards, listings and search results show the vendor price
  with its currency and, when the vendor currency differs from the display currency, the
  indicative conversion next to it, plus a short note "Indicative conversion at the [source] rate of
  [date]" (one note per page, not per card). Price filters and sorting use a denormalised
  indicative value in the display currency, refreshed after each rate import; the filter label
  says the bounds are indicative. When rates are stale the filter keeps the last refreshed values
  and says so.
- **Cart and checkout** (spec 07): each vendor package shows its lines and totals in the vendor
  currency. A cart with packages in two currencies shows one subtotal per currency and, at most,
  one indicative total in the display currency, labelled "≈ indicative total, not the amount
  charged". The checkout button states the amount and currency actually charged (ORD.17 wording,
  with the formatter): "Confirm order and pay now – 4 500 Ft".
- **Emails and order pages** (ORD.9 and the amendment notices): every amount in its own
  currency; an indicative figure only next to a real one and labelled; the order snapshot keeps
  the indicative rate shown at checkout so a resent email shows the same figures.
- **Feeds and structured data** (spec 10): `Offer.price` and `priceCurrency` are the vendor
  price and currency, never the indicative figure. The Google feed follows the channel's rules
  for a product priced in a currency other than the target country's; where the channel does not
  accept it, the product stays out of that country's feed. MCP and the public API return the
  vendor price with its currency and the indicative figure as a separate, labelled field.
- **Omnibus reference price** (CMP.6, PRM.15): the price history and the lowest price of the last
  30 days are kept and compared in the vendor currency. A change of the reference rate is never a
  price reduction and never produces a "was" price; when a reduction is announced, both prices
  are shown in the vendor currency, each with its indicative conversion at the same rate.
- **Events** (spec 15): event prices use the formatter with the vendor currency for vendor events
  and the display currency for platform events.

## 19.8 Charging in the vendor currency (CUR.15 to CUR.19, waits for D-51)

The natural default, to confirm in D-51: the buyer is charged in the vendor's currency, because the
vendor is the seller and is paid in that currency through Stripe Connect; the buyer's card issuer
converts and the buyer sees its bank's figure. What this needs:

- **Order snapshots per currency** (CUR.15): `VendorOrder.currency` and `Order` totals per
  currency; the tax and shipping engines are currency-agnostic (rates and percentages) and round
  per line to the package currency's step; `place_order` verifies prices per currency. An order
  never stores a cross-currency total, only the labelled indicative one.
- **Mixed carts**: a payment intent has one currency. Proposal in D-51: v1 pays one currency
  group per checkout (the cart offers "pay the HUF items" and "pay the EUR items" as two orders);
  a single checkout with one payment per currency comes later if needed.
- **Money flow** (CUR.16): with separate charges and transfers through the platform balance
  (D-08), a HUF charge may be converted into the platform's settlement currency and the EUR
  transfer converted back into HUF on the vendor's side: two conversions. The task verifies in
  provider test mode which flow avoids that (settlement in the charge currency on the platform
  account, the charge made on behalf of the connected account, or another provider option) and
  stops for the owner if the flow differs from the D-08 basis, because the D-08 opinion (no PSD2
  licence) was given for that flow. CMP.22 ("EUR charges and transfers") is revisited in the same
  step.
- **Fees in the vendor currency** (CUR.17): commission percentages apply to the package amounts
  in the vendor currency; fixed amounts (collection cost, refund-fee surcharge and its rounding
  "up to the whole euro", minimum payout, minimum payable total, plan fees) need a value per
  currency (D-56). Ledger entries record each flow in its currency; `check_currency` accepts the
  vendor order's currency instead of EUR only.
- **Refunds and amendments** (CUR.18): refunds are in the charge currency at the snapshot
  amounts; amendments (D-47) stay in the order's currency; the buyer's bank conversion is outside
  the platform.
- **Consumer information** (⚖️ in D-51): the pre-contractual total is stated in the charge
  currency; counsel confirms the wording that the buyer's bank may convert and charge fees, and
  that a consumer in a euro-area country may be offered a price in another EU currency with an
  indicative euro figure.

## 19.9 Impact on the rest of the spec

| Spec | Place | Effect | Task |
|---|---|---|---|
| [01](01-stack-and-architecture.md) | Conventions "Money"; ARC.24 "Currency" page; ARC.25 step 4 | Explicit currency on every amount, no currency literal; the page edits display and enabled vendor currencies | CUR.1, CUR.2, CUR.7 |
| [02](02-core-identity-permissions.md) | Configuration and tax role | Edits the display currency and the enabled vendor currencies through ARC.24; changing a vendor's currency is a staff action with step-up | CUR.5, CUR.7 |
| [03](03-catalog.md) | Prices, `PriceHistory`, listings, filters, bundles | Prices in the vendor currency; indicative display; filters on an indicative column; one currency per bundle | CUR.5, CUR.10 |
| [04](04-vendors-commissions-ledger.md) | Vendor model, plan fee lines (VEN.33, VEN.38), ledger, payouts | `Vendor.currency`; fixed fee amounts per currency; ledger records amounts as they are, balances per currency; minimum payout per currency | CUR.5, CUR.17 |
| [05](05-tax.md) | Tax engine, `suggest_regime` | The engine works on one currency at a time and rounds to its step; the threshold suggestion to a non-EUR vendor shows its sums with an indicative conversion and says the vendor's VAT position is its own | CUR.15 |
| [06](06-shipping-and-quotes.md) | Rates, surcharges, free-shipping threshold, templates | In the vendor currency; templates per currency | CUR.6 |
| [07](07-cart-orders-payments.md) | Cart, checkout button wording, snapshots, payments, refund fee, amendments | Per-package currency; labelled indicative totals; charge, refund and amendment in the order currency after D-51; the "rounded up to the whole euro" refund fee becomes the whole unit of the currency (D-56) | CUR.11, CUR.15 to CUR.18 |
| [08](08-import-pipelines.md) | Price import | Feed prices in the vendor currency; a different currency is refused | CUR.5 |
| [09](09-multilingual.md) | Locale | The formatter follows the page language, emails the recipient's | CUR.1 |
| [10](10-content-seo-ai.md) | JSON-LD Offer, Google feed, MCP, API | Vendor price and currency, indicative figure separate and labelled; feed per target country rules | CUR.13 |
| [11](11-compliance.md) | CMP.1 DAC7, CMP.2 statements, CMP.35 to CMP.39 accounting connector, CMP.6 Omnibus, CMP.22 | DAC7 unchanged in scope (owner); its export and the statements carry each amount's currency and never add currencies; Omnibus per currency; CMP.22 revisited with D-51 | CUR.14, CUR.16, CUR.17 |
| [13](13-migration-cutover.md) | Vendors and orders | Migrated vendors and orders are EUR | CUR.5 |
| [14](14-frontend-themes.md) | Price components | Styles for the side-by-side figure and the indicative note, contrast and screen-reader text | CUR.10 |
| [15](15-events.md) | Event prices | Formatter with the right currency | CUR.2 |
| [18](18-promotions-coupons.md) | Fixed-amount coupons, minimum payable total | Vendor coupons in the vendor currency; platform fixed coupons and the minimum per currency | CUR.21 |

## 19.10 Open decisions

D-50 to D-56 in [92](92-open-decisions.md). D-50 gates everything after phase 0; the others are
the questions to answer when D-50 opens a phase.

| ID | Question | Blocks |
|---|---|---|
| D-50 | When is multi-currency enabled? (Owner, 2026-12-07: not now; prepare, take notes, stay on EUR) | CUR.4 to CUR.21 |
| D-51 ⚖️ | In which currency is the buyer charged, and how is a mixed cart paid? | CUR.15 to CUR.19, CUR.21 |
| D-52 | Which display currency, and may buyers switch it? | CUR.7, CUR.20 |
| D-53 | Which rate source and which staleness limit? | CUR.8 |
| D-54 | Any markup on the indicative rate? | CUR.9 |
| D-55 | Which vendor currencies first, the HUF rounding step, and when may a vendor change its currency? | CUR.5, CUR.6 |
| D-56 | Fixed fees and amounts for vendors in another currency: entered per currency or converted? | CUR.17, CUR.21 |

## 19.11 Regression cases

| Case | Scenario | Expected |
|---|---|---|
| CUR-FMT | EUR 1234.50, HUF 4500, JPY 1200 formatted in it, en, de, fr and es | The pinned CLDR outputs for both styles (symbol after the figure in it, de, fr and es, before it in en; no-break space); no "EUR" literal; `kr` never shown alone |
| CUR-CONV | HUF 4 500, rate 387.65 HUF per EUR | Indicative EUR 11.61 (11.6084 rounded half up); the note names the source and the date |
| CUR-STALE | The newest HUF rate is older than the D-53 limit | Vendor price shown alone, no indicative total, staff alert; nothing else blocked |
| CUR-MIX | Cart with a HUF package (4 500 Ft) and a EUR package (20,00 €) | Two subtotals; one indicative total labelled as such; no unlabelled "Total" |
| CUR-SNAP | Rate import after the order is placed | Order pages and resent emails show the indicative figure of the snapshot |
| CUR-OMNI | HUF price unchanged for 30 days while the rate moves 3% | No "was" price, no reduction badge |
| CUR-NOSUM | Ledger balances, DAC7 export, commission statement of a period with HUF and EUR entries | One figure per currency; no figure adds HUF and EUR |
| CUR-ONREQ | HUF product before charging exists (before CUR.16) | Shown with price and conversion; no add-to-cart; on-request notice |
| CUR-MINOR | Provider minor units for EUR, JPY and HUF | `to_minor` follows the registry and the provider rules; a HUF amount with fillér is refused if the D-55 step is 1 |

## 19.12 Tasks

Area CUR, lane-a (money, orders, payments) except the template rollouts of CUR.2, CUR.3 part (c)
and CUR.10, which touch lane-b areas (catalog, CMS, events, themes) and need a lane-b review. Rows
that touch orders, payments or the ledger need human review.

CUR.1 to CUR.3 are ready now (phase 0, EUR only, no behaviour change). CUR.4 to CUR.21 are design
notes kept as deferred P3 rows: each is blocked by D-50 (owner, 2026-12-07: stay on EUR for now)
and, where named, by a further decision. When D-50 opens a phase, its rows are re-prioritised. Because they are P3, the build tool places them in phase F7 (later evolution), not in F2: they are not committed F2 work and are not in the F2 hours. D-55 also carries a counsel question that gates the display phase (CUR.5 and CUR.10 to CUR.14).

| ID | Micro-task | Pri | Hours | Depends on | Done when |
|---|---|---|---|---|---|
| CUR.1 | Money value and the single formatter, part 1 (owner decision 2026-12-07, §19.3; no blocking decision): `Money` in `core/money.py`, `format_money` with locale patterns from CLDR (dependency choice recorded in the PR), `money` filter and tag in a `core` template library; orders, payments and manager callers switched (`present.money`, `customer_views._money`, `amendment_notices._money`, `notifications._money`, `amendment_views._money`, `staff_draft_views._money`), order and amendment email templates without the literal "EUR" (they render the ISO code through the filter, `style="code"`); amounts unchanged; in slices of about 400 lines each, merged in order: (a) `Money`, `format_money`, the CLDR dependency and the filter and tag, (b) the six helpers switched, (c) the order and amendment email templates | P1 | 8 | ORD.5, ORD.9 | A unit table pins the output of EUR, HUF and JPY amounts in it, en, de, fr and es (CUR-FMT); the six helpers are gone (grep); every order email template renders through the filter; e2e screenshots of cart, checkout and an order email in Italian and English; no amount or total changes; test expectations change only in the text pattern (§19.3) |
| CUR.2 | Money formatter, part 2, and the currency literal guard (§19.3; no blocking decision): catalog, CMS blocks, events, search page, listing filter label, `tax/templatetags/consumer_prices.py` and the shop money statement through the formatter; one currency source: `ledger/engine.py`, `ledger/settlement.py`, the `PriceHistory.currency` default and `catalog/engine.py` import `CURRENCY` from `core.money` (still a code constant, owner 2026-12-07) instead of repeating it; `tests/unit/test_no_currency_literal.py` (like the country guard) refuses `"EUR"`, `'EUR'` and `€` in application code and templates outside `core/money.py`; tests and migrations excluded; an explicit allowlist in the test, one line of reason per entry, covers legal and tax wording and sample data: `apps/compliance/terms_clauses.py` (the contract clause states "EUR 2.00", legal wording), `apps/tax/engine.py` (the EUR 10,000 OSS threshold wording), `apps/themes/styleguide.py` (static sample prices of the style guide); a change to clause text is legal wording and needs human review, and clause text is never routed through the formatter; in slices of about 400 lines each: (a) the guard with its allowlist and the single `CURRENCY` source, (b) catalog, CMS, events and search templates, (c) tax templatetags and the shop money statement | P1 | 6 | CUR.1, CAT.8 | The guard passes and fails on a planted literal; product page, listing and an event page show the formatter's output (e2e screenshots, axe clean); `apps/ledger/engine.py` has no own `CURRENCY`; lane-b review of the template changes |
| CUR.3 | Money value in small slices (owner decision 2026-12-07, §19.3; no blocking decision, EUR only, no behaviour change): values leaving engines and services for presenters, emails, statements and serializers become `Money`; one PR of about 400 lines per part, merged in order: (a) orders presenters, notices and emails, (b) ledger statements and Manager money views, (c) catalog, CMS and events price contexts, (d) API and MCP serializers (currency field kept or added backwards-compatibly); no model, migration or stored value changes | P2 | 10 | CUR.1, CUR.2 | After each part no presenter, email context or serializer of that area takes a bare `Decimal` amount (a unit test walks the area's context builders and fails on a bare `Decimal`); every amount, total and API contract test is unchanged; parts (a) to (d) each touch no model |
| CUR.4 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Currency registry and rounding (§19.4): `Currency` table seeded from ISO 4217 for the EU currencies, USD and the provider's zero-decimal list; `exponent`, `rounding_step`, `display_decimals`, `provider_rules`; `CurrencyField`; `round_line` takes the currency; `payments.stripe_engine` reads minor units from the registry; provider rules checked against the provider documentation | P3 | 6 | CUR.1, ARC.7 | `to_minor` and `round_to_currency` give the same results as today for EUR and JPY; HUF follows the registry (CUR-MINOR); an unknown code is refused; the formatter's decimals come from the registry; needs human review (payments) |
| CUR.5 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Vendor currency and price storage (§19.5; blocked by D-55): `Vendor.currency` from the operator's enabled vendor currencies, default EUR, set at onboarding; change as a staff action with step-up, AuditLog and the D-55 preconditions; prices, `PriceHistory`, imports, the vendor API and MCP in the vendor currency with the code on every amount; products of a vendor whose currency is not EUR are on request until CUR.16 | P3 | 8 | CUR.4, VEN.12, CAT.19 | A HUF vendor enters 4 500 and the product page shows "4 500 Ft" with an on-request notice and no add-to-cart (CUR-ONREQ); an import row in EUR for that vendor is refused; a currency change with an open order is refused and one without is audited; existing vendors are EUR (migration test) |
| CUR.6 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Shipping in the vendor currency (§19.5; blocked by D-55): method costs, surcharges, free-shipping thresholds and special-area fixed amounts in the vendor currency; quotes in that currency; platform rate templates per currency; one currency per cross-vendor bundle | P3 | 6 | CUR.5, SHP.1, SHP.14 | A HUF vendor's quote is in HUF and its free-shipping threshold compares HUF with HUF; a template in EUR is not offered to a HUF vendor; a bundle with a HUF and a EUR component is refused |
| CUR.7 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Display currency on the operator (§19.6; blocked by D-52): `PlatformOperator.display_currency` and `enabled_vendor_currencies` (versioned), ARC.24 "Currency" page editable through the dry-run, step-up and AuditLog flow, setup wizard step 4, `current_operator().display_currency` everywhere a display currency is needed | P3 | 6 | CUR.4, ARC.24 | The preview of a display currency change writes nothing; confirmation without step-up is refused; with step-up a new version and an AuditLog entry exist; placed orders keep their snapshots; the literal guard stays green |
| CUR.8 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Reference rates (§19.6; blocked by D-53): append-only `ExchangeRate`, daily import job on ARC.9 through a `RateSource` interface (first adapter per D-53), cross rates through the source base, staleness guard with a staff alert, staff correction as a new row with reason, step-up, AuditLog and dry-run | P3 | 8 | CUR.4, ARC.9 | Import of a recorded source document stores the rates with checksum (no network in tests); a second import of the same day is idempotent; a rate older than the limit triggers CUR-STALE; a correction is audited and the earlier row unchanged |
| CUR.9 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Indicative conversion engine and display helper (§19.6; blocked by D-54): pure `convert_indicative` with the D-54 markup, `IndicativeMoney` (rate id, value, source, date), `format_indicative` ("≈ 11,61 €") with screen-reader text | P3 | 5 | CUR.7, CUR.8 | CUR-CONV green; a stale or missing rate returns no figure; an amount already in the display currency returns no indicative figure; property test: converting never uses floats and rounds half up to the target step |
| CUR.10 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Side-by-side display in the catalog (§19.7): product page, cards, listings and search results with the vendor price and the indicative figure, one rate note per page; denormalised indicative price for filters and sorting refreshed after each rate import; filter label in the display currency marked indicative; theme styles for the figure | P3 | 8 | CUR.5, CUR.9, CAT.8 | A HUF product shows "4 500 Ft (≈ 11,61 €)" and the note with source and date; a price filter of 10 to 12 € finds it; after a rate import the sort order follows the new value; stale rates show the vendor price alone; axe clean; lane-b review |
| CUR.11 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Side-by-side display in cart and checkout (§19.7): per-package currency, one subtotal per currency, a labelled indicative cart total, the checkout button with the formatter and the charged currency; HUF packages stay on request until CUR.16 | P3 | 8 | CUR.6, CUR.10, ORD.5 | CUR-MIX green in an e2e test with screenshots; no unlabelled cross-currency total anywhere in the cart or checkout templates (test over the rendered HTML); needs human review (orders) |
| CUR.12 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Emails and order pages in several currencies (§19.7): every amount through the formatter in its currency, indicative figures only next to a real one and labelled, the indicative rate of the order snapshot reused on resend | P3 | 6 | CUR.11, ORD.9 | CUR-SNAP green; an order email in Italian and German shows the same figures as the order page; no email template contains a currency literal |
| CUR.13 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Feeds, structured data and API in several currencies (§19.7): JSON-LD `Offer` with the vendor price and currency; Google feed per target country following the channel's currency rules (rules checked and cited in the PR), a product the channel cannot take left out of that feed; MCP and public API with the vendor price and a separate labelled indicative field | P3 | 6 | CUR.10, SEO.1, SEO.3 | A HUF product's JSON-LD has `priceCurrency` HUF; the feed for a target the channel does not accept HUF for omits it and the feed report says why; API contract test shows both fields |
| CUR.14 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Omnibus reference price per currency (§19.7): price history and the 30-day lowest price compared in the vendor currency; a rate change never creates a "was" price; announced reductions shown in the vendor currency with indicative figures at one rate | P3 | 5 | CUR.10, CMP.6 | CUR-OMNI green; a vendor price cut of 10% in HUF shows the 30-day lowest HUF price as the prior price with both indicative figures at the same rate |
| CUR.15 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Order snapshots per currency (§19.8; blocked by D-51): `VendorOrder.currency`, per-currency `Order` totals, the indicative rate snapshot, tax and shipping engines rounding to the package currency's step, `place_order` price verification per currency, mixed-cart checkout per D-51 | P3 | 8 | CUR.11, ORD.4 | A HUF order stores HUF amounts that add up per line and per package; a rate import after placement changes nothing; a mixed cart follows the D-51 rule in an integration test; needs human review (orders, tax) |
| CUR.16 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Charge in the vendor currency (§19.8; blocked by D-51): the payment created in the order currency, the money flow verified in provider test mode to avoid a double conversion, transfers in the vendor currency, payout per account; CMP.22 text revisited; stop for the owner if the flow differs from the D-08 basis; HUF products become purchasable | P3 | 10 | CUR.15, PAY.1, PAY.3 | A test-mode HUF charge reaches the HU connected account with no conversion on the platform side (recorded provider objects in the PR); settlement refuses a payment whose currency differs from the order's; the D-08 basis is confirmed or the PR is held; needs human review (payments) |
| CUR.17 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Fees and ledger in the vendor currency (§19.8; blocked by D-51, D-56): commission on the package amounts in the vendor currency, fixed fee amounts per currency from the plan, ledger entries in the flow's currency (`check_currency` accepts the order currency), balances, payout minimum and statements per vendor currency; DAC7 export and commission statements carry each amount's currency | P3 | 8 | CUR.16, VEN.4, VEN.33, VEN.38 | CUR-NOSUM green; a HUF order's commission and fixed fee are in HUF; a ledger entry in a currency other than the vendor order's is refused; needs human review (ledger, payments) |
| CUR.18 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Refunds and amendments in the order currency (§19.8; blocked by D-51): full and partial refunds and the refund fee (rounded to the whole unit of the currency) in the charge currency at the snapshot amounts; amendment money deltas and their payments or refunds in the order currency | P3 | 8 | CUR.17, PAY.4, ORD.20 | A partial refund of a HUF order refunds the HUF line amount; a HUF amendment with a price rise collects HUF; no rate is read during a refund or an amendment (test); needs human review (payments, orders) |
| CUR.19 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). End-to-end acceptance: a HUF vendor sells to buyers in DE and IT (§19.8; blocked by D-51): seed a HUF and a EUR vendor, browse with indicative figures, mixed cart per D-51, pay in test mode, refund one line, check emails, ledger and statements | P3 | 5 | CUR.12, CUR.18 | Playwright run with screenshots of each step; integration assertions on the order, ledger and provider objects; the run is in the release checklist |
| CUR.20 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Buyer display-currency switch (§19.6; blocked by D-52): a visitor picks one of the enabled display currencies, kept in a first-party cookie with no tracking purpose; feeds, structured data and emails unaffected | P3 | 6 | CUR.10 | Switching to USD changes the indicative figures and the note; the choice survives navigation; the consent banner treats the cookie as technical (checked with SEO.5) |
| CUR.21 | Deferred, blocked by D-50 (stay on EUR, owner 2026-12-07). Promotions in several currencies (§19.5 and spec 18; blocked by D-51, D-56): vendor fixed-amount coupons in the vendor currency, platform fixed coupons and the minimum payable total per currency, coupon display through the formatter | P3 | 6 | CUR.15, PRM.2 | A vendor coupon of 1 000 Ft applies only to that vendor's HUF package; a platform fixed coupon without a value for HUF does not apply to a HUF package; the minimum payable total is checked in the package currency |
