# 10 — Content (Wagtail), SEO, feeds and AI channels

## 10.1 How it works today

- Pages and blog in WordPress with Elementor (`storefront` theme + custom child theme); "Become a Vendor",
  "Vendor Membership" and affiliate pages; bilingual blog with `scripts/blog/` scripts.
- **WPSSO Core Premium** + add-ons: JSON-LD Product/Offer/Breadcrumb/MerchantReturnPolicy/
  ShippingDetails/AggregateRating, Open Graph, sitemap, Google Merchant and Meta feeds.
- SEO mu-plugin: schema.org relations between products and terms (`isRelatedTo` and similar) in the JSON-LD; robots
  `max-snippet:-1`; noindex on 404s; internal search indexable only when it has results (legacy rule; the new system keeps search pages `noindex`, see SEO.7); author redirects;
  IT breadcrumb fix.
- `google-feed.php`: EN/IT RSS feed with 6 h cache, **fixed 22%** VAT, hardcoded shipping,
  `g:id` = **WordPress post ID**, Google category from `_wpsso_meta` or by vendor (per-vendor override, generic default),
  GTIN or MPN = SKU.
- `scripts/google_merchant_api/`: sync via the Merchant API (EN+IT data source, delta reports).
- Static `llms.txt` (48 lines). Analytics with Site Kit (Google Analytics) and Google for WooCommerce; cookies with Complianz.
- Internal MCP roadmap: server-side MCP for admin and vendors, then client-side WebMCP.

## 10.2 How it will work

### Wagtail pages

| Page type | Use | StreamField blocks |
|---|---|---|
| `HomePage` | Home | hero, product grid (query, CMS.10), featured terms, featured vendors, CTA |
| `StandardPage` | About us, contact, FAQ | rich text, images, FAQ (with FAQPage schema), CTA |
| `LegalPage` | Terms, privacy, cookies, withdrawal, returns | versioned text with effective date, one version history per language (Q-42, I18N.9) |
| `BlogIndexPage` / `BlogPostPage` | Bilingual articles, featured vendors | text, galleries, **product/term/vendor choosers** (no hand-typed URLs), author, scheduling |
| `TermLandingPage` | Editorial page for a taxonomy term | SEO intro, the term's products by category, related articles |
| `VendorLandingPage` | The vendor's story (heritage, workshop) beyond the standard vendor storefront | story, images, featured products |
| `VendorRecruitmentPage` | "Sell with us" with plans and the link to the application (VEN.22) | plans (from `VendorPlan`), FAQ, call to action |
| `EventIndexPage` / `EventPage` | Events of vendors and of the platform: promotions, trade fairs and meetings, other events, in any enabled language, with RSS and ICS feeds and maps ([15](15-events.md), `events` app) | the block library above, the launch countdown, structured dates, recurrence, location and coordinates |

**Home page in every active language (owner decision 2026-11-22).** At go-live the home page is
mandatory in every active language, even when it then links to content that exists only in another
language. The English-only home with an English fallback alias for the other languages (CMS.19) is
development behaviour only: a production site with an active language that lacks a translated home
fails the go-live checklist, and a system check errors where `LIVE_DATA` is on (SEO.8).

Events have their own page type, `EventPage`, in the `events` app ([15](15-events.md)). This
supersedes owner decision Q-61 for events, which had made them blog articles. There are still no
page types for tours, trails or packages: they are product categories (CAT.2) or article content.
The launch countdown block below is also available in `EventPage` bodies.

Taxonomy and vendor pages combine editorial content with catalog data: they are the SEO strong point
("browse by taxonomy term") and today they are fragmented across tags, categories and articles.
Taxonomy pages live on `/{taxonomy}/{term}/` (owner decision D-07, [03](03-catalog.md)); the
legacy `/tag-product/{slug}/` URLs answer 200 with a self-canonical at cutover and then move to
the new URLs with single-hop 301s in traffic-ordered batches (MIG.11).

The product grid block (CMS.10) lists products by category, taxonomy term, brand or vendor with
the CAT.8 listing query, so a grid and the matching listing page show the same products. It is a
separate row from the base block library (CMS.2), which does not wait for the catalog listings.
The editor picks one category, term, brand or vendor in a chooser and a limit from 1 to 24 (one
listing page); the grid shows the newest products as the listing's product cards and, unless the
editor turns it off, a "See all" link to the canonical listing page in the page's language. It is
offered in `HomePage`, `StandardPage`, `TermLandingPage`, `VendorLandingPage`, `BlogPostPage` and
`EventPage` bodies (owner request 2026-11-11: the same elements in every interface that has a
body); a grid with no public product is left out. The product cards block (CMS.11) is offered in
the same bodies. Both are placed from the product chooser, which searches by name (any language),
SKU, brand and vendor and filters by vendor, brand and category; it lists listed products only,
and a vendor member who reaches it sees only their own vendor's products.

**Help on every field.** Every panel, snippet field and StreamField block field an editor fills in
has a plain-language help text (what to enter, why it matters, an example or limit; what happens if
a required field is empty), translated into Italian. The rule is the "Field help" convention in
[01](01-stack-and-architecture.md#cross-cutting-conventions), enforced by ARC.30; events and CMS are
the first part of the ARC.31 backfill.

### Launch countdown block (CMS.9)

A StreamField block that announces a product launch, available in `HomePage`, `StandardPage`,
`BlogPostPage` and `EventPage` bodies ([15](15-events.md)).

| Field | Rule |
|---|---|
| `target` | Date and time of the launch, entered in the operator's time zone, stored in UTC |
| `heading`, `body` | Translatable text |
| `product` or `category` | Optional chooser, at most one of the two |
| `cta_label`, `cta_link` | CTA before the launch; the link defaults to the chosen product or category |
| `expired_text`, `expired_link` | Shown from the target on (default "Available now"); the link defaults to the product or category |

- **Server-rendered fallback**: the block renders the absolute date as
  `<time datetime="…">` text with the time zone name (for example "1 December 2026, 10:00 CET")
  and the CTA. It is complete and readable without JavaScript. From the target on, the server
  renders the expired state. A pure `countdown_state(target, now)` decides the state, and the
  anonymous page cache (SEO.6) never keeps a page with an active countdown past its target.
- **Progressive enhancement, CSP-safe**: the markup carries `data-countdown` and
  `data-target="<ISO 8601 UTC>"`; an external ES module of the theme (§14.5 of
  [14](14-frontend-themes.md)) adds the remaining days, hours and minutes and rewrites the absolute
  date in the visitor's time zone with `Intl.DateTimeFormat` in the page language. No inline
  script, no `style` attribute. The expired content is rendered server-side with `hidden` and
  revealed by the module at the target.
- **Accessibility (WCAG 2.2 AA)**: the counter is not an `aria-live` region and is never announced
  on each update; only the switch to the expired state is announced once, through the page's
  polite live region (4.1.3). Updates happen once a minute (no seconds), and a visible pause
  button stops them (2.2.2). No animation under `prefers-reduced-motion: reduce` (2.3.3). The
  remaining time is always shown next to the absolute date, so the information does not depend on
  the update.

### Image source, licence and credit (CMS.8)

Every image comes from a free-licence source that allows commercial use or is self-produced
(owner decision Q-63). Wagtail uses a custom image model, `MediaImage` (`AbstractImage`) in
`apps/core`, set as `WAGTAILIMAGES_IMAGE_MODEL` before any image exists, so CMS pages, product
images (CAT.4), vendor logos and banners share it. CMS.8 does not depend on ARC.15: the image
model and its validation work with local storage, and ARC.15 only moves the storage backend to
object storage later:

| Field | Rule |
|---|---|
| `licence` | Required, from the staff-editable `ImageLicence` allow list (audited). Seeded: `own-work` (operator), `vendor-supplied` (a vendor or its supplier feed, under the vendor contract), `written-permission`, `CC0-1.0`, `CC-BY-4.0`, `CC-BY-SA-4.0`. Each entry has a licence URL and an `attribution_required` flag; non-commercial (NC) and no-derivatives (ND) licences are never allowed |
| `source_url` | Required except for `own-work` and `vendor-supplied` |
| `author` | Required: the author or rights holder to credit |
| `credit_text` | Optional override of the generated credit line |
| `permission_ref` | Required for `written-permission`: reference to the stored permission document |

- An upload, in the Wagtail admin, the vendor area or a service, without the required fields is
  refused. Supplier imports (ING) set `vendor-supplied`, the vendor as author and the product URL
  as source. Images migrated from the legacy site without known metadata get a staff review list
  and cannot be chosen for new content until they are classified.
- Where the licence requires attribution, the `image_credit` component renders the credit
  (author, licence with link, source) in the image's `<figcaption>`. Images with no caption area
  (hero, banners, product cards) are credited in an "Image credits" disclosure at the end of the
  page.

### Images per locale (D-18)

Images are language neutral by default (spec 09 §9.2). With wagtail-localize (I18N.3), image fields
on page models are declared overridable (`SynchronizedField(..., overridable=True)`) and image
chooser blocks in StreamField stay overridable segments, so a translator can replace an image for
one locale while the other locales keep the source image. Alt text and captions are translatable
segments with EN fallback. A gallery block marks each image as neutral or dedicated to one language
and applies the same replacement rule as product images: a language with at least one dedicated
image shows only those, otherwise the neutral ones.

### Technical SEO (`seo` app)

```python
def product_jsonld(product, lang) -> dict
    # Product + Offer (VAT-inclusive price for the default country) + brand + gtin/mpn
    # gtin and mpn from the product fields, never the vendor SKU (Q-33); no price in the Offer
    # for on_request and catalog_only products (Q-31)
    # + isRelatedTo (and sector-specific properties, if configured) + shippingDetails + hasMerchantReturnPolicy
    # + aggregateRating (verified reviews only)
def breadcrumb_jsonld(obj, lang) -> dict
def robots_meta(request, obj) -> str            # noindex on 404, every internal search page (SEO.7), pagination beyond a threshold
def sitemaps() -> dict[str, Sitemap]           # per language and type; excludes fallbacks;
    # products and taxonomy terms listed on the URL of their current mode (Q-91, D-07, MIG.11)
def llms_txt(lang) -> str                       # generated from vendors, brands and taxonomy terms, key pages, event feeds
def event_jsonld(page, lang) -> dict | None     # schema.org Event with Place, PostalAddress, GeoCoordinates (spec 15, EVT.10)
```

### Structured data graph (SEO.7)

Every public page carries ONE JSON-LD block (`<script type="application/ld+json">`) holding a
schema.org `@graph`, built by one builder in the `seo` app (`page_graph(request, obj, lang)`).
The per-type functions above return graph nodes, not separate scripts. Nodes have stable `@id`s
(the canonical URL of the thing plus a fragment, for example `/it/shop/<vendor>/#organization`)
and reference each other by `@id`, so one entity is described once per site and linked
everywhere:

- `Organization` for the platform operator (from `current_operator()`), with logo, legal name,
  VAT ID and contact point; `WebSite` with a `SearchAction`; every page's `WebPage` (or the
  subtype `CollectionPage`, `ProfilePage`, `ItemPage`, `AboutPage`), its `BreadcrumbList` and
  primary image.
