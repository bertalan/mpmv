# Anonymous page cache (SEO.6)

Public CMS pages can be served to anonymous visitors from a cache, so a hit renders no page. The
cache is **off by default** (`MPMV_PAGE_CACHE=1` turns it on, after a STAGE soak). Signed-in
visitors never touch it. This page is the SEO.6 decision record and the contract for templates.

SEO.6 ships in slices: 1/3 the rules, the store and the middleware; 2/3 the purges (publish,
unpublish, move, locale, view restrictions, vendor storefronts and events); 3/3 the language
switcher without a form for anonymous visitors (see "Language switcher"), which makes the real
pages storable. The production switch-on is not part of the code slices (see "Not here yet").

## Decision: mirror the rules of wagtail-cache, do not add the package (D-36)

wagtail-cache keeps whole responses with Django's cache middleware. What we need differs in four
ways: the CSP nonce rule (a replayed nonce defeats the policy), the CSRF and form rule, the
per-model purge (including a hook that `vendors` can use without importing `seo`), and a file store
shared between the web workers and the task worker with no Redis (ADR-0001). The package would
bring a dependency to audit, pickled whole responses with their headers, and still need all four.
So the rules are mirrored as a pure function (`apps/seo/page_cache_engine.py`), the store is a
Django `FileBasedCache` alias, and no dependency is added.

## The hard rule

**A cached page holds nothing per request**: no CSP nonce, no CSRF token, no cookie, nothing read
from a session or a user. Two checks enforce it for every candidate page
(`page_cache_engine.response_skip_reason`):

- what the request did: a CSP nonce was generated (`LazyNonce` is falsy until it is), a CSRF token
  was asked for, a cookie was set, the session was modified;
- what the body contains: a ` nonce=` attribute or a `csrfmiddlewaretoken` field.

A page that fails either is rendered for every visitor, as before ("a page that needs a nonce is
served uncached"). Nothing on the public pages uses a nonce today: only the Manager, the admin, the
account and checkout pages do (`git grep csp_nonce`), and those are not cached routes. The CSP
header is not stored: the CSP middleware sits outside the cache, so a hit gets the policy built
for that request, and Django drops the nonce source from it when no nonce was generated. The CSP
is never weakened to make a page cacheable. The same goes for HSTS, Permissions-Policy,
`X-Robots-Tag` (SEO.8) and `Content-Language`.

Rules for templates on cached routes: no inline script or style that needs `{% csp_nonce_attr %}`,
no `{% csrf_token %}` and no form, nothing for a signed-in user unless `request.user` says so (such
a visitor has a session cookie and bypasses the cache).

## What is cached

`GET` of a route named in `PAGE_CACHE_URL_NAMES` (`home` and `wagtail_serve`: the Wagtail page
tree), status 200, `text/html`, at most `PAGE_CACHE_MAX_BYTES` (256 KiB). Catalog, cart, the
Manager, accounts, the API, media and the admin are not cached routes.

Never read from or stored in the cache:

| Request | Why |
|---|---|
| not `GET`. `HEAD` is a deliberate deviation from the row ("GET and HEAD"): a hit would have to strip the body itself, and a `HEAD` is rare, so it is rendered and never stored; revisit if crawlers make it matter | writes and conditional answers |
| any query string | tracking parameters and previews must not split or poison entries |
| cookie `sessionid`, the CSRF cookie, `messages`, `mpmv_consent` or `mpmv_garage` | signed in, cart, consent or garage state |
| a path with an empty part (`/a//b/`) | Wagtail routes it to the same page: a second entry would let a client flood the store |
| `Authorization` header | API style access |
| path under `PRIVATE_PATHS` (`/admin/`, `/manager/`, `/account/`, ...) | previews and private areas |

Also not stored: a response with `Vary: *` or a `Vary` on any header but `Accept-Language` (the row and wagtail-cache), a page that extends the
CSP for its own request (the video block sets `request.mpmv_video_embed`; a hit would lose the
frame origins and block the embed), a response with `Cache-Control: private`, `no-store`, `no-cache` or `max-age=0`,
a page with a view restriction on it or an ancestor (a `before_serve_page` hook,
`mark_unrestricted_page`, marks the request; an unmarked request is never stored, because a hit
would skip the restriction check), and a streaming response.

## Key

`cache_key` hashes: generation, scheme, host (lower case, no port: `ALLOWED_HOSTS` ignores it), path (the language prefix), the
active language, and whether indexing is forced off. The generation number is in every key and
lives in PostgreSQL (`core.cache_generations`, ARC.40): `page_cache.invalidate()` bumps it in the
caller's transaction, which empties the cache of every process on every host (another host within
`cache_generations.MEMO_SECONDS`, 5 s). From an `on_commit` callback use
`invalidate_on_commit()`: a failed purge there raises the `page_cache:purge_failed` alert.
The middleware builds the key **before** it renders, so a change that commits during a render
leaves that page under the old, unreachable generation. The default lifetime is 300 s
(`PAGE_CACHE_SECONDS`), shortened by the view's `max-age` and by a running launch countdown
(`data-target`), so a page never outlives a launch.

