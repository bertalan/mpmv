# Google Merchant feed (SEO.3)

One public feed per language at `/feeds/google-<language>.xml` (`apps/seo/feed.py`). It is
rate limited, answers `X-Robots-Tag: noindex` and takes every absolute URL from `SITE_BASE_URL`.

- Prices and shipping are gross, from the tax engine and the vendors' shipping tables.
- Shipping exclusions (`not_deliverable_postal_codes`) are not in the item XML, because
  `g:shipping` has no exclusion attribute. Set them in the Merchant Center account's shipping
  settings.
- Sale prices are published only once the checkout charges them (`SALE_APPLIED_AT_CHECKOUT`).