- Vendors as `Organization` nodes on their storefront, used as `seller` in every `Offer`;
  shared `MerchantReturnPolicy` and `OfferShippingDetails` nodes per vendor.
- `Product` with `Offer` or `AggregateOffer` (variants), `brand`, `gtin`/`mpn`, ratings from
  verified reviews only; listings and taxonomy pages as `CollectionPage` with an `ItemList`.
- Blog: `BlogPosting` with `author` pointing to a `Person` node (`ProfilePage` on the author
  page, CMS.3), `publisher` pointing to the operator `Organization`; events as `Event` (spec 15).
- Language: `inLanguage` on every node whose schema.org type has it (the `CreativeWork` nodes
  such as `WebPage`, `WebSite`, `BlogPosting`, `FAQPage`, and `Event`), never on a type that
  lacks it (`ItemList`, `Organization`, `Product`, SEO.16); the text in the page language only,
  never a fallback in another language; no node for content that is not published in that
  language.

**Widgets feed the graph (owner, 2026-11-09).** Every block or widget that shows a list of
things on a page adds to the page's `@graph`, instead of being invisible to it: the product grid
(CMS.10), product cards (CMS.11), related and compatible products, "other sellers" (CAT.15),
event lists, blog post lists and vendor lists. The contract: each such StreamField block or
template widget implements `graph_nodes(context) -> list[dict]` and returns one `ItemList` with
a `name` (the block heading in the page language), `numberOfItems` and ordered `ListItem`s
(`position`, `item` = the `@id` of the product, event, post or vendor page, plus `name`, `url`
and `image`). Full `Product` nodes appear only on the product's own page; a list item references
it and never repeats offers, so a page with three widgets and twenty products stays small. On
listing pages the page node points at the first list through `mainEntity` (it is the page's main
content); other lists stay in the same `@graph`, found by their `@id`, and are not linked through
`hasPart`, which only takes a `CreativeWork` (SEO.16, from the schema.org validator, 2026-11-25). The same product in two widgets is one `@id`, listed in each.
Hidden, unpublished or other-language items never appear.

**Every page type has a graph (owner, 2026-11-09).** The table below is the coverage SEO.7 must
reach; a test walks every registered page type and URL pattern and fails when one renders no
graph.

| Page | Page node | Main content |
|---|---|---|
| Home | `WebPage` | named `ItemList`s from its blocks, in the same `@graph` |
| Product | `ItemPage` | `Product` or `ProductGroup` with offers |
| Category, term, brand listing | `CollectionPage` | `ItemList` of product `@id`s (`mainEntity`) |
| Vendor storefront | `ProfilePage` | vendor `Organization` + `ItemList` of its products |
| Search results | `SearchResultsPage` | `ItemList` of mixed results (products, events, posts, vendors), each item referencing its page `@id` |
| Event | `WebPage` | `Event` (spec 15) |
| Event index and calendar | `CollectionPage` | `ItemList` of event `@id`s |
| Blog index, author page | `CollectionPage`, `ProfilePage` | `ItemList` of posts; `Person` |
| Blog post | `WebPage` | `BlogPosting` |
| Standard, legal, about, contact | `WebPage`, `AboutPage`, `ContactPage` | operator `Organization` with `contactPoint` on contact |
| Cart, checkout, account, Manager | none | not public, `noindex`, no graph |

**Search results are not indexed.** Internal search pages are `noindex, follow` in every case
(Google asks sites to keep search result pages out of the index); they still carry the graph,
for AI agents and other machine readers, and the `WebSite` `SearchAction` points to them. This
replaces the legacy rule "indexable when it has results". Before go-live, MIG.11 lists the legacy
search URLs that received search-engine traffic (from the access-log hit counts of MIG.1); a
query with real traffic becomes a curated landing page (CMS.4 term landing or a category) and its
legacy search URL redirects there, so the traffic is kept without indexing search pages.
Pagination: page 2 and beyond of a listing is indexable with its own canonical and the same graph
shape, its `ItemList` holding only the items of that page with their absolute `position`.

**Product node (SEO.1 inside the SEO.7 graph), from a review of the legacy product JSON-LD
(2026-11-09).** The legacy page already has a linked `@graph` with `Product`, `Offer` with a
VAT-inclusive `UnitPriceSpecification`, a `MerchantReturnPolicy`, `Brand`, breadcrumbs,
compatibility links (`isAccessoryOrSparePartFor`, `isRelatedTo`) and per-country
`OfferShippingDetails`. Keep all of that, and fix or add:

- **Keep and improve:** compatibility and related links from the taxonomy (the strongest part
  of the legacy data); the type of a compatibility target is configurable per taxonomy (a
  vertical maps its targets to a fitting schema.org type, otherwise `Product`).
- **Seller:** the `Offer.seller` is the vendor's `Organization` node, never the operator (the
  legacy graph names the site's own organization, which is wrong for a marketplace); the operator
  stays the `WebSite` publisher.
- **Brand and manufacturer as shared linked entities (owner, 2026-11-09):** the same article
  sold by several vendors must point to the SAME brand and manufacturer nodes, so search engines
  and AI agents see one brand with many offers, not many unrelated products. `brand` references
  the site-wide `Brand` node (`@id` = the brand listing page URL + `#brand`; the brand page is the CAT.8 brand listing at `/brand/{slug}/`) with `name`, `logo`,
  `url` (official site), `description` in the page language and `sameAs` (Wikidata item,
  Wikipedia, official profiles); `manufacturer` references an `Organization` node when the maker
  differs from the brand. Products from different vendors with the same GTIN, or brand + MPN
  (Q-33, CAT.15), share the brand and manufacturer `@id`s and carry the same `gtin`/`mpn`; each
  vendor page keeps its own `Product` and `Offer` (seller = that vendor). The "other sellers"
  block (CAT.15) lists the other vendors' pages; their offers are not copied into this page's
  graph. Data from CAT.20.
- **Vendor role (SEO.10, owner 2026-11-13):** a vendor is a producer or a reseller of a product (vendor default, per-product override; blank means unknown). The vendor is always the offer's `seller`, in every role. `brand` is always the CAT.20 Brand when the product has one, so the same GTIN gives the same brand `@id` on every vendor's page; a producer vendor is the `brand` only as a fallback, when no CAT.20 Brand exists. `manufacturer` is the CAT.20 Manufacturer when set and wins; a producer vendor is the `manufacturer` only when CAT.20 has none. A reseller or an unknown role takes `brand` and `manufacturer` from CAT.20 only, and with an unknown role the vendor is never named as `manufacturer`.
- **Identifiers:** `gtin` (8/12/13/14 by length) and `mpn` from the product fields (CAT.14),
  `productID` with the internal `public_id`; `sku` stays the vendor SKU label. The legacy data
  has none of the first three, and they are what Google and comparison engines match on.
- **Physical data:** `weight`, `depth`, `width`, `height` as `QuantitativeValue` with UN/CEFACT
  unit codes from the CAT.12 fields; `material`, `color`, `pattern`, `size` and other filterable
  attributes as the matching properties or `additionalProperty` (`PropertyValue` with
  `propertyID`), only when the product has them; `countryOfOrigin` when known.