The per-site SEO noindex switch is not in the key: the outer middleware applies it on every
response, hit or miss. `FileBasedCache` culls every fourth file by name when full;
old-generation files are only removed by culling or expiry.

## Headers

Stored and served pages send `Cache-Control: public, max-age=0, must-revalidate` and
`Vary: Cookie, Accept-Language`, plus `X-Page-Cache: HIT|MISS|BYPASS` (no header on private paths).

## Storage

A Django `FileBasedCache` (alias `pagecache`) in `<tmp>/mpmv-page-cache` (the image root is read-only, `/tmp` is a tmpfs), outside `MEDIA_ROOT` and
`STATIC_ROOT`. It pickles entries: never expose the directory and never share it with an untrusted
writer. A purge reaches every process through the PostgreSQL generation, so the web and the task
worker do not need to share the directory for correctness; sharing it (one volume in both containers, part of 3/3) only
saves duplicate renders. **Do not set `MPMV_PAGE_CACHE=1` on STAGE before the switch-on gates below are met.** A cache that cannot be read or written is a miss, never an error. Bounded by
`MAX_ENTRIES` 500 and 256 KiB per entry (about 128 MiB at most).

Memory: the worst case is `PAGE_CACHE_MAX_BYTES` x `MAX_ENTRIES`, about 128 MiB of tmpfs (RAM) per
app container. It counts against the container memory limit, not against any process RSS, and it
shares the tmpfs with upload spill files. Size the tmpfs for it, or mount a dedicated volume (the 3/3
deploy note: do one or the other).

Safety: the directory must be owned by the app user and closed to group and others (0o700; the cache
creates it that way). Otherwise every call is a miss and nothing is stored, because the files are
unpickled and a pre-created directory in a shared `/tmp` would run code. `seo.W003` reports a
missing, unwritable, non-directory or non-private path. A full or unwritable cache directory cannot
block a purge: the generation is written to PostgreSQL, not to the cache.

The check runs on every call (one `os.stat`). A missing directory is a miss for reads; only `set` and
`add` create it (0o700) and verify it before writing. Residual: a few microseconds remain between the
`stat` and the `open` that follows. Closing them fully needs a directory fd; it is not worth it because
STAGE and LIVE run with a private tmpfs that no other user can reach.

| Setting | Env | Default |
|---|---|---|
| `PAGE_CACHE_ENABLED` | `MPMV_PAGE_CACHE` | off |
| `PAGE_CACHE_SECONDS` | `MPMV_PAGE_CACHE_SECONDS` | 300 |
| `CACHES["pagecache"]["LOCATION"]` | `MPMV_PAGE_CACHE_DIR` | `<tmp>/mpmv-page-cache` |

## Purges

One global generation, not per-URL purging: a page's HTML depends on its parents (menus,
breadcrumbs, translations), its site settings and its theme, and a wrong guess is a stale page.
The purge runs through `page_cache.invalidate_on_commit()` (never at the signal: a page
rendered between the signal and the commit would be stored under the new generation). If the purge
fails after the commit, nobody can be told in the response: it is logged and raises the OPS alert
`page_cache:purge_failed` (see [observability](observability.md)), so staff purge by hand. It runs on:

- Wagtail `page_published`, `page_unpublished` and `post_page_move`;
- save or delete of a live page, a `Site`, a `Locale`, every site or generic setting (theme,
  events, the SEO panel), and a `PageViewRestriction` or `CollectionViewRestriction`;
- `apps.core.public_cache.purge_public_pages(reason)`, called by the **vendors** services (closure
  add, update and delete; storefront profile save, revert and logo; vendor status change) and the **events**
  services (publish, cancel, hide, restore). `vendors` and `events` do not import `seo`: the SEO app
  registers its listener in `AppConfig.ready`. A dry run purges nothing (the commit never happens).

An editor's autosave (`save_revision` on a live page, which writes only revision bookkeeping
fields) does not purge: publishing does. A change of the platform operator (a new row) purges too,
because its legal and tax text shows in the footer. The vendor and event purges also cover storefront
and catalog routes that are not in `PAGE_CACHE_URL_NAMES` yet: forward looking, they only matter now
for storefront content embedded in Wagtail pages. A listener that fails is logged and the page
stays stale until its 300 s lifetime ends.

Signals are connected per content model, never without a `sender`: a sender-less `post_delete`
receiver makes Django load every row before a delete and changes unrelated SQL.

**A shown price is never stale** (lane-a decision, 2026-11-28; full-cache drop for now, the hit rate
is measured on the STAGE soak). `apps.core.public_cache.purge_on_change(model, reason)` connects a
per-model `post_save` and `post_delete` that calls `purge_public_pages` (after the commit). It is
wired in each app's `ready()` so the direction stays catalog, tax, vendors, core to the registry,
never to `seo`: `Product` and `Variant` (price, sale, name, stock), `TaxRate` and
`VendorTaxProfile`, `Vendor` (`save_vendor`, `delete_vendor`, `set_business_only` and the profile)
and `VendorFeatureFlag`, and the Wagtail image (`MediaImage`) and document models. There is no
separate offer model: an offer is a sale price on a product (a variant has no sale fields, only a price override).

