# Dependency updates, security alerts and SBOM

Dependencies are updated by pull requests that go through CI like any other change (backlog
OPS.4, spec 12 §12.5). The configuration is in [`.github/dependabot.yml`](../../.github/dependabot.yml);
a unit test (`tests/unit/test_dependency_updates.py`) checks it against the published Dependabot
schema and against the rules below.

## What gets updated

| Ecosystem | Files | Update PRs |
|---|---|---|
| `uv` | `pyproject.toml`, `uv.lock` | Runtime and dev dependencies |
| `github-actions` | `.github/workflows/*.yml` | Actions referenced with `uses:` |
| `docker` | `Containerfile` | Base images (`uv`, `python`); tag and digest bumped together |

Rules:

- **Weekly**: every Monday at 05:00 UTC.
- **Minor and patch updates are grouped**: one PR per ecosystem (`python-minor-patch`,
  `actions-minor-patch`, `images-minor-patch`).
- **Major updates are not grouped**: one PR per dependency, so each can be read, tested and
  reverted on its own.
- **Django and Wagtail always get their own PR**, patches included: their releases carry
  deprecations and migrations.
- **The `uv` image always gets its own PR**: uv is still at 0.x, where a minor release can
  break things, so it stays out of `images-minor-patch`. CI runs the same uv: every
  `astral-sh/setup-uv` step pins `version:` to the Containerfile's uv, and a unit test checks
  it. Dependabot moves only the Containerfile, so its uv PR fails that test: replace it with a
  lane-a PR that moves both, after reading the release's breaking changes. Keep your local uv on
  the same release too: a newer uv can raise the `uv.lock` revision, and from 0.14 an older uv
  refuses to lower it again without `uv lock --refresh`.
- **Scripts carry no inline metadata** (`# /// script`): CI sets `UV_FROZEN=1`, and from 0.14 uv
  refuses to run such a script without its own lockfile. The tools run in the project
  environment, so their dependencies live in `uv.lock`, where pip-audit and osv-scanner read
  them. A test refuses a script with metadata and no lockfile.
- **The Python base image stays on the runtime minor** (3.13): moving to a new minor also
  changes `requires-python`, `.python-version` and CI, so it is a planned task, not a bot PR.
- **Cooldown**: a release is proposed only after 5 days (14 for Python majors; Dependabot has no
  per-semver cooldown for Actions and images), which gives the ecosystem time to spot a broken or
  hijacked release. Security updates skip the cooldown.
- **Hypothesis is pinned exactly** (`==` in `pyproject.toml`, every other dependency uses
  `>=`): the derandomized `ci` profile in `conftest.py` replays the same examples only on the
  same Hypothesis version, and Hypothesis releases several times a week. Its update PR moves the
  pin; when a property test fails there, the new examples found it, so read the failure as a
  finding, not as noise.
- **Labels** `dependencies` plus `python`, `github-actions` or `docker`; commit messages start
  with `OPS.4:`.

### Pins Dependabot does not cover

Dependabot's `docker` ecosystem reads only the `Containerfile`. The scheduled workflow
[`update-pins.yml`](../../.github/workflows/update-pins.yml) (OPS.15, owner decision Q-82) covers
the rest, every Monday at 05:30 UTC and on `workflow_dispatch`:

- every other image pinned by tag and digest outside workflow files: the Caddy image in
  `deploy/quadlet/` and the one `make db` runs. [`tools/update_pins.py`](../../tools/update_pins.py)
  finds them, moves the tag to the newest release of the same shape and major (a one-part tag such
  as `17` stays) and rewrites tag and digest together. One PR per image, labels `dependencies` and
  `docker`, title prefix `OPS.15:`;
- the pre-commit hook revisions: one PR from `pre-commit autoupdate`.

The workflow uses `GITHUB_TOKEN` only (owner decision, option B), with `contents` and
`pull-requests` write only, no app and no personal token, and pins its actions by commit SHA. Two
consequences:

- PRs opened with `GITHUB_TOKEN` start no CI by themselves: close and reopen each update PR by
  hand to run it.
- `GITHUB_TOKEN` cannot push changes to `.github/workflows/`, so image pins inside workflow files
  (the `postgres` service images, the syft fallback image) are never rewritten. The workflow
  lists them in the job summary of its `discover` job (`update_pins.py manual`) and lane-a bumps
  them by hand.

The Python minor version is the one bump
left to a planned task. `tests/unit/test_update_pins.py` fails when an image is not pinned by tag and
digest or is covered by neither Dependabot nor the workflow, and OPS.16 adds the image vulnerability
scan and the signed SBOM attestation.

### Why Dependabot and not Renovate

Dependabot is built into GitHub: no app to install, no token to manage and no extra service with
write access to the repository. It supports all three ecosystems we use, groups and cooldowns,
and it is the same system that raises the security alerts. Renovate is more configurable (for
example, it can also bump the Quadlet images), but that does not outweigh running a third-party
app with write access. If we need it later, its config is validated by the same tool
(`check-jsonschema --builtin-schema vendor.renovate`).

## Reviewing an update PR

Update PRs run the full CI: static checks (including `pip-audit`), unit and integration tests,
the container image build with its health check, E2E and the secret scan. Dependabot PRs get a
read-only token and no repository secrets; CI needs none. Never merge a red update PR, and never
skip a check to get one through.