- **Variants:** a product with variants is a `ProductGroup` with `productGroupID`, `variesBy` and
  `hasVariant`; each variant is a `Product` with its own `sku`, `gtin`, image and `Offer`
  (Google's variant structured data). The legacy page has no variant markup.
- **Offer:** `price` and `priceCurrency` on the `Offer` plus the VAT-inclusive
  `priceSpecification`; `availability` from stock; `priceValidUntil` only when a sale price has an
  end date (never a made-up date); `itemCondition` once.
- **Shipping:** compact `OfferShippingDetails` per shipping zone and service, not per country
  (the legacy page has 56 of them in about 100 KB of JSON-LD); countries grouped in one
  `DefinedRegion` list per rate; handling time from the vendor's dispatch settings and VEN.20
  closures; the full matrix goes to the Merchant feed (SEO.3/SEO.4), not into every page.
- **Returns:** one `MerchantReturnPolicy` node per vendor, with `applicableCountry` and
  `returnPolicyCountry`, referenced by `@id`. The return-policy country is the vendor's, never the
  operator's (owner decision 2026-12-07, SEO.36): the country of the vendor's approved return
  policy, else the vendor's own country; with neither, the property is left out.
- **Reviews:** `aggregateRating` and up to five `review` nodes from verified purchases only
  (CMS.6); none until reviews exist (the legacy page has none).
- **Images:** every `ImageObject` with `contentUrl`, size, caption in the page language and the
  licence fields from CMS.8 (`license`, `acquireLicensePage`, `creditText`, `creator`,
  `copyrightNotice`), which Google shows as "Licensable" on image results.
- **Page context:** `ItemPage` with `inLanguage`, `dateModified`, `primaryImageOfPage` and
  `breadcrumb`; `WebSite` with `SearchAction` (both missing on the legacy page).
- **Drop:** audience and size fields filled with defaults, and any property without a real value
  in the catalogue.
- **Budget:** the JSON-LD of a product page stays under 30 KB; a test fails above it.

**Safe output.** The graph carries vendor- and staff-entered text (names, headings, captions,
brand descriptions), so the block is rendered only through one helper that escapes like Django's
`json_script` (`<`, `>`, `&`, U+2028, U+2029); no template writes JSON-LD by hand. The block is
`<script type="application/ld+json">`, which the CSP does not execute and the csp_lint exception
from THM.3 already allows. SEO.7 also moves the existing JSON-LD (THM.3, EVT.10 `event_jsonld`)
into the graph, so a page has exactly one block.

JSON-LD is the only format (no microdata or RDFa, which Google and other consumers do not need
in addition). GraphQL is not used for SEO: search engines and AI crawlers read JSON-LD, sitemaps,
feeds and `llms.txt`; machine clients use the REST API and the MCP server. A GraphQL API would
add a second API surface (query cost limits, its own permission layer) for no current consumer.

### Feeds and Merchant

```python
def feed_pairs() -> list[FeedPair]               # enabled (target country, language) pairs (SEO.20)
def merchant_items(pair: FeedPair) -> Iterable[MerchantItem]
    # one item per listed offer (a product, or each listed variant) the vendor sells and ships to
    #   pair.country, with a published text in pair.language
    # offer_id = legacy_wp_id if present (continuity of Merchant history), otherwise mpmv-<public_id>
    # feed_label = pair.country; content_language = pair.language
    # external_seller_id = the vendor's public id (never a pk, never a name)
    # price = the gross price checkout charges a consumer in pair.country for this vendor (the
    #   TAX.12 engine with the destination forced to pair.country), in the price's own currency;
    #   never one operator-country price for every feed
    # shipping = pair.country only, gross, what checkout charges for this product alone at its own
    #   weight (SHP.11 quote; postal-code group or area where it differs), never a band's top weight
    # link = the product URL under pair.language, plus ?country=XX only when the gross price differs
    #   between the feed's countries (D-57), plus the variant
    # Google category: product → category → vendor → default
    # g:gtin and g:mpn + g:brand of the real manufacturer (Q-33, CAT.20), never the vendor SKU;
    #   identifier_exists = no only when the product has neither
    # left out: on_request and catalog_only (Q-31), categories Google bans, countries where the
    #   product is restricted, no shipping or no price for pair.country, cover image under 500x500
def sync_merchant() -> SyncReport                # Merchant API, every enabled pair, delta, no mass deletion
def meta_catalog_feed(lang) -> Response          # Meta Commerce feed
```

#### Google Merchant feed per country and language (owner decisions 2026-12-07)

**Status.** SEO.3 slices 1 and 2 are built and stay open: PR #1223 (item engine, service, XML per
language, exclusions, identifiers, shipping entries) and PR #1238 (images and one item per
variant with `item_group_id`). Their price follows the operator's country for every language;
the owner did not approve that, and SEO.21 replaces it. Nothing is routed or submitted to Google
until SEO.29 passes. The Merchant API (SEO.24) is the only delivery path to Google: there is no
public XML route for Google and Google never fetches a file. The XML writer stays as a staff
preview and as the base of the Meta feed (SEO.4). No Merchant Center feed URL is registered
today (PR #1242 is unmerged), so nothing keeps `feeds/google-<lang>.xml` alive "for
compatibility". The remaining work is SEO.20 to SEO.35 (§10.3).

| PR | Fate under these decisions |
|---|---|
| #1198 (SHP.11, gross per-country shipping) | Survives: SEO.21 needs it. Its engine and gross step stay; its output becomes the per-item `shipping` attribute at the product's own weight (owner, 2026-12-07), not one entry per weight band |
| #1223 (SEO.3 slice 1) | The item engine and the XML writer survive; its operator-country price and per-language scope are replaced by SEO.21 |
| #1238 (SEO.3 slice 2) | Survives: cover images, one item per variant with `item_group_id` |
| #1242 (SEO.3 slice 3) | The Google route `feeds/google-<lang>.xml` and its cache are dropped (the Merchant API is the only path; the XML stays a staff preview and the Meta base). Its sale logic moves to SEO.26. Its SEO.19 report card stays, per (country, language) pair, and depends on SEO.21 instead of SEO.3 |

Merge order: this PR first; #1242 is rebased and reworked after it (it edits the same SEO.3 and
SEO.4 rows and the backlog, so a conflict is certain otherwise).

**Decisions** (each one an owner decision of 2026-12-07):

