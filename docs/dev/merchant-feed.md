# Google Merchant feed (SEO.3)

One public feed per language at `/feeds/google-<language>.xml` (`apps/seo/feed.py`). It is
rate limited, answers `X-Robots-Tag: noindex` and takes every absolute URL from `SITE_BASE_URL`.

- Prices and shipping are gross, from the tax engine and the vendors' shipping tables.
- Shipping exclusions (`not_deliverable_postal_codes`) are not in the item XML, because
  `g:shipping` has no exclusion attribute. Set them in the Merchant Center account's shipping
  settings.
- Sale prices are published only once the checkout charges them (`SALE_APPLIED_AT_CHECKOUT`).
- Countries left out of the shipping entries: when the shipping export skips a method for a
  country (a province-only special area, a per-kg surcharge over an unbounded band, overlapping
  areas, no tax rate), the country has no shipping in the feed. Every rebuild logs a warning per
  method and country (`apps.seo.feed`), and `feed_skipped_countries(language)` returns the count
  per country for staff.
- The rate limit is the core `Throttle` counter (shared by every worker). The feed cache is per
  worker process (no shared cache backend), one builder at a time; images and texts are in its
  fingerprint, a new rendition file waits for the TTL (15 minutes, shorter before a sale edge).
- The sale price follows `SALE_APPLIED_AT_CHECKOUT`; ORD.3 (checkout charging the sale price)
  flips it.