Also hooked: the product, variant, image and vendor texts, `PriceHistory`, `ProductImage`, `Brand`
and `VendorClosure`. **Bulk writes** (a queryset `.update()`, `bulk_create()` or `bulk_update()`)
send no signal, so each one calls `purge_public_pages` itself.
`apps/seo/tests/unit/test_public_cache_guard.py` fails when a bulk write on a purged model has no
purge. It reads the purged models from what is connected (`purge_on_change` and
`seo.signals.CONTENT_MODELS`) and also sees a write through `family()`, `_base_manager`, a related
manager (`product.images.update`) or a queryset kept in a variable. A write that really needs no
purge goes in its `ALLOWED` table with the reason (for example, `rotate_field_keys` only rewrites
ciphertext). `apps/seo/tests/integration/test_page_cache_purge_spy.py` checks each purge
behaviourally: after the commit, and none for a dry run. Keep `purge_public_pages` the single entry
point: no direct `page_cache` call from catalog or vendors.

**Cost on large imports:** every `Product` and `PriceHistory` save queues its own
`page_cache.invalidate_on_commit()` callback (one generation write each), so an import of N
products in one transaction does about 2N cache writes at commit. If the database fails during
that burst, each callback logs, but the `page_cache:purge_failed` alert e-mails once per repeat
window, not N times. Measure it on the STAGE soak. If it needs deduplication, do it per outermost transaction
only: a callback dropped together with a rolled-back savepoint must not swallow a later purge.

**Clock boundaries:** a sale (`sale_from`, `sale_to`), a tax version (`valid_from`, `valid_to`
of `TaxRate` and `VendorTaxProfile`, which change the gross price) and the platform operator
record (its country decides the anonymous price) take effect with no write. Each
app registers a provider with `apps.core.public_cache.register_boundary` (catalog:
`next_sale_boundary`; tax: `versioned_boundary(TaxRate, VendorTaxProfile)`; core: the operator, through
`versioned_boundary(PlatformOperator)`; each from its `ready()`), so `seo`
imports neither. On a miss the middleware reads the earliest future boundary as of the render
start and caps the stored lifetime to it (`page_cache_engine.cap_to_boundary`). A page rendered
across a boundary is not stored, and any error from a provider (logged) means the page is
not stored, never a 500; the lifetime is rounded down and a page with under a second left is not
stored. Cost: 4 aggregates on each miss (sales 1, tax 2, operator 1), no memo (a memo would serve a stale
boundary). If `next_sale_boundary` shows up in the slow-query log, add a partial index on
`sale_from`/`sale_to` `WHERE sale_price_net IS NOT NULL`.

Things that change a page without one of these calls **rely on the lifetime** (300 s): categories
edited without publishing.

## Language switcher

An anonymous visitor's switcher is plain `<a href>` links (SEO.6 3/3), so the page carries no CSRF
token from it and no `Vary: Cookie`, and can be stored. Each link is built on the server from the
page's own translated URLs (`language_links` in `apps/cms/templatetags/cms_tags.py`): never the
request's query string, `next` or the Referer. An untranslated object, a request that matched no
route (404, CSRF failure) and a secret-bearing URL lead to the target language's home (no notice:
it needs the session). Signed-in users and the Manager keep the CSRF POST to `switch_language`,
which also stores the preference. Other forms on a page (for example the consent banner, a search
or newsletter form) still carry their own token and still keep that page out of the cache.

## Commission rules

The `commission_terms` block (CMS.19) reads the platform's default `CommissionRule` on each request.
`apps.vendors.apps` registers `purge_on_change(CommissionRule)` (a new, closed or deleted rule drops
the cache) and `register_boundary(versioned_boundary(CommissionRule))` (a rule that starts or ends
at a clock time with no write caps the lifetime of a stored page at that moment). All scopes are
covered, not only the default: coarse but safe. Tests:
`apps/seo/tests/integration/test_page_cache_commission.py`.

## Not here yet

The cache is **not switched on** in production settings. Gates before switch-on (#1170): a real
cache-hit test through the middleware stack with no nonce in the hit; a shared cache directory or
backend for the task worker (two hosts need a shared backend: deploy note and system check); the
port stays in the key; a disallowed Host is logged without a traceback; `X-Page-Cache` only on
CMS routes; a slice for responsive renditions, the CWV budget and LCP < 2.5 s (measured on STAGE).

## Tests

`apps/seo/tests/unit/test_page_cache_engine.py` (pure rules) and
`apps/seo/tests/integration/test_page_cache.py` (middleware: nonce, CSRF, cookie and session never
stored, bypass cases, countdown, restriction mark, key taken before the render),
`apps/seo/tests/integration/test_page_cache_purge.py` (every purge trigger, on commit only, vendors
closures) and `apps/core/tests/integration/test_public_cache_purge.py` (the registry).