1. **One feed per (target country, language) pair.** Each item's price is the gross price that
   checkout charges a consumer in that country for that vendor: an OSS vendor's price carries the
   destination country's rate, a domestic-only vendor's price its own country's rate, a flat-rate
   or exempt vendor's price no VAT (TAX.12, the vendor's own regime; the platform is not the
   seller). It is never one operator-country price reused for every feed. In the Merchant API a
   product is keyed by offer id, feed label and content language: the feed label is the country
   code, and the data source targets that one country
   ([feed labels](https://support.google.com/merchants/answer/14994087),
   [countries](https://support.google.com/merchants/answer/14991840),
   [API data sources](https://developers.google.com/merchant/api/guides/data-sources/api-sources)).
   The landing page and checkout are in the feed's language
   ([languages](https://support.google.com/merchants/answer/160637)), so a language feed lists
   only products with a published text in that language (D-18 bis; the I18N.21 primary-language
   fallback is not a landing page), and a gated language (I18N.19) cannot be a feed language.
2. **The platform owner chooses the pairs** in the marketplace configuration of the Manager
   (ARC.24 flow: dry-run preview, step-up, new version, AuditLog). The proposed defaults: for each
   active shipping destination country (a country at least one active vendor method ships to),
   the pair with that country's own language when it is one of the site's enabled languages, on;
   plus the pair with English, off. A country whose language is not a site language gets only
   the English pair, off. The default is one language per country; for a multilingual country
   (for example BE, CH or LU) staff add the other language as a further pair. Destination
   countries outside the EU (CH, GB, NO, US) have no price rule in spec 05 yet (no EU VAT,
   import VAT, IOSS, UK VAT): v1 pairs are EU countries only (owner, 2026-12-07, **D-59**): a non-EU country is not selectable until a per-country price rule exists. The page shows the estimated offer count (listed offers × enabled
   pairs) against the Merchant Center account's product quota, which staff enter from the account
   ([limits](https://support.google.com/merchants/answer/16564100)), with a warning near the quota.
3. **One Merchant Center Marketplace account, multi-seller.** Every offer carries
   `external_seller_id` = the vendor's public id: stable, the same in every country and language,
   never a primary key or a name
   ([marketplaces](https://support.google.com/merchants/answer/6363319),
   [multi-seller accounts](https://support.google.com/merchants/answer/15108683),
   [external_seller_id](https://support.google.com/merchants/answer/11537846)). The platform
   submits every offer; vendors never submit. The conversion of the account to a Marketplace
   account is requested from Google: an ops step, not code (SEO.29). That the platform submits
   every offer and that account-level shipping cannot vary per vendor are Google policy claims,
   to be checked at the STAGE validation (SEO.29).
4. **Currency.** An item is submitted in the currency checkout charges for it. Today that is EUR
   for every vendor (until a multi-currency decision exists).
   Once a vendor prices in another currency (for example HUF), its items are submitted in that
   currency and Google converts the amount for shoppers in the target country
   ([currency conversion](https://support.google.com/merchants/answer/7055540)); the indicative
   EUR conversion shown for information is never submitted. Google then expects the landing page
   and the checkout to show the submitted currency, so when a multi-currency decision exists, a
   vendor's items are submitted in its currency only once checkout charges in it; until then
   that vendor's items stay out of every feed. Which national price rules apply to a converted price
   is checked at the STAGE validation (SEO.29).
5. **Comparison shopping service in the EEA.** The CSS is checked in Merchant Center when the
   account is set up; the default is Google Shopping
   ([CSS in Europe](https://support.google.com/merchants/answer/15625414)). Ops note, no code.
6. **Automatic item updates are turned off** in the account
   ([automatic item updates](https://support.google.com/merchants/answer/3246284)): the feed
   price comes from the tax engine, never from a crawl. Ops step, checked by SEO.29.
7. **The landing URL fixes the country and the language, never IP or geolocation**
   ([landing page](https://support.google.com/merchants/answer/4752265),
   [pricing policy](https://support.google.com/merchants/answer/9158778)). The product page
   renders the URL country's price for every visitor and crawler, in the HTML and in the
   schema.org `Offer` (SEO.22). A URL country beats every estimate of TAX.12, including a future
   geolocation header; the one exception is the opted-in business net view (TAX.12), which needs
   a signed-in, verified buyer and never applies to a crawler. The URL form (query parameter or
   path segment, and its effect on the SEO.6 page cache) and how the URL country relates to the
   session's remembered delivery country were settled by the owner on 2026-12-07 (**D-57**,
   simplified): the landing URL carries `?country=XX` only when the item's gross price differs
   between the feed's countries (a vendor charging destination VAT); a vendor with one gross
   price everywhere gets the plain language URL. The parameter changes only the price shown on
   that page view: no session write, no cache allow-list; a URL with the parameter is not cached
   (the SEO.6 cache bypasses query strings).
8. **Variants.** Each variant item links to the product page with that variant preselected (the
   URL carries the variant's public id), so the landing price, availability and
   `Offer` match the item.

**Google rules the feed follows** (checked against the linked pages on 2026-12-07; help pages
change, so each row re-checks its pages before building):

- **Merchant API only.** Data goes in through the Merchant API; the Content API for Shopping
  shut down in August 2026 (to be checked at SEO.29: quote the exact sentence with the date from
  [Merchant API](https://support.google.com/merchants/answer/16493611),
  [products](https://developers.google.com/merchant/api/guides/products/add-manage)). One primary
  API data source per enabled pair.
- **Refresh within 30 days.** A product not refreshed for 30 days expires, so the sync re-sends
  every listed offer in a weekly full resend even when nothing changed; the nightly run sends
  only items whose content hash changed (owner decision 2026-12-07)
  ([products](https://developers.google.com/merchant/api/guides/products/add-manage)).
- **Status reported to staff.** The sync subscribes to product status change notifications and
  reads the item-level issues; staff see disapprovals and demotions per vendor and an alert
  fires on account-level issues
  ([notifications](https://developers.google.com/merchant/api/guides/accounts/notifications),
  [item issues](https://developers.google.com/merchant/api/guides/products/list-products-data-issues)).
- **Price.** EU prices include VAT and match the landing page and the checkout; the checkout
  never charges more than the item says ([price](https://support.google.com/merchants/answer/6324371),
  [pricing policy](https://support.google.com/merchants/answer/9158778)). Until SEO.26, the item's
  price is the unit price checkout charges today, so a sale that checkout does not apply yet is
  not submitted.
- **Shipping per offer per country.** The feed shows what checkout charges (owner decision
  2026-12-07). Each item carries the `shipping` attribute for its own country, gross, priced at
  the product's own weight (and per postal-code group or area where it differs): for a given
  product and destination the value equals the checkout quote for that product alone, never the
  top weight of a band (SHP.11, PR #1198); account-level shipping
  cannot model per-vendor rates in a multi-seller account
  ([shipping](https://support.google.com/merchants/answer/6324484)). A vendor with no method to
  the pair's country has no item in that feed. Postcode areas a vendor does not serve or quotes
  only cannot be expressed per item; the feed report lists them. So do VAT-exempt or special
  territories inside a country (for example Livigno, Büsingen, the Canary Islands, as #1198
  splits Northern Ireland): one pair per country cannot price them, so such postcodes are not
  covered per item and the report lists them.
- **Availability.** `availability` follows stock: in stock when the offer (product or variant)
  has stock or is orderable under the vendor's stock rule, out of stock otherwise, and the
  landing page shows the same stock state for the variant in the link.
- **Landing parity.** Items whose price differs by country always link with `?country=XX`; an
  item with the plain URL has the same gross price everywhere, so a crawl without the parameter
  sees the item's price. Checkout prices by the delivery address: Google's rule that checkout
  never charges more than the item says is therefore guaranteed only for a buyer whose delivery
  country is the feed's country.
- **Sale price.** `sale_price` with the full price in `price`, both prices shown on the page and
  in the structured data, and the struck price set by the EU Omnibus rule (the prior price is the
  lowest price of the previous 30 days, CMP.6, PRM.15; the rule sets no maximum length for a
  sale). Whether Google limits the length of a sale or of `sale_price_effective_date` is to be
  checked at SEO.29 against the pages below, quoting the sentence; until then no length cap is
  assumed
  ([sale price](https://support.google.com/merchants/answer/6324471),
  [sale annotations](https://support.google.com/merchants/answer/9017019),
  [effective date](https://support.google.com/merchants/answer/6324460)).
- **Left out of the feed:** on-request and catalogue-only items (Q-31; an item needs a price and a
  working buy button); categories Google bans from Shopping, for example a category Google bans; and, per
  country, items restricted in that country. Staff set both on a category or a product, audited
  ([Shopping policies](https://support.google.com/merchants/answer/6150006),
  [restricted products](https://support.google.com/merchants/answer/6150100),
  [availability](https://support.google.com/merchants/answer/6324448)).
- **Unit pricing.** Goods sold by volume or weight carry `unit_pricing_measure` and
  `unit_pricing_base_measure`, and the product page shows the unit price
  ([unit pricing](https://support.google.com/merchants/answer/6324455)).
- **Images.** From 31 January 2027 an item image must be at least 500×500 pixels (date and size
  to be checked at SEO.29: quote the sentence of the page below); a product whose cover is smaller
  stays out and is reported ([image](https://support.google.com/merchants/answer/6324350)).
- **Identifiers of the real manufacturer.** GTIN, MPN and brand are those of the company that
  made the item (CAT.14, CAT.20, CAT.23), never the brand of the product it fits and never the
  vendor SKU; `identifier_exists` is `no` only when no identifier exists
  ([GTIN](https://support.google.com/merchants/answer/6324461),
  [identifier_exists](https://support.google.com/merchants/answer/6324478),
  [compatible products](https://support.google.com/merchants/answer/7052112)).

**Operations (no code; SEO.29 runbook):** request the Marketplace account conversion; check the
CSS; turn automatic item updates off; set the base return policy per country (14 days, return
shipping paid by the vendor, free returns) and check the per-vendor exception policies SEO.30 syncs
([return policies](https://support.google.com/merchants/answer/14011730), decided in **D-58**); enter the account's product quota on
the pairs page.

### Analytics and consent

- **Provider-neutral** (owner decision 2026-11-16): the platform is generic, so analytics sits
  behind an `AnalyticsProvider` interface, the same pattern as `ConsentProvider`. A provider
  declares: its client snippet and config; the CSP sources it needs (`script-src`, `connect-src`,
  `preconnect`); the e-commerce event mapping (product view, cart update, checkout start,
  purchase); optional server-side purchase sending; whether it is consent-free-capable; and its
  consent category. Providers are selected per environment in operator settings. None, one or
  several can be enabled at once, for example during a switch from one to another. STAGE has none
  by default (no tracker, no request).
- **Built-in providers.**
  - **Matomo**, the default for this operator (replacing Google Analytics). It is the operator's
    own instance on a separate domain; its URL and site id are `PlatformOperator` or settings
    values per environment. It is cookieless (`disableCookies`), uses IP anonymisation (2 bytes),
    shares no cross-site data and can be proxied first-party. It is consent-free-capable: under counsel's
    conditions (2026-11-17, see Consent below) it runs without consent on the languages the
    operator enables. Events map to Matomo
    e-commerce tracking (`setEcommerceView`, `addEcommerceItem` with
    `trackEcommerceCartUpdate`, `trackEcommerceOrder`); the server-side purchase uses the HTTP
    tracking API with a `token_auth`.
  - **Google Analytics 4**, for operators who prefer it. It always needs consent and uses
    Consent Mode v2. Its measurement id and the API secret for server-side purchases (Measurement
    Protocol) come from settings and the environment, never from the repository. Its CSP sources
    are added only while it is enabled.
- **Tracker delivery.** Where the provider allows it, the recommended default is a first-party
  proxy under the site's own path, so no third-party host appears in the page; the alternative is
  loading from the provider's host, allowed in CSP `script-src` and `connect-src` with a
  `preconnect` hint. The proxy forwards only the tracker script and the collection endpoint to the
  one configured host (no open proxy; the SEC.9 rule against private addresses applies). It
  forwards no cookies, no authorisation headers and no full client IP: the IP is anonymised
  (2 bytes) or omitted, with the provider's own anonymisation as a second layer. The CSP stays
  strict either way (no `unsafe-inline`, SEC.3); every allowed host is a per-environment setting,
  never a wildcard. A disabled provider adds no CSP source and no script.
- **Server-side purchase.** Sent through the provider's API, so it survives blockers and a closed
  tab, but only when the order's session recorded analytics consent (or, for a consent-free-capable
  provider running consent-free on the order's language, always unless the visitor opted out). Every provider secret
  (Matomo `token_auth`, GA4 API secret) is a per-environment secret taken from the environment:
  never in the repository, the logs, the `AuditLog` or the `PlatformOperator` admin in clear text.
  A minimal internal dashboard (conversion, sales per vendor) stays.
- **Rules for every provider.** The consent gate, the no-personal-data rule and, per the garage
  rules of [17](17-garage-fitment.md), no make, model or year in events, and the secret rules
  apply to each enabled provider.
- ⚖️ **Consent (counsel 2026-11-17, owner decision 2026-11-17).** Under the Italian Garante cookie
  guidelines (2021) and EDPB Guidelines 2/2023, first-party aggregate analytics may run without
  consent only when all of these hold. Consent-free mode refuses to start unless they do:
  - **Truncated IP before any processing.** The first-party proxy is mandatory in consent-free
    mode, so the provider only ever receives the truncated IP (2 bytes), and the daily visit
    fingerprint is computed on it, never on the full IP.
  - **No persistent identifier.** No tracking identifier is stored on the device (no tracking
    cookie, no localStorage id). The only thing stored is the visitor's opt-out, a strictly
    necessary refusal flag in the existing consent store, holding the refusal alone and no
    identifier. The fingerprint salt changes every 24 hours, and the fingerprint is never stored in
    clear or linked to an account.
  - **No order number.** E-commerce events carry an anonymous per-order code, never the order
    number or any personal data. The code is random per order, generated once and stored with the
    order: it is not a hash of the order number or id, not derivable from them, and never reused.
    The server-side purchase is never sent after an opt-out.
  - **Opt-out and notice.** An opt-out control is always reachable from the cookie policy, and
    the privacy and cookie notices state:
    - the purpose (aggregate statistics only, no advertising or profiling);
    - the technical setup;
    - the legal basis (art. 122 Codice privacy and art. 5(3) ePrivacy for the device access; art.
      6(1)(f) GDPR for the processing);
    - the controller, and the hosting provider as processor (art. 28) when a third party hosts
      the analytics server (this operator hosts it itself, so there is none);
    - 13 months' retention of raw visit data, after which only irreversible aggregates remain.

  The rules of the visitor's country apply (DE § 25 TDDDG, FR CNIL, ES LSSI art. 22.2). The
  operator therefore enables consent-free mode **per language**, a practical approximation of the
  visitor's country (no geolocation). The page language decides in the browser. For the
  server-side purchase, the order's language decides.

  The instance-side conditions are the operator's Matomo settings, not our code:
  - the daily salt;
  - the fingerprint never stored;
  - 13 months' retention, then deletion or irreversible aggregation;
  - IP anonymisation as a second layer.

  They are verified and recorded on a go-live readiness checklist before consent-free mode is
  switched on (MIG.9). This operator's choice is every
  language except German: `/de/` pages keep the analytics consent gate through the
  `ConsentProvider` (D-10). GA4 is never consent-free.
- **Consent Mode v2** applies to GA4 and to any Google advertising or Merchant tags that remain.
  The Merchant Center feeds are not removed.

### Reviews

- Product reviews from **verified purchases** + reviews imported from suppliers (with declared
  origin and original date, as today). Staff moderation, vendor reply.
- Review transparency (Omnibus directive): explain how reviews are verified.
- The full design (review kinds, rules, moderation, vendor trust badges, buyer consent, structured
  data rules) is the D-37 proposal in [16](16-trust-community.md); it is under review.

### AI channels

1. **MCP server for management** (P2): thin adapter over the services, authenticated as a scoped
   `ApiClient`.
   - Read tools: search products, translation status, simulate VAT or shipping, import reports,
     late orders, open quotes.
   - Mutating tools only with dry-run and diff; execution after human confirmation; every call audited.
   - Replaces the legacy diagnostic and fix scripts and the current "AI + API route + ad hoc script" flow.
   - Product and feed texts are **untrusted input** (prompt injection): never execute instructions
     contained in the data.
2. **Agent-readable catalog** (P2): generated `llms.txt`, complete JSON-LD, up-to-date feeds,
   read-only public catalog API (search by taxonomy term).
3. **Agentic commerce** (P3): protocols such as the Agentic Commerce Protocol (Stripe and OpenAI) or
   browser-side WebMCP. To be evaluated once the protocols stabilize. The service architecture and
   the use of Stripe make them one more adapter, not a rewrite.

### Performance

Anonymous page cache (invalidated on publish), responsive images (WebP/AVIF, `srcset`),
minimal CSS and JS, Core Web Vitals budget defined before the frontend (LCP < 2.5 s on mobile 4G).

### Frontend theme

The public frontend is rendered by themes: a vertical-neutral `base` theme plus vertical themes,
with design tokens, template overrides, CSP-safe components and WCAG 2.2 AA rules. See
[14](14-frontend-themes.md); the former CMS.7 row is split into THM.1 to THM.10 there.

## 10.3 Tasks

| ID | Micro-task | Pri | Hours | Depends on | Done when |
|---|---|---|---|---|---|
| CMS.1 | Wagtail: site, locales, base page types, per-language navigation and footer | P1 | 8 | ARC.3 | Home and static pages in every configured language |
| CMS.2 | Reusable StreamField blocks (hero, CTA, FAQ, choosers) | P1 | 8 | CMS.1 | An editor builds the home page without code |
| CMS.10 | Product grid block (StreamField): products by category, term, brand or vendor, using the CAT.8 listing query | P1 | 3 | CMS.2, CAT.8 | An editor places a product grid filtered by a term on a page and it renders the CAT.8 results |
| CMS.3 | Blog with scheduling, author, product/term/vendor chooser; authors (owner decision 2026-11-09) as translatable snippets with name, photo, job title, `sameAs` profile links and a bio translated per language (hidden while untranslated, never shown in another language), a public author page per language listing their articles; schema.org `Person` with a stable `@id` (author page URL + `#person`) as the `mainEntity` of the author page's `ProfilePage`, every `BlogPosting` `author` pointing at it | P1 | 8 | CMS.2 | Migrated article published; the author page and the article carry `ProfilePage`/`Person` and `BlogPosting` JSON-LD validated by tests |
| CMS.4 | TermLandingPage and VendorLandingPage | P1 | 10 | CMS.2, CAT.8 | A term page with its products |
| CMS.5 | Versioned LegalPage + VendorRecruitmentPage (plans, FAQ) leading to the VEN.22 application form | P1 | 6 | CMS.1, VEN.5 | Legal page versions kept per language, so a translated legal page has its own version and effective date (Q-42); the recruitment page shows the plans and links to the application |
| CMS.8 | Image source, licence and credit: custom Wagtail image model `MediaImage` in `core` with licence, source, author, credit and permission fields, staff-editable `ImageLicence` allow list seeded per §10.2, upload validation in admin and services, `image_credit` component and per-page image credits disclosure, review list for migrated images without metadata; works with local storage, ARC.15 later moves only the storage backend | P1 | 5 | CMS.1 | An upload without licence or author is refused; an NC licence cannot be added to the allow list; a CC BY image shows its credit in the caption, a CC BY hero in the page credits disclosure; a CC0 image shows none; `WAGTAILIMAGES_IMAGE_MODEL` points to `MediaImage` before CAT.4 |
| CMS.9 | Launch countdown StreamField block: fields per §10.2, `countdown_state` pure function, server-rendered absolute date and expired state, page cache capped at the target, CSP-safe ES module with visitor time zone, minute updates and pause button, single polite announcement at expiry | P1 | 4 | CMS.2, THM.4 | Without JavaScript the block shows the absolute date and the CTA; with it the remaining time updates once a minute in the visitor's time zone and the pause button stops it; after the target the server and the module both show the expired text and link; no `aria-live` on the counter; no CSP violation and no axe violation on a page with the block |
| CMS.11 | Reusable product card block on every page type (owner decision 2026-11-09): one `product_cards` StreamField block (one or more chosen products, optional heading, layout grid or row) offered in the home, standard, landing and blog bodies through a shared block registry; shows published products in the page language only, the price as TAX.12 displays it (MQ-12: VAT-inclusive at the destination rate, net only for business buyers who opt in) (no price for `on_request` and `catalog_only`), hides a retired product, implements the SEO.7 `graph_nodes(context)` contract (a named `ItemList` of product `@id`s); the landing bodies get the block when CMS.4 lands; migration of the existing page bodies | P1 | 6 | CMS.3, CMS.4, CAT.8, TAX.12 | The same block works on all four page types; a retired or unpublished product disappears from every page without editing it; an `on_request` product shows no price; `graph_nodes` returns a named `ItemList` whose items are product `@id`s without offers |
| CMS.12 | Server-side rich-text sanitiser (SEC.5 hostile-input findings F1 and F2, proposed on PR #166, registered by coherence check 7): every rich-text write that does not come from the editor (import, seed, API, MIG.7) goes through one sanitiser built on the editor's feature allow-list, so only allowed elements and attributes are stored; the editor opens any stored rich text, including HTML it did not write | P1 | 4 | CMS.2 | Rich text written outside the editor is stored with only allowed elements and attributes and renders no active markup; the editor opens a page whose stored rich text holds an element it would not write; the F1 and F2 strict xfails in `tests/integration/test_hostile_input_outputs.py` pass and their marks are removed |
| CMS.13 | Editor-built form pages on Wagtail's `FormPage` (owner decision D-36, unscheduled): an editor builds a form page without code; the spam check is Turnstile through `CaptchaVerifier`, submissions are readable by all platform staff with access to Forms (as built; owner decision 2026-11-18) and kept per form page for 1 to 365 days (default 90) with a nightly purge job, and every form page is listed automatically in the SEC.13 register of public forms (SEC.13 is in an open PR, so it is not a dependency until it merges) | P2 | 6 | CMS.1 | A form page published by an editor refuses a submission without a valid Turnstile token, appears in the SEC.13 register without a manual step, and its submissions are deleted at the end of their retention period |
| CMS.14 | Reusable content snippet block (owner decision D-36): a content snippet written once and placed in any page body by a chooser; translatable through wagtail-localize, with a moderation step before an edit reaches the pages that use it; the editor sees where a snippet is used | P2 | 5 | CMS.2, I18N.3 | Editing a snippet changes every page that places it after approval; an unpublished snippet renders nothing; a translated page shows the snippet's own translation and falls back as the rest of the page does |
| CMS.15 | `download` block (owner decision D-36): a link to a file from the media library showing its file type and size in text before the click, with a human-readable title | P2 | 3 | CMS.2 | The block shows "PDF, 1.2 MB" computed from the file; a missing file hides the block; the link text names the file and its type for a screen reader |
| CMS.16 | `accordion` block (owner decision D-36): titled sections built on native `<details>` and `<summary>`, closed by default, no script, rich text only through the CMS.12 sanitiser | P2 | 3 | CMS.2, CMS.12 | A page with an accordion works with scripts disabled, each section opens from the keyboard, and the axe audit is clean |
| CMS.17 | Footer columns and social profiles in the CMS (follow-up of the THM.15 review, 2026-11-16): a per-site, per-language settings model editable in the Wagtail settings with up to four footer widget columns (title and a list of internal page or external links, translatable) and social profile links (network from a closed list, absolute `https://` URL only, rendered with `rel="me noopener"` and a text label, not an icon alone); both themes render them from the same context; an empty setting renders nothing; the profile URLs also feed the Organization `sameAs` of SEO.7 | P1 | 5 | CMS.1, THM.15, SEO.7 | The data source is the per-site, per-language footer settings (widget columns as title/links/text, social profiles as label/url, URL validation); An editor adds a column and a profile in the Wagtail settings and both base and ride show them in IT and EN; a `javascript:` or `http://` URL is refused; with nothing set the footer has no empty column; axe finds no violation |
| CMS.18 | Page revision retention (owner decision 2026-11-18): a nightly job keeps the revisions of the last 12 months plus the last 10 per page and deletes the rest; `dry_run=True` returns the `ChangeSet` without deleting; every run writes an `AuditLog` row; it never deletes the live revision or the latest 10, and never a revision referenced by scheduled publishing | P2 | 4 | CAT.25, CMS.1 | In a test with old revisions only those older than 12 months and beyond the latest 10 are deleted; dry run deletes nothing; the live and the scheduled revision survive; the run is audited |
| CMS.19 | Home page as a vendor-recruitment landing (owner decision 2026-11-21): the demo seed builds the home from existing blocks as an invitation for shopkeepers to join as sellers, also at launch: a hero with an "Apply now" button to the VEN.22 application form, benefits, how it works in three steps, fees (only the operator's real fee terms, otherwise placeholders marked "Example fee, set by the operator"), testimonials from invented sellers, a short FAQ and a link to the shop; the product content of the former demo home moves to a separate demo shop page; the example copy is English only, and the home in every other active language is a Wagtail alias of the source home (an untranslated copy): it shows the English content, is canonical to the source, and no page lists it in `hreflang` or in its language sitemap until a translation replaces the alias | P2 | 4 | ARC.10, CMS.2, I18N.6 | The seed creates the home with those sections and a second run changes nothing; the home links to the shop and to Apply; with `MPMV_LANGUAGES=it,de` and with the default set, the other-language home renders the English content and no `hreflang` names that language |
| CMS.6 | Review models (D-37 proposal, designed in [16](16-trust-community.md), in the `trust` app): `ProductReview`, `VendorReview`, `ReviewReply`, `ReviewRevision`, with the verified-purchase link to a delivered order line and the origin fields of supplier-imported reviews (ING.11); submission is TRU.3, moderation TRU.4, markup TRU.8 | P2 | 4 | ORD.2, TRU.1 | A customer review cannot be saved without a delivered order line of its author; a supplier-imported review carries its origin and original date and is never marked as a verified purchase; AggregateRating schema only with valid reviews |
| SEO.1 | JSON-LD Product/Offer/Breadcrumb/ReturnPolicy/ShippingDetails, robots, canonical; GTIN and MPN from the product fields, no price for on-request and catalogue-only products (Q-31, Q-33) | P1 | 10 | CAT.7, SHP.3 | Rich Results Test with no errors; an on-request product's JSON-LD has no price |
| SEO.2 | Per-language and per-type sitemaps, generated `llms.txt` | P1 | 4 | I18N.6 | Valid sitemaps |
| SEO.3 | Google feed, slices 1 and 2 (redesigned by the owner decisions of 2026-12-07, §Google Merchant feed per country and language): item engine, service and XML writer (PR #1223), cover images and one item per variant with `item_group_id` (PR #1238); EN for every product, IT for products with a published IT translation, including the Italian texts migrated at go-live (D-18 bis, Q-71); legacy IDs, else `mpmv-<public_id>`; GTIN, brand and MPN from the product fields; on-request and catalogue-only products left out (Q-31, Q-33). The operator-country price of these slices is replaced by SEO.21; the remaining work is SEO.20 to SEO.35 | P1 | 8 | TAX.3, SHP.11 | Both slices merged with their tests green; no item carries the vendor SKU as MPN; no on-request or catalogue-only product is in the feed; nothing from these slices is routed or submitted to Google (the Merchant Center validation moved to SEO.29) |
| SEO.4 | Meta catalog feed (the Merchant API sync moved to SEO.24, owner decision 2026-12-07): the Meta Commerce feed built from the SEO.21 items, so its prices, exclusions and landing URLs match the product page; Meta's own feed rules checked and cited in the PR | P2 | 4 | SEO.21 | A Meta item carries the same price, currency and link as the Google item of the same pair; an item left out of the Google feed is left out of the Meta feed |
| SEO.5 | Cookie consent + provider-neutral analytics (owner decision 2026-11-16): an `AnalyticsProvider` interface like `ConsentProvider` (client config, CSP sources, e-commerce event mapping, optional server-side purchase, consent-free capability, consent category), selected per environment, none, one or several enabled at once; built-in providers Matomo (this operator's default: own instance on a separate domain, first-party proxy by default, cookieless, IP anonymised to 2 bytes; consent-free operation per language only under counsel's conditions of 2026-11-17 (mandatory proxy, truncated IP before the fingerprint, anonymous order code, opt-out, 13 months), owner: every language except `de`) and Google Analytics 4 (always consent-gated, Consent Mode v2, measurement id and API secret from settings and environment); strict CSP + Consent Mode v2 for GA4 and any remaining Google advertising or Merchant tags + e-commerce events; owner decision D-10 (2026-11-11): our own minimal self-hosted consent banner first (technical cookies always, consent-gated categories, a consent log kept as proof), behind the `ConsentProvider` interface of SEO.9; the default is ours | P1 | 16 | ORD.5 | No tag of a provider that needs consent fires before consent; a consent-free provider fires only on the languages where the operator enabled it and only while the visitor has not opted out; the banner offers accept and reject with equal weight and categories; a choice is stored and logged (time, categories, banner version, no more personal data than needed) and can be changed later; Consent Mode v2 signals follow the choice; STAGE sends nothing without an enabled provider. For each enabled provider: an order placed without analytics consent sends no server-side request while the consent gate is on (tested); with the gate on and no consent, the page makes no request to the provider's tracker path or host (tested); events carry no personal data and no make, model or year (spec 17) (tested); the CSP carries exactly the provider's declared sources, and the tracker host only when not proxied (tested); its secrets never appear in the repository, logs or `AuditLog` (tested). A disabled provider adds no CSP source and no script (tested). Matomo: the rendered config has `disableCookies` and no `_pk_*` cookie is set (tested); consent-free mode refuses to start without the proxy; the proxy forwards only the truncated IP and no cookies or authorisation headers; the config sends no user id; the order code is random per order and never contains or equals the order number; the opt-out flag holds no identifier, and once it is set no tracker request and no server-side purchase happen; `/de/` pages still wait for consent (tested). The instance settings (daily salt, retention) are on the MIG.9 readiness checklist, not tested here. GA4: Consent Mode v2 defaults are denied until consent (tested) |
| SEO.9 | `ConsentProvider` interface and docs (owner decision D-10, 2026-11-11): the consent banner is one provider behind an interface (state of each category, gating of tags and e-commerce events, consent log, change of choice); the self-hosted one of SEO.5 is the default and an operator who prefers an external certified CMP plugs it in through a setting, not a fork; `docs/dev/consent-providers.md` "how to add a consent provider" lists what a provider must do (block before consent, signal state, keep proof, CSP and script allow-list per the §14 rule) | P2 | 4 | SEO.5 | The doc exists; the setting selects the provider and an unknown value fails a system check; a test provider replaces the default without changing the tag-gating code; no tag fires before consent with either provider |
| SEO.6 | Anonymous page cache, responsive renditions, CWV budget; cacheability rules taken from wagtail-cache (owner decision D-36; the list below is the minimum and the spike checks it against the package): only anonymous `GET` with a 200 answer is cached (`HEAD` is not cached for now), and never a response with `Vary: *` or a `Vary` on a header the key does not hold, nothing with a session, cart, consent or CSRF cookie or a `Vary: Cookie`, nothing in the Manager or admin, the key includes the locale and the host, the cache key or its invalidation changes when a default `CommissionRule` is added or closed, because the `commission_terms` block (CMS.19) reads it per request and a cached home must not outlive a new rule; a publish or unpublish purges the page and the pages that list it (when vendor storefronts are cached, the event services of EVT.7, publish, cancel and hide, purge the storefront too, because its "Upcoming events" section is read live today); **a cached page never carries a per-request CSP nonce** (replaying one nonce to every visitor defeats it), so a page that needs a nonce is not cacheable; package or mirror decided at a short spike inside this row | P2 | 6 | THM.3 | LCP < 2.5 s on product page; tests: a cacheable public response has no `nonce` attribute and its CSP has no nonce source, a page that needs a nonce is served uncached; a cart, consent, Manager or logged-in request is never cached; a locale change and a publish purge the right entries |
| SEO.7 | Site-wide schema.org `@graph` (owner question 2026-11-09): one JSON-LD block per page from `seo.page_graph`, stable `@id` nodes for the operator `Organization`, `WebSite` + `SearchAction`, `WebPage` subtypes, `BreadcrumbList`, vendor `Organization` as `seller`, shared return and shipping nodes, `Product`/`Offer`/`AggregateOffer`, `CollectionPage` + `ItemList`, `BlogPosting` + `Person`/`ProfilePage`, `Event`; `inLanguage` and no cross-language fallback; SEO.1 and EVT.10 return nodes into it | P1 | 8 | SEO.1, CMS.3, CMS.10, CMS.11 | Each page type in the SEO.7 coverage table has a snapshot test of its graph, and a sweep over the registered page types fails on a public page without one; the search results page is a `SearchResultsPage` with an `ItemList` of mixed result types and `noindex, follow`; every `@id` reference resolves to a node in the same graph or a canonical URL; a schema check (types, required and recommended properties of the Google rich results for Product, Breadcrumb, Article, Event, ProfilePage) runs in CI; a page has exactly one JSON-LD script; a product name containing `</script><img src=x onerror=alert(1)>` is inert inside the JSON-LD and adds no element to the page; a page with a product grid and a product cards block has two named `ItemList`s whose items reference product `@id`s without repeating offers, and a retired product disappears from both; the product node checklist of §"Structured data graph" is covered (vendor as seller, gtin/mpn/productID, variants as ProductGroup, compact shipping, licence fields on images) and a product page's JSON-LD stays under 30 KB |
| SEO.8 | Search engine visibility (owner decision D-35), in two parts. 1/2, the environment floor: the server setting `MPMV_FORCE_NOINDEX` (default false; true in the STAGE settings and whenever `MPMV_DEMO_MODE` is on) makes every page's robots meta `noindex, nofollow` (the listings return it from `listing_robots`; the base layout prints it where a page prints none, never two per page), makes Django add `X-Robots-Tag: noindex, nofollow` to every response (the proxy's header stays as defence in depth) and makes `/robots.txt` serve `Disallow: /`; not forced, `/robots.txt` exists and allows crawling with the private areas disallowed (Manager, account and MFA pages, staff admin, editors' admin, language switcher, API); it has no language prefix and is public. 2/2, the SEO settings panel (Wagtail Settings, per site, built on `wagtail-seo` if it fits our Wagtail, CSP and import contracts; one JSON-LD Organization fed from `current_operator()`; owner decision 2026-11-11: `PlatformOperator` gets a logo and verified official profiles (`sameAs`) that the Organization node uses, and the support email as a `contactPoint`) with the indexing toggle (default off on a new site, read-only under the floor), the sitemap in `robots.txt`, per-page SEO fields, an AuditLog entry on change and a platform-opening checklist reminder. Go-live check (owner decision 2026-11-22, §Home page in every active language): the go-live checklist fails for a production site with an active language (I18N.15 `MPMV_LANGUAGES`) that has no translated home page, and a system check errors where `LIVE_DATA` is on; the CMS.19 English fallback alias is development-only and does not count as a translation | P1 | 6 | SEO.7 | 1/2: forced, the meta, the header and `/robots.txt` are noindex on a listing, a CMS page, a 404 and a signed-in Manager page, and demo mode implies it; not forced, a listing keeps its index and noindex rules, no `X-Robots-Tag` is sent and `/robots.txt` allows with the private disallows. 2/2: toggle off gives header, meta and robots.txt noindex, on gives an allowing robots.txt with the sitemap; the toggle cannot be turned on under the floor (form, admin and service); a change is audited; e2e screenshot of the panel on STAGE showing the forced state; go-live check: with `LIVE_DATA` on, an active language whose home is missing or only a CMS.19 fallback alias makes the system check error and the go-live checklist fail, and a translated home in every active language passes; with `LIVE_DATA` off the alias is accepted |
| SEO.10 | Vendor role in product structured data (producer or reseller) (owner 2026-11-13 via lane-a): `Vendor.default_product_role` (choices producer, reseller; blank means unknown) and the per-product override `Product.vendor_role` (blank means use the vendor default); in every role the vendor stays the offer's `seller`; `brand` is the CAT.20 Brand when set (a producer vendor is the brand only when CAT.20 has none, so one GTIN gives one brand `@id`); `manufacturer` is the CAT.20 Manufacturer when set, else the producer vendor; reseller and unknown take both from CAT.20 only, and an unknown role never names the vendor as manufacturer (conservative, never invented); the vendor field is edited in the Manager vendor settings and the product field in the product form (catalog area); help texts in EN and IT; a migration in each app (vendors and catalog); offers wait for TAX.12, as the product page already says | P2 | 3 | SEO.7, CAT.7, CAT.20 | JSON-LD snapshot for each of producer, reseller and unknown; the product override wins over the vendor default; help texts exist in EN and IT; a migration adds the two fields; regression tests: with an unknown role the vendor is never the `manufacturer`; for a reseller or unknown role without a CAT.20 Manufacturer no `manufacturer` is emitted; for a producer without a CAT.20 Manufacturer the vendor is the `manufacturer`; a producer's and a reseller's pages for the same GTIN share the brand `@id`; a CAT.20 Manufacturer wins over a producer vendor |
| SEO.11 | Return policy completeness: `merchantReturnLink` to the vendor's returns page and `returnPolicyCountry` falling back to the vendor's country, then the operator's (`current_operator()`), when the vendor has none (the operator fallback is withdrawn by SEO.36, owner decision 2026-12-07); the vendor's own return window replaces the 14-day floor when a vendor setting exists (SEO.1 uses the floor; without an approved policy the shop pays the return shipping, owner decision Q-105, 2026-11-18; a lack of conformity is free) | P2 | 3 | SEO.1, VEN.2 | A vendor with no country gets the operator's country in `returnPolicyCountry` (replaced by SEO.36: the property is left out); the policy links the vendor's returns page; a vendor window longer than 14 days is stated, a shorter one is raised to 14 for consumers |
| SEO.12 | Richer shipping details in product JSON-LD: `handlingTime` from the vendor's dispatch settings and VEN.20 closures, `name` of the shipping service, rates for weight bands beyond the single-unit band (at most four extra bands per shipping method, the lightest first, so the page graph stays within its 30 KB budget); variant `gtin`, `mpn` and `image` (the variant model has none yet) | P2 | 3 | SEO.1, SHP.3, VEN.20 | A vendor closure extends the stated handling time in the JSON-LD; each node names its service; the page graph stays under 30 KB |
| SEO.37 | Shipping in the product JSON-LD, leftovers of SEO.12: shipping nodes for a product without weight data, and a gross `shippingRate` for destinations other than the visitor's estimated one | P3 | 2 | SEO.12 | Blocked until vendors can price shipping by order value (no row plans it yet). A product without weight data gets its shipping nodes; a destination other than the estimated one states its gross rate; the page graph stays under 30 KB |
| SEO.13 | Product node attributes from the catalogue data (follow-up of the SEO.1 review, 2026-11-16): `width`, `height`, `depth` and `weight` as `QuantitativeValue` with the UN/CEFACT `unitCode` (CAT.22), `material`, `color`, `countryOfOrigin`, a `manufacturer` that points to the CAT.20 `Brand` node (producer role per SEO.10), and per-variant `gtin`, `mpn` and `image` (CAT.23; takes over that clause of SEO.12); a field that is empty is omitted, never emitted blank | P2 | 4 | SEO.1, CAT.22, CAT.23, CAT.20, SEO.10 | A product with dimensions, weight and origin shows them as `QuantitativeValue` and an ISO country; each variant carries its own identifiers and image; an empty field is absent; the page graph stays under 30 KB |
| SEO.14 | Vendor return policy in the structured data (follow-up of the SEO.1 review; the data is VEN.40; the link and country fallback are SEO.11, in review on PR #561): `merchantReturnDays` from the vendor window instead of the 14-day floor, `returnFees` (free return or customer-paid shipping; without an approved policy `returnFees` is `FreeReturn`, because the shop then pays the return shipping, VEN.40, owner decision Q-105, 2026-11-18), `returnMethod` and `merchantReturnLink`; a vendor that has set nothing keeps the floor | P1 | 3 | SEO.1, VEN.40 | A vendor with a 30-day window and free returns shows both in the JSON-LD; a vendor with no approved policy shows 14 days and `FreeReturn`, and the product page says the shop pays the return shipping; the stated values equal the ones on the product page |
| SEO.15 | Seller name is never a person (follow-up of the SEO.1 review): the `seller` and vendor `Organization` name is the public shop or trading name of the vendor, never the bare legal name of a natural person (sole trader, individual from VEN.12); a sole trader's shop name is emitted even when it contains their personal name (owner decision 2026-11-18), the bare personal name never is; if the only name available is a natural person's legal name the seller node is omitted rather than emitted; the vendor onboarding form asks for a shop name; the rule is one engine function used by SEO.1 and SEO.7 | P1 | 3 | SEO.1, SEO.7, VEN.12 | A sole trader with a shop name emits the shop name; a sole trader whose only name equals the legal name emits no seller and no error; the schema check rejects a seller equal to a natural person's legal name |
| SEO.16 | Structured data passes the schema.org validator (external audit of STAGE, 2026-11-25): the page node no longer links `ItemList`s through `hasPart` (its range is `CreativeWork`; listing pages keep `mainEntity`); `inLanguage` is dropped from `ItemList` nodes, the block widgets included, and kept on the types that define it; the CI schema check gains a property-domain rule (a property used on a type that does not define it, or a value of a type outside its range, fails) for the types the graph emits; a Django system check warns when the platform operator has no logo, since the operator `Organization` then has none (Google needs it for the logo in results) | P1 | 3 | SEO.7 | The graphs of the home, a listing, a product and a vendor storefront have no `hasPart` pointing at an `ItemList` and no `ItemList` with `inLanguage`; the property-domain rule fails on a fixture with either; a listing still has its list as `mainEntity`; the system check warns with no operator logo and is silent with one |
| SEO.17 | A meta description on every public page (external audit of STAGE, 2026-11-25: the home, listings without an editorial text and vendor storefronts had none): one resolver with a fallback chain per page type, in the page language only: search description, then the page summary; a vendor storefront uses the vendor's short description; a listing without an editorial text uses its taxonomy term or brand description; a blog author page uses the author bio; trimmed to about 160 characters on a word boundary, plain text, no fallback in another language; a page with nothing to say emits no tag, never a placeholder | P2 | 3 | SEO.7 | A sweep over the registered public page types finds a description on each one that has a source text; a storefront shows its vendor's short description; a listing with no editorial text shows the term description; a 400-character source ends on a whole word within 160 characters; a page with no source text has no empty tag |
| SEO.18 | Demo seed fills what the STAGE audit found missing (owner request 2026-11-25: "a generated logo, and a home text in the theme's proportions"): an operator without a logo gets a generated square PNG logo (the THM.38 site-icon mark, 512 px, in the `ride` primary colour, own-work licence, in the logos collection), added as a new operator version; the source home gets a search description in the landing's words (CMS.19, English, under 160 characters) when an editor has set none; both are create-if-missing | P2 | 1 | ARC.10, SEO.16, SEO.17, CMS.19 | After the seed, the operator has a logo of at least 112 px from the logos collection with no review pending, and the home has its search description; a second run adds no operator version; a description an editor wrote is kept |
| SEO.20 | Feed pairs in the marketplace configuration, 1/2 (owner decision 2026-12-07, decision 2): `FeedPair` (target country, language, enabled) in the `seo` app, versioned and changed through the ARC.24 flow (dry-run `ChangeSet`, step-up, new version, AuditLog before and after); proposed defaults from the active shipping destination countries (a country at least one active vendor method ships to): the country's own language on when it is an enabled, ungated site language (I18N.15, I18N.19), English off, and English only (off) for a country with no site language; staff can add further pairs, such as a second language for a multilingual country; v1 pairs are EU countries only (D-59 decided): a destination outside the EU is neither proposed nor selectable until a per-country price rule exists | P1 | 4 | SEO.3, ARC.24, I18N.19 | Tests: with destinations IT, DE and NL and site languages en, it, de the proposal is (IT, it) and (DE, de) on, (IT, en), (DE, en) and (NL, en) off; staff can add (BE, nl) next to (BE, fr); enabling a gated language is refused with a message; a dry-run writes nothing and shows the diff; a confirmation without step-up is refused; a confirmed change writes a new version and an AuditLog entry with before and after; a destination outside the EU is not proposed |
| SEO.21 | Per-country items (owner decisions 2026-12-07, 1, 3, 4 and 8): `merchant_items(pair)` reworks the SEO.3 engine for one enabled pair: the price is the gross price checkout charges a consumer in the pair's country for that vendor (`consumer_price` with the destination forced to that country, tax tables loaded once per run), the unit price checkout charges today (no sale price until SEO.26), in the price's currency; `feed_label` = country, `content_language` = language; `external_seller_id` = the vendor's public id; shipping for the pair's country only, gross, as the `shipping` attribute of the item: what checkout charges for that product alone at its own weight (SHP.11 quote, per postal-code group or area where it differs), never the top of a weight band, and free when the item's gross price for the pair's country meets the vendor's free-shipping threshold (`shipping.engine.free_shipping_applies`, the gross before any coupon, `>=`, SHP.17); `availability` follows the stock of the offer (product or variant); an item is left out when the vendor has no method to that country, the price is unavailable, the product has no published text in the language, or its currency is not the one checkout charges (decision 4); the link is the product URL under the pair's language with the variant public id for a variant item, and `?country=XX` only when the item's gross price differs between the enabled pairs' countries (D-57, SEO.23); the report counts every leave-out reason per pair | P1 | 6 | SEO.3, SEO.20, TAX.12 | Regression tests with a net price of 100.00 and the seeded rates: an OSS vendor gives 122.00 in (IT, it) at 22 % and 119.00 in (DE, de) at 19 %; a domestic-only vendor established in IT gives 122.00 in both; a flat-rate vendor gives 100.00 in both; no pair is priced at another country's rate; an OSS vendor under the OSS threshold is priced at its origin country's rate in every EU pair and one that crossed the threshold at the destination rate (spec 05); an RF20 vendor follows its regime rule; an out-of-stock variant sends `out of stock`; a vendor with no method to DE has no item in (DE, de) and is counted; `external_seller_id` equals the vendor public id and is the same in every pair; an item whose currency differs from the charge currency is left out and counted; a variant item's link carries its variant public id; a vendor with one gross price in every country gets the plain URL, a vendor charging destination VAT gets `?country=XX`; the item `shipping` of a 2 kg product equals the checkout quote for 2 kg to that country, not the quote of the band's top weight; the query count is the same for 3 vendors as for 1 |
| SEO.22 | Product page as the feed landing page (owner decisions 2026-12-07, 7 and 8, D-57 decided): a `country` query parameter (the country of an enabled pair) fixes the price country of that response for every visitor and crawler: the price, its note and the schema.org `Offer` (each variant `Offer` too) use that country, before every TAX.12 estimate (remembered delivery country, geolocation, language), through the tax template tags (the catalog imports no tax code); the session is not written; a `variant` parameter (a variant public id of this product) preselects that variant with its price, stock, images and `Offer`; an unknown country or variant is ignored and the plain page is served; the canonical URL drops both parameters; the opted-in business net view stays the only exception | P1 | 6 | SEO.1, SEO.7, SEO.20, TAX.12, CAT.26 | Integration tests: an anonymous visitor whose estimate is IT gets the DE price in the HTML and in the JSON-LD `Offer` on `?country=DE` (the canonical URL and the plain page keep the TAX.12 estimate); a signed-in buyer whose remembered delivery country is IT gets the DE price on that URL too; `?variant=<id>` shows that variant selected with its own price in the HTML and the `Offer`; `?country=ZZ` and a variant of another product give the plain page; the canonical has no query string; a response with `country` is never stored by the SEO.6 cache; an e2e screenshot of a variant landing |
| SEO.23 | Landing link rule (owner decision 2026-12-07, 7; D-57 approved, simplified): `landing_url(item)` adds `?country=XX` only when the item's gross price differs between the countries of the enabled pairs (a vendor charging destination VAT); otherwise the plain language URL; the parameter only changes the price shown on that page view, with a one-line note naming the country; no session write, no cache allow-list, a URL with the parameter is not cached | P2 | 2 | SEO.22 | Tests: an OSS vendor's item links carry `?country=` for each pair; a flat-rate vendor's links are plain; the session is unchanged after a landing with `country`; a response with `country` is not stored by the SEO.6 cache; visitors who never land with a country keep the TAX.12 estimate order |
| SEO.24 | Merchant API client and data sources, 1/2 (owner decisions 2026-12-07; takes over the Merchant part of SEO.4): a `MerchantClient` interface in `seo` with the Merchant API adapter (credentials from the environment, never in the repository; tests mock only this interface); one primary API data source per enabled pair, created when the pair is enabled, its items and data source deleted when it is disabled (the pairs page shows the count); inserting and deleting a product under its feed label and language | P1 | 4 | SEO.21, SEO.20 | Tests with a fake client: enabling a pair creates its data source and a first run inserts every item under its feed label and language; disabling a pair deletes its items and data source after confirmation; no credential literal in code or tests |
| SEO.25 | Product status store, 1/2 (rule of 2026-12-07): a subscription to the Merchant API product status change notifications on a verified endpoint, plus a daily read of the item-level issues as the fallback; issues stored per offer and pair (disapproved, demoted, not impacted, with Google's code and text) | P1 | 3 | SEO.24 | Tests with the fake client: a notification for a disapproved item stores it under its vendor and pair; a notification that fails verification is refused and logged; the daily read restores an issue whose notification was missed; a resolved issue disappears |
| SEO.26 | Sale price in the feed (rule of 2026-12-07; the sale logic of PR #1242 moves here): `sale_price` and `sale_price_effective_date` per pair, gross for the pair's country, only when checkout applies the sale, the page shows both prices, the struck price is the Omnibus reference (the lowest price of the previous 30 days, CMP.6, PRM.15); no length cap on a sale is assumed until SEO.29 quotes a Google page that sets one; otherwise the item carries the price checkout charges and no `sale_price` | P2 | 4 | SEO.21, CMP.6, PRM.15, ORD.3 | Blocked until a row makes checkout apply the sale (`SALE_APPLIED_AT_CHECKOUT` is still off). Tests: a sale applied at checkout gives `price` = the reference and `sale_price` = the sale price, both gross for the pair; a sale whose struck price is not the 30-day lowest has no `sale_price`; a sale checkout does not apply yet is not submitted; the effective date carries a time zone |
| SEO.27 | Feed exclusions and the image floor (rules of 2026-12-07): a staff setting on a category (inherited by its descendants) or on a product: "never in the Google feed" (a category Google bans from Shopping) or "not in these countries" (restricted products), an `seo` model pointing to the category or product, changed with dry-run and AuditLog and showing the affected item count; a cover image under 500×500 pixels (original size, never upscaled) leaves the item out from 31 January 2027 and is reported before that date (date and size to be checked at SEO.29); every leave-out reason in the report per pair | P1 | 5 | SEO.21 | Tests: a product under a banned category is in no pair; a product restricted in DE is in (IT, it) and not in (DE, de); a product-level setting overrides its category; a 480×640 cover is reported before 31 January 2027 and left out from that date; the dry-run shows the counts and writes nothing; one AuditLog entry per change |
| SEO.28 | Unit pricing data and page, 1/2 (rule of 2026-12-07; Directive 98/6/EC also requires the unit price on the page): product and variant fields `net_quantity` and `net_quantity_unit` (ml, l, g, kg) in `catalog`, a unit-price base per category (1 l or 100 ml, 1 kg or 100 g) set by staff; product pages and cards show the gross unit price for the shown country next to the price | P1 | 3 | SEO.21 | Tests: a 500 ml item at 12.20 gross shows 24.40 per l; a 1 l variant carries its own measure; a product with no net quantity shows no unit price; the unit price uses the same country as the price (the URL country on a landing) |
| SEO.29 | STAGE Merchant Center validation and the ops runbook (owner decisions 2026-12-07, 3, 5 and 6): `docs/ops/runbooks/merchant-center.md` with the Marketplace account conversion request, the CSS check (Google Shopping by default), automatic item updates off, the base return policy per country (14 days, free returns, the vendor pays the return shipping; D-58) and the product quota; a `merchant_check` management command that reads the account through `MerchantClient` and fails when automatic item updates are on or an enabled pair has no data source; the checks the spec marks "to be checked at SEO.29" (Content API shutdown date, sale length limit, 500×500 image date, marketplace conversion and per-vendor shipping claims), each quoting the exact Google sentence in the runbook; a STAGE run against a test account | P1 | 3 | SEO.22, SEO.24, SEO.25, SEO.27, SEO.28, SEO.30, SEO.31, SEO.32, SEO.33, SEO.35 | The STAGE test account shows the items of two pairs approved with no price, currency or landing-page mismatch; `merchant_check` fails on a fake account with item updates on and passes with them off; the runbook is linked from the ops index |
| SEO.30 | Return policies per vendor in the Merchant account (owner decision 2026-12-07, D-58 decided; [return policies](https://support.google.com/merchants/answer/14011730)): the vendor's return policy is its shop configuration (VEN.40: return window of at least 14 days for EU consumers, who pays the return shipping); the account holds one base policy per country (14 days, free returns: the vendor pays the return shipping, the VEN.40 default of owner decision Q-105) for vendors with no approved policy; a vendor whose approved policy says the customer pays, or gives a longer window, gets the exception policy, and `MerchantClient` syncs one exception policy per vendor whose effective VEN.40 policy differs from the base, created, updated and deleted with the vendor's data, and sets `return_policy_label` = the vendor's public id on its items (SEO.24); a vendor below the 14-day floor is refused (VEN.40) and its items are left out and counted, with its own test of the floor check | P1 | 4 | SEO.24, VEN.40 | Tests with a fake client: a vendor with a 30-day window and shop-paid returns gets one exception policy and its items carry the label; a vendor whose approved policy says the customer pays gets an exception policy; a vendor on the base policy gets no exception and no label; changing the window updates the policy; a deleted vendor loses its policy; a vendor whose effective policy would state fewer than 14 days has no items and is counted; the site's return text and the synced policy state the same days and payer |
| SEO.31 | Merchant API delta sync, 2/2 (split of SEO.24; owner decision 2026-12-07, sync cadence): nightly automatic delta on ARC.9 that sends only items whose content hash changed (price, availability, new items) and deletes items that left the feed; a weekly full resend of every listed offer, which also covers Google's 30-day expiry; a vendor flagged for a full resend (`full_resend_requested`) gets all its items re-sent in the next nightly run and the flag is cleared; saving a vendor's shipping table sets that flag through the shipping-change event (no import of `shipping` code by `seo`); a run that would delete more than 20 % of a pair's items stops before writing and raises a staff alert; a delta report per pair | P1 | 4 | SEO.24, ARC.9, SHP.11 | Tests with a fake client: an unchanged night sends nothing; a price change sends one item; on the weekly night every listed offer is re-sent; a flagged vendor's items are all re-sent in the next night run and the flag is cleared, other vendors' unchanged items are not; saving a shipping table flags that vendor; an unpublished product is deleted from every pair; a 30 % drop stops with an alert and no write; a change of tax regime or threshold re-sends every affected item once and the 20 % delete guard does not block updates |
| SEO.32 | Product status page and alerts, 2/2 (split of SEO.25): a staff page in the Manager grouped by vendor, pair and issue, with filters; a staff alert (OPS.2) on an account-level issue or when more than 5 % of a pair's items are disapproved | P1 | 3 | SEO.25, OPS.2 | Tests: a stored issue shows under its vendor and pair; 6 disapprovals out of 100 items in a pair raise one alert, not six; vendor users get 404 on the page |
| SEO.33 | Unit pricing in the feed, 2/2 (split of SEO.28): the feed sends `unit_pricing_measure` and `unit_pricing_base_measure` from the SEO.28 fields | P1 | 2 | SEO.21, SEO.28 | Tests: a 500 ml item sends `500ml` and `1l`; a product with no net quantity sends no unit pricing |
| SEO.34 | Feed pairs page and quota (split of SEO.20, decision 2): a "Google feed" page in the Configuration section of the Manager listing the pairs with their dry-run diff, a staff-entered account product quota, the estimated offer count (listed offers × enabled pairs) against the quota, with a warning from 90 % | P1 | 3 | SEO.20 | Tests: 1 000 listed offers and 3 enabled pairs show 3 000 against a quota of 2 500 with the warning; the page shows the dry-run diff and writes nothing; Catalog, Support and vendor users get 404 on the page, GET and POST |
| SEO.35 | "Update Google Merchant" button on the vendor page in the Manager (owner decision 2026-12-07, sync cadence): staff and the vendor's own users see the button, which sets the vendor's `full_resend_requested` flag (SEO.31) for the next nightly run, with no immediate run; at most once per day per vendor, an AuditLog entry per use, and a message that the update runs tonight | P2 | 2 | SEO.31 | Tests: the button sets the flag and starts no sync; a second press the same day is refused with a message; another vendor's users get 404; an AuditLog entry is written |
| SEO.36 | Return-policy country is the vendor's (owner decision 2026-12-07, coherence check 56; follow-up of the delivered SEO.11): `returnPolicyCountry` in the `MerchantReturnPolicy` node is the country of the vendor's approved return policy, else the vendor's own country (`Vendor.country`, VEN.12), never the operator's; `_operator_country()` in `apps/seo/product_jsonld.py` is removed; a vendor with no country leaves the property out instead of borrowing one | P2 | 1 | SEO.11 | A vendor without a return country in its policy gets its own country in `returnPolicyCountry` even when the operator is in another country; a vendor with no country at all gets no `returnPolicyCountry`; the existing test that expects the operator's country is rewritten; `test_return_terms_match_page` stays green |
| AI.1 | MCP server: auth, read tools (catalog, orders, quotes, simulations, reports) | P2 | 12 | CORE.7 | Tools usable from Claude Code with scopes |
| AI.2 | Mutating MCP tools with dry-run, confirmation and audit | P2 | 10 | AI.1 | Every mutation has a diff and an audit entry |
| AI.3 | Read-only public catalog API for agents | P3 | 6 | CAT.9 | Search by taxonomy term via API |
| AI.4 | Evaluation of agentic commerce protocols (ACP, WebMCP) and prototype | P3 | 12 | PAY.1, AI.3 | ADR with recommendation |
