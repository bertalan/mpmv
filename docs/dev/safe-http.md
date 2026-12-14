# SSRF-guarded outbound HTTP (MIG.12)

`apps/core/safe_http.py` is the only client for URLs that a person, a feed or a connector chose
(staff, vendors, supplier feeds, source connectors; spec 13 §13.2, SEC.9). Fixed provider URLs
(payments, VIES, captcha, geocoding) keep using `apps/core/outbound.py`.

```python
from apps.core.safe_http import safe_get

response = safe_get(url, max_bytes=2_000_000, timeout=(5, 15))
```

What the guard does:

- Allows `https` only, unless `allowed_schemes=("https", "http")`; ports 443 (and 80 for http).
- Refuses userinfo, control characters, spaces, backslashes, zone ids, IPv4 written in decimal,
  octal or hex, `localhost` and `*.localhost`. An IDN host is converted to punycode and judged in
  that form.
- Resolves the host itself and refuses the host if any answer is loopback, private, link-local,
  CGNAT, multicast, reserved, unspecified, a cloud metadata address, or an IPv4-mapped, NAT64 or
  6to4 wrapper of one of those (also the deprecated 192.88.99.0/24 relay range).
- Connects to the vetted IP (no second lookup); the name is kept for SNI, certificate and `Host`.
- Refuses redirects by default. With `max_redirects=n` every hop repeats all the checks.
- Tries each vetted address in turn when a connection fails; all of them were vetted.
- Enforces a total `deadline` (default 30 s) over the DNS lookup, the dial, the TLS handshake, the
  status and header lines and the body, besides the per-step `timeout`: a watchdog shuts the
  socket down when it runs out, so a trickling server cannot hold a worker.
- Validates caller headers before any I/O: a value with CR, LF, NUL or other control characters,
  or outside latin-1, raises `UnsafeHeader` naming the header, never the value. `Host`,
  hop-by-hop headers, `Content-Length` and `Proxy-*` are dropped; `Accept-Encoding` is always
  `identity` (the client never decompresses, so a caller must not either without its own cap).
- Never follows an https to http redirect, even when `http` is allowed for the first hop.
- Response headers are looked up case-insensitively; repeated headers are joined with ", ".
- On a redirect to another origin it drops the caller's credential headers (only Accept,
  Accept-Language and User-Agent survive).
- Reads the body in chunks and raises `ResponseTooLarge` past `max_bytes`.
- Raises typed errors (`SafeHttpError` subclasses); messages never carry the query or credentials.

Not in this slice: per-connector rate limit, retries with `Retry-After`, the per-call log line,
the connector interface and the `wordpress_db` wrapper (later MIG.12 slices). There is no
allow-list for internal hosts; add one only with an owner decision.

New outbound call sites are registered in `OUTBOUND_CALL_SITES` in
`tests/security/test_integration_attacks.py`.

Callers: `apps/ingest/image_fetch.py` (ING.6, vendor photo references: https only, 3 redirects, the
upload size cap). It calls `safe_get`, so it needs no `OUTBOUND_CALL_SITES` line.

`apps/ingest/adapters/store_api_transport.py` (ING.3, the Store API transport) is the second
caller. Its rules: https only (`allowed_schemes=("https",)`), no redirects (`max_redirects=0`), and
a request only to an origin on the source's allow-list (`TransportLimits.allowed_origins`); any
other origin raises `StoreApiHttpError` before a request is made. It also passes the byte cap, the
connect/read timeouts and a total deadline. Every failure is a fixed-text `StoreApiError`: the URL,
its query, caller headers (an API key header, say) and the guard's own message never reach an
error, and the cause is dropped. It needs no `OUTBOUND_CALL_SITES` line either.

The photo fetcher is https only. A feed with `http://` photo URLs is not broken: each such photo is
refused as `UnsafeUrl` and counted as an error in the run, and the batch goes on. Ask the vendor
for https URLs. Dry-run change sets and the "rejected" log line show a photo reference without
userinfo, query or fragment.