1. **Read the PR body.** Dependabot links release notes and changelogs. For a group, look at each
   entry, not just the title.
2. **Check the lockfile diff.** New packages in `uv.lock` deserve a look, since a new transitive
   dependency is new code in production:
   `git diff origin/main -- uv.lock | grep '^+name'`. `uv tree --invert --package <name>` shows
   what pulls a package in.
3. **Runtime or dev?** A runtime package ends up in the image and in the Python SBOM; dev tools
   (pytest, ruff, mypy, stubs) only affect CI. Look harder at runtime updates.
4. **Major updates**: read the upgrade guide and list the breaking changes in a PR comment. If the
   code needs changes, push them to the Dependabot branch (Dependabot then stops rebasing it) or
   close the PR and add a task to the backlog. For Django and Wagtail also run
   `uv run python -Wd manage.py check --settings=mpmv.settings.test` and the tests with `-Wd` to see
   new deprecation warnings.
5. **Sensitive packages** need a careful human review, whatever the version jump: `cryptography`,
   `django-otp`, `webauthn`, `psycopg`, `django`, `gunicorn`, and later the payment provider
   SDK. The PR must say so in its review notes.
6. **Base images**: CI builds the image, runs it as non-root, migrates and passes the health
   check. Locally, `make image` and `make dev` check the same on Apple `container`.
7. **GitHub Actions majors**: check changed inputs and the permissions the action asks for.

Useful comments on a Dependabot PR: `@dependabot rebase`, `@dependabot recreate`,
`@dependabot ignore this major version`, `@dependabot ignore this dependency` (record why in the
PR). Merging follows the normal flow: green CI, then merge into `main`.

## Security alerts

Three things report known vulnerabilities:

- **Dependabot alerts** (repository *Security* tab) read the dependency graph and open
  **security update PRs** right away, outside the weekly schedule and without the cooldown.
  These are not grouped. Review them first.
- **`pip-audit`** (SEC.5) runs in the *Static checks* job of every CI build (`make audit`): a
  pinned pip-audit release (`PIP_AUDIT_VERSION` in the Makefile) checks the hashed requirements
  exported from `uv.lock`. pip-audit reports no severity, so there is no severity threshold:
  **every** known vulnerability fails the build, which covers high and critical ones and more.
  A new advisory can turn `main` red without a code change: fix it with the Dependabot security
  PR or `uv lock --upgrade-package <name>`. If no fixed version exists yet, add a reviewed entry
  to `tools/pip_audit_ignore.toml` (advisory id, package, backlog task, reason, `expires` at
  most 90 days ahead) and explain it in the PR. `tools/audit_ignores.py` turns the entries into
  `--ignore-vuln` flags and fails the audit once an entry has expired, so each exception is
  reviewed again. The audit needs the network, so it is not part of the offline `make check`.
- **osv-scanner** (SEC.5) scans `uv.lock` in the security nightly and reads the same reviewed
  list: `tools/audit_ignores.py --osv-config` writes its config, with one `[[IgnoredVulns]]` per
  entry and `ignoreUntil` set to `expires`. osv-scanner groups an advisory with its aliases and
  matches an ignore against every alias, so the id pip-audit prints (a CVE, say) also covers the
  GHSA that osv-scanner reports; an entry takes no other field. Never write an exception into
  the workflow.
- **The SBOMs** below can be scanned at any time, for example
  `grype sbom:build/sbom/mpmv-image-arm64.cdx.json` for the image's OS packages.

Repository settings (owner, *Settings → Advanced Security*, formerly *Code security*): dependency graph, Dependabot alerts
and Dependabot security updates must be on. Version updates need only this config file.

## SBOM

Every CI run and every release produce [CycloneDX](https://cyclonedx.org/) 1.6 JSON SBOMs: one of
the Python environment and one of the image for each architecture (ARC.13):

| SBOM | Produced by | Content |
|---|---|---|
| `mpmv-python.cdx.json` | `make sbom` (`cyclonedx-py`) | The production Python environment from `uv.lock`, no dev group, with licenses |
| `mpmv-image-amd64.cdx.json`, `mpmv-image-arm64.cdx.json` | syft (`anchore/sbom-action`) | The built image for that architecture: Debian packages, Python and every package in the virtualenv |

When `anchore/sbom-action` cannot download syft, CI and the release fall back to the official
syft image (`anchore/syft:<tag>` through `docker run`, in `ci.yml` and `release.yml`). That tag
is not in the Dockerfile ecosystem, so Dependabot never bumps it: update it by hand in both
workflows when you update the action.

Where to find them:

- **CI**: the `sbom-python`, `sbom-image-amd64` and `sbom-image-arm64` artifacts of each run
  (*Actions → run → Artifacts*).
- **Releases**: attached to the GitHub release of each `vX.Y.Z` tag by `release.yml`, next to
  the image `ghcr.io/<owner>/mpmv-app:X.Y.Z` they describe.
- **Locally**: `make sbom` writes `build/sbom/mpmv-python.cdx.json`; with syft installed,
  `syft mpmv-app:dev -o cyclonedx-json` describes a local image.
