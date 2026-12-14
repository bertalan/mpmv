# Security scan triage (SEC.5)

The weekly `security-stage` workflow runs OWASP ZAP (baseline) and nuclei against a deployed
environment (`deploy/ci/stage-scan.sh`). The log shows only plugin ids, risk levels and counts;
reports stay on the runner. This page records the alerts we fixed and the ones we accept.

## Fixed

- ZAP 10098, Cross-Domain Misconfiguration (medium): WhiteNoise sent
  `Access-Control-Allow-Origin: *` on every static file. `WHITENOISE_ALLOW_ALL_ORIGINS = False`
  in `mpmv/settings/live.py`; Caddy and the media view never sent it. Tests:
  `tests/integration/test_security_headers_by_response_type.py`,
  `tests/unit/test_proxy_security_headers.py`.
- ZAP 90004, missing `Cross-Origin-Resource-Policy` (low): `same-origin` on every response
  (`CrossOriginResourcePolicyMiddleware`, ownership in `docs/dev/security-headers.md`; and the Caddy `security_headers` snippet for what Caddy
  answers itself).

## Accepted (ignored in `deploy/ci/zap-rules.tsv`, one line per plugin id)

- 90004, `Cross-Origin-Embedder-Policy` not set: `require-corp` would block the Stripe Payment
  Element and consent-gated third-party embeds, which load without CORP headers.
- 10110, Dangerous JS Functions (low): the only match is `eval(` and `new Function(` inside the
  vendored htmx 2.0.4 (`apps/themes/static/vendor/htmx.min.js`, hx-on and `js:` expressions).
  The layout sets `allowEval: false` (`themes/base/templates/layouts/base.html`) and the CSP has
  no `'unsafe-eval'`, so the code never runs. Our own JS has no such calls.
- 10202, Absence of Anti-CSRF Tokens (medium; accepted by the owner, 2026-11-17): the cookie
  consent banner and the cookie settings page post to `consent_save`, which is CSRF-exempt by
  design. Pages are served from a shared cache, so they cannot carry a per-visitor token; the view
  refuses cross-site requests, is rate-limited per IP and only stores the visitor's own consent
  cookie. ZAP cannot scope an ignore to a URL or a form, so `IGNORE 10202` is plugin-wide: the
  scan no longer signals a new form without a CSRF token anywhere. The scan log still prints one
  `accepted: plugin <id> <name> (<risk>)` line per ignored alert, so accepts stay visible.
  `tests/unit/test_post_forms_csrf.py` is the real gate: it sweeps every `*.html` under `apps/`,
  `themes/` (theme overrides included) and `templates/`, per form, and fails if any template other
  than the three listed consent templates (the ride theme's banner override is listed beside the
  base banner) posts a form without `{% csrf_token %}`. It does not see forms built in Python or JS.

The first two ids cover only these cases: 90004 is also raised for CORP, which is fixed above, and a
regression would be hidden by the ignore. The header tests above are what guards CORP.

## Re-triage

1. Run the workflow; any new alert at medium or higher fails it and is listed by plugin id.
2. Decide: fix it (with a test), or accept it. An accept needs a reason line in this page and one
   line in `zap-rules.tsv`; `tests/unit/test_stage_scan_report.py` checks the two agree.
3. On a htmx or other vendored library bump, recheck 10110 with
   `grep -c "eval(\|new Function" <file>` and confirm `allowEval` is still `false`.
4. To audit the ignores, remove a line locally and run the scan against STAGE from the workflow.

## Release image scan (OPS.16)

The release workflow scans each architecture's image with Grype (`anchore/scan-action`, pinned by
commit) right after the image SBOM and before the image is pushed, so a failing image never gets
a registry digest. `tools/image_scan_check.py` reads the JSON report and fails the job when:

- a finding of severity critical or high has a fix available and its id is not listed in
  `security/scan-exceptions.yml`; or
- an entry in that file is incomplete or expired.

Findings with no fix yet never block. The checker prints the vulnerability database build date
and the number of exceptions in force to the job log.

### Exceptions

Add an entry only in a PR that explains it:

```yaml
exceptions:
  - id: CVE-2099-0000   # the id as Grype prints it
    reason: "Why the finding cannot be reached or fixed now"
    expires: 2027-01-31   # a date at most 90 days ahead
```

An expired entry fails the release again, so the exception gets reviewed instead of living
forever; extending the date is a normal PR. `.github/CODEOWNERS` assigns the file to the
owner account, so any change, an extended expiry included, needs that review (enforcing it needs
the "Require review from Code Owners" branch protection rule).

Run it locally against a report: `uv run python tools/image_scan_check.py report.json`.

### Later slices

Signed SBOM and provenance attestation, the weekly scan of the latest released image with one
issue per new finding, and the downloadable release evidence are tracked in OPS.16 and not yet
in place.
