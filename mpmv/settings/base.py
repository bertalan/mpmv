"""Settings shared by every environment."""

import os
import tempfile
from pathlib import Path
from typing import Any

import dj_database_url
import django_stubs_ext
from django.utils.csp import CSP

from .env import (
    env_bool,
    env_flags,
    env_float,
    env_int,
    env_list,
    env_secret_list,
    env_str,
    map_tile_origin,
    map_tile_upstream_url,
)
from .languages import language_settings

# Allows `models.DecimalField[Any]`-style generics at runtime (django-stubs).
django_stubs_ext.monkeypatch()

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = env_str("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")

# Bounded contexts, one app each (spec 01 §1.3). Order follows the dependency graph.
LOCAL_APPS = [
    "apps.core",
    "apps.accounts",
    "apps.vendors",
    "apps.catalog",
    "apps.tax",
    "apps.shipping",
    "apps.cart",
    "apps.orders",
    "apps.payments",
    "apps.ledger",
    "apps.trust",  # vendor trust badges (TRU.1, spec 16): reads vendors; read by seo and manager
    "apps.ingest",
    "apps.fitment",  # scheme and nodes of the garage (FIT.1, spec 17): above catalog, below cms
    "apps.cms",
    "apps.events",  # event pages (EVT.1, spec 15): after cms, whose locales its indexes need
    "apps.themes",  # frontend themes (THM.1, spec 14): imports only core and Wagtail
    "apps.seo",
    "apps.compliance",
    "apps.api",
    "apps.mcp",
    "apps.manager",  # the Manager backoffice (CORE.17): an adapter like api, no tables
    "apps.seed",  # demo data seed (ARC.10): above every app, imported by none
]

# Demo data seed (ARC.10, docs/dev/demo-seed.md): off unless allowed. Dev and test allow it;
# STAGE opts in with MPMV_ALLOW_SEED=1. LIVE_DATA marks an environment holding real data
# (live.py): the seed never runs there, and the `seed.E001` check fails if it is allowed.
ALLOW_SEED = env_bool("MPMV_ALLOW_SEED", default=False)
# Public STAGE demo (ARC.22) and the search engine floor (SEO.8, D-35): either one makes every
# response noindex (meta, X-Robots-Tag and robots.txt). STAGE sets FORCE_NOINDEX itself.
DEMO_MODE = env_bool("MPMV_DEMO_MODE", default=False)
FORCE_NOINDEX = env_bool("MPMV_FORCE_NOINDEX", default=False)
LIVE_DATA = False
# Secret key of the privacy pseudonyms (apps.core.privacy: counters, suppression list, L-3). Kept
# outside the database, apart from SECRET_KEY so rotating one does not change the other. Empty
# falls back to SECRET_KEY: fine in dev and tests; LIVE and STAGE refuse it (core.E901).
PRIVACY_PEPPER = env_str("MPMV_PRIVACY_PEPPER", "")
# True only in mpmv.settings.stage: the checks that guard LIVE (e.g. payments.E003) apply there too.
STAGE = False

INSTALLED_APPS = [
    # Django's admin with the self-service password change audited (SEC.4).
    "apps.accounts.admin_apps.AuditedAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",  # range fields and exclusion constraints (validity periods)
    # Task queue tables, admin and `manage.py procrastinate`; used only via apps.core.tasks.
    "procrastinate.contrib.django",
    # API v1 (CORE.7): serves the Swagger UI from local static files, without inline scripts.
    "ninja",
    # Second factors (CORE.4): device framework and TOTP devices; passkeys and recovery codes
    # are accounts models. Listed before accounts so its admin can unregister the raw device admin.
    "django_otp",
    "django_otp.plugins.otp_totp",
    # Wagtail (CMS.1, ADR-0001): pages, snippets, images (I18N.3) and the editors' admin. No
    # embeds, forms or redirects yet: later CMS tasks add them when a page type needs them.
    # Documents only because wagtail-localize's editor imports their models; its admin menu is
    # hidden (apps.cms.wagtail_hooks) until a page type needs documents.
    "wagtail.sites",
    "wagtail.users",
    "wagtail.snippets",
    "wagtail.images",
    "wagtail.documents",
    "wagtail.search",
    "wagtail.admin",
    "wagtail.contrib.settings",  # BaseSiteSetting for the per-site theme (THM.1)
    "wagtail.contrib.routable_page",  # `routablepageurl` for the blog's author pages (CMS.3)
    "wagtail.contrib.forms",  # editor-built form pages and their stored submissions (CMS.13)
    "wagtail",
    "modelcluster",
    "taggit",
    *LOCAL_APPS,
    # Translation of CMS pages and snippets (I18N.3, spec 09). After the local apps, so the
    # CSP-safe copies of its admin templates in apps/cms/templates take precedence.
    "wagtail_localize",
]

# Background jobs (ADR-0004): cron schedules are read in BUSINESS_TIME_ZONE by this hook.
PROCRASTINATE_ON_APP_READY = "apps.core.tasks.on_app_ready"

MIDDLEWARE = [
    # Outermost, so it wraps SecurityMiddleware's own HTTPS 301 too (SEC.5 triage, SEC.12).
    "apps.core.middleware.CrossOriginResourcePolicyMiddleware",
    "apps.core.middleware.RequestIdMiddleware",  # OPS.2: id for the logs, X-Request-ID
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "apps.cms.middleware.WagtailAdminPickerNonceMiddleware",  # Wagtail's inline pickers (CMS.1)
    "apps.cms.middleware.VideoEmbedCspMiddleware",  # frame-src for a page with a video (THM.14)
    "apps.core.middleware.PermissionsPolicyMiddleware",
    "apps.seo.middleware.ForceNoindexMiddleware",  # X-Robots-Tag when forced (SEO.8)
    # With the other header middleware, so responses returned early by an inner middleware
    # (CommonMiddleware's APPEND_SLASH redirect, LIVE's static files) carry it too (SEC.5).
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.BusinessZoneMemoMiddleware",  # ARC.27: one zone lookup per request
    "apps.themes.middleware.ThemeMiddleware",  # the site's theme for the template loader (THM.1)
    # EVT.14: no cookie and no `Vary: Accept-Language` on tiles; outside Session and Locale.
    "apps.core.middleware.TileResponseNeutralMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "apps.fitment.middleware.GarageSignOutMiddleware",  # FIT.6: the garage cookie at sign-out
    "django.middleware.locale.LocaleMiddleware",
    "apps.core.middleware.LanguageRedirectMiddleware",  # retired language prefixes (I18N.15)
    # SEO.6: anonymous CMS pages from the cache. After Locale (the key has the language), before
    # CSRF, authentication and messages (a hit costs no query and holds nothing per request).
    "apps.seo.middleware.PageCacheMiddleware",
    # OPS.5: the Django admin answers the normal 404 outside the networks; before CommonMiddleware
    # so `/django-admin` gets no slash redirect, after Locale and Theme for the normal 404 page.
    "apps.core.middleware.AdminNetworkAllowlistMiddleware",
    "django.middleware.common.CommonMiddleware",
    # CAT.6: legacy redirect rules on a 404 (after CAT.5) and GET ?add-to-cart= to the product.
    "apps.catalog.middleware.LegacyRedirectMiddleware",
    # CAT.5: a 404 on a product's old slug becomes a 301 to its current slug.
    "apps.catalog.middleware.OldProductSlugRedirectMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    # SEC.14: rate limit and captcha for Wagtail's page view restriction forms (after CSRF).
    "apps.cms.middleware.PageRestrictionProtectionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # CORE.24: the per-user session index (last use) and the session a self-service change keeps.
    "apps.accounts.middleware.SessionIndexMiddleware",
    # I18N.12: the stored language of a signed-in user on unprefixed areas (Manager, account).
    "apps.accounts.middleware.PreferredLanguageMiddleware",
    # SEC.5: pages for a signed-in user are never stored by a shared cache.
    "apps.core.middleware.PrivateCacheForSignedInUsersMiddleware",
    # CORE.4: which device verified the session, then confine required roles to the MFA pages.
    "django_otp.middleware.OTPMiddleware",
    "apps.accounts.middleware.MfaRequiredMiddleware",
    # CORE.28: a sign-in found the password in a breach: the change page before any other page.
    "apps.accounts.middleware.BreachedPasswordMiddleware",
    "apps.accounts.middleware.SessionLevelMiddleware",  # CORE.25 (D-32): the passkey window timers
    # CORE.17: one gate per Manager space (404, login or MFA) for every URL under /manager/.
    "apps.manager.middleware.ManagerGateMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # EVT.3: wagtail-localize's views keep the event moderation rules (hidden, review).
    "apps.events.middleware.LocalizeEventGuardMiddleware",
]

# CAT.5/CAT.6: how long a browser or proxy keeps a 301 (or a 410) of a redirect rule, so a rule
# staff change, delete or let expire stops applying within a day; capped at the rule's expiry.
REDIRECT_PERMANENT_MAX_AGE = 24 * 60 * 60

# Custom user from the first migration (CORE.1): email login, preferred language.
AUTH_USER_MODEL = "accounts.User"
# Lockout and captcha checks run first, before any password is checked (CORE.5).
AUTHENTICATION_BACKENDS = [
    "apps.accounts.backends.LoginProtectionBackend",
    # Vendors do not get the Wagtail admin (spec 15): before ModelBackend, whose groups grant it.
    "apps.vendors.backends.VendorAdminRefusalBackend",
    # CORE.28: the password sign-in with the breached-password check (fail-open).
    "apps.accounts.backends.BreachCheckBackend",
    # Still listed: sessions signed in before CORE.28 and explicit `backend=` logins name it.
    "django.contrib.auth.backends.ModelBackend",
]

# Multi-factor authentication (CORE.4, spec 02 §2.2). Staff and superusers must verify a second
# factor (TOTP or passkey) before any page; each dotted path below names an extra
# `check(user) -> bool` that makes MFA mandatory for more roles. Every vendor member, owner or
# staff, must use MFA (owner decision Q-09).
MFA_REQUIRED_POLICIES: list[str] = [
    "apps.vendors.services.is_vendor_member",  # all vendor members (CORE.2)
    "apps.cms.services.can_access_cms_admin",  # Wagtail editors, staff or not (CMS.1)
]
MFA_STEP_UP_MAX_AGE = 300  # seconds a verification counts as fresh for sensitive actions
# Step-up for sensitive views of apps that cannot import accounts (the core audit log view, SEC.4).
STEP_UP_DECORATOR = "apps.accounts.decorators.step_up_required"
# Path prefixes whose requests (polling) do not count as activity for the passkey window (CORE.25).
SESSION_LEVEL_POLL_PATHS: tuple[str, ...] = ()
LEVEL_DECORATOR = "apps.accounts.decorators.requires_level"  # CORE.25 (D-32)
# Shop ownership for the passkey levels (D-32 amendment 2026-11-14): accounts never imports vendors.
SHOP_OWNER_CHECK = "apps.vendors.services.is_vendor_owner"
# ORD.20: who may confirm a shop's order actions (an amendment refund, an address change) with a
# passkey: an active member with the ORDERS right, re-checked on each call.
SHOP_ORDERS_CHECK = "apps.vendors.services.handles_orders"
# Role-matrix check (CORE.18) for admin pages of lower apps, which cannot import the Manager.
PLATFORM_SECTION_CHECK = "apps.manager.access.may_access_section"
# The Manager login (CORE.17): where the Manager gate sends anonymous visitors.
LOGIN_URL = "login"
# Whether product cards link to a product page. The CAT.7 product page is routed, so this is True;
# the switch stays so that a deployment without the page can never render a link that answers 404.
PRODUCT_PAGES_ROUTED = True
MFA_LOGIN_URL = LOGIN_URL  # /account/login/: the django-admin login is loopback-only (OPS.5)
# Secure action links in emails (CORE.15, spec 02): validity of a link unless its purpose sets
# its own, and Continue POSTs allowed per client IP every 15 minutes.
ACTION_LINK_MAX_AGE = 72 * 3600  # seconds
ACTION_LINK_RATE_LIMIT = 30
# CORE.33: customer password reset. A link lives one hour; limits per 15 min (IP) and per hour
# (address, silent so a real and an unknown address look alike).
PASSWORD_RESET_TIMEOUT = 3600  # seconds
PASSWORD_RESET_IP_LIMIT = 10
PASSWORD_RESET_EMAIL_LIMIT = 3
# Vendor claim (VEN.24): validity of a claim link, wrong VAT numbers or TINs before the claim
# locks (staff then regenerate the link), and claim-page POSTs allowed per IP every 15 minutes.
VENDOR_CLAIM_LINK_MAX_AGE = 72 * 3600  # seconds
VENDOR_CLAIM_MAX_FAILURES = 5
VENDOR_CLAIM_RATE_LIMIT = 20
# Storefront profile saves per vendor owner per hour (CORE.9): each one emails the moderators.
VENDOR_PROFILE_SAVE_LIMIT = 20
VENDOR_PROFILE_VENDOR_SAVE_LIMIT = 30  # all owners of one vendor together
# Public "Sell with us" application (VEN.22): validity of the email confirmation link, and
# confirm-page POSTs allowed per IP every 15 minutes (the form uses the registration limit).
VENDOR_APPLICATION_LINK_MAX_AGE = 72 * 3600  # seconds
VENDOR_APPLICATION_RATE_LIMIT = 20
# Public search page (CAT.27): searches allowed per client IP per minute (the query is not
# counted when empty); a client over it gets a 429.
SEARCH_RATE_LIMIT = 30
# Editor-built form pages (CMS.13): submissions allowed per client IP every 15 minutes (over it
# a 429), and the largest POST body accepted (over it a 400); neither stores anything.
FORM_PAGE_RATE_LIMIT = 10
FORM_PAGE_MAX_SUBMISSION_BYTES = 32 * 1024
# Unconfirmed applications (owner decision D-24, VEN.22): the account and its applicant vendor
# are deleted this many days after the request, and one reminder goes out after this many hours.
VENDOR_APPLICATION_RETENTION_DAYS = 3
VENDOR_APPLICATION_REMINDER_HOURS = 48
# Review window for storefront logo changes (CORE.9, owner decision Q1): the previous logo file is
# kept this many days so staff can restore it with a revert; then a job deletes it.
VENDOR_LOGO_REVIEW_DAYS = 14
MFA_ISSUER = "MPMV"  # name shown in authenticator apps and passkey prompts
OTP_TOTP_ISSUER = MFA_ISSUER
OTP_ADMIN_HIDE_SENSITIVE_DATA = True

# Vendor deletion (CORE.14): `vendors` cannot import the apps above it (spec 01 §1.3). Each dotted
# path names a `hook(vendor, changes)` that adds one delete to the deletion's ChangeSet per row
# the deletion cascades to, so every such row gets its own AuditLog entry.
VENDOR_DELETION_AUDIT_HOOKS: list[str] = [
    "apps.api.services.vendor_key_deletions",  # the vendor's API keys (CORE.13)
]
# Vendor closure (CORE.14, VEN.21): each dotted path names a `hook(vendor, *, ctx, dry_run) ->
# ChangeSet` that revokes, audited, what only an active vendor may hold. Run when a vendor is
# closed, and again when it is reopened (rows a closure left behind); its changes join the
# closure's or reopen's ChangeSet.
VENDOR_CLOSURE_HOOKS: list[str] = [
    "apps.api.services.revoke_vendor_keys",  # the vendor's API keys
]

# Freezes of a vendor's open orders (CMP.5 part 4): each hook takes the vendor and returns True
# when its orders must not move (a vendor closed by a termination notice, until staff review it).
# `orders` cannot import `compliance`, so the path is named here.
ORDER_FREEZE_HOOKS: list[str] = ["apps.compliance.services.orders_frozen"]
# ORD.20: a consumer withdrawal registered on a vendor order (CMP.6) blocks new amendments; each
# hook takes the vendor order and returns True when one is registered.
ORDER_WITHDRAWAL_HOOKS: list[str] = ["apps.compliance.withdrawal.has_withdrawal"]
# ORD.30: the same two rules for a page of packages at once (constant queries): the freeze hook
# takes the vendors and returns the ids of the frozen ones, the withdrawal hook takes vendor order
# ids and returns those with a registered withdrawal.
ORDER_FREEZE_BATCH_HOOKS: list[str] = ["apps.compliance.services.frozen_vendor_ids"]
ORDER_WITHDRAWAL_BATCH_HOOKS: list[str] = ["apps.compliance.withdrawal.withdrawn_vendor_order_ids"]
# ORD.20: the ledger carries out the PAY.4 refund of an amendment's decrease and of a cancel of
# the rest, in the transaction of the change (orders cannot import the ledger).
ORDER_AMENDMENT_REFUND_HOOK = "apps.ledger.refunds.refund_amendment"
ORDER_CANCEL_REST_REFUND_HOOK = "apps.ledger.refunds.refund_rest_of_package"
ORDER_CANCEL_PACKAGE_REFUND_HOOK = "apps.ledger.refunds.refund_cancelled_package"
# ORD.20: the refund of an amendment or a cancel of the rest is recorded with the change and
# submitted to the provider right after it commits (retried by the ledger's sweep on failure).
ORDER_REFUND_SUBMIT_HOOK = "apps.ledger.refunds.submit_pending_refund"
# PAY.1: the callable `place_order` uses to start the payment (orders cannot import payments).
ORDER_PAYMENT_STARTER = "apps.payments.checkout.start_payment"
# PAY.1: the callable that fetches the browser-side secret of an order's payment from the provider
# (`(provider_ref, order_ref) -> str`); the secret is never kept in the session.
ORDER_PAYMENT_BROWSER_HOOK = "apps.payments.checkout.client_secret_for"
# PAY.3: True because a paid order now posts the vendor ledger lines and queues one transfer per
# vendor package (apps.ledger.settlement). Were it False, a payment would stay whole on the
# platform account (against D-08) and `manage.py check` would refuse LIVE_DATA (payments.E004).
PAYMENTS_TRANSFERS_WIRED = True

# Allowed vendor countries (CMP.13): `core` cannot import `vendors`, so this names the function
# that lists the active vendors established outside a new allowed set.
VENDORS_OUTSIDE_COUNTRIES_HOOK = "apps.vendors.services.active_vendors_outside"

ROOT_URLCONF = "mpmv.urls"
WSGI_APPLICATION = "mpmv.wsgi.application"
ASGI_APPLICATION = "mpmv.asgi.application"

# Templates (spec 14 §14.3): the active theme and its parents up to `base` first, then the
# project and app directories. The theme loader caches per (theme, name) itself; Django's
# cached.Loader (keyed by name only) wraps only the theme-independent loaders.
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.csp",
                "apps.themes.context_processors.theme",
                "apps.themes.context_processors.release",
            ],
            "builtins": [
                "apps.seo.templatetags.seo_robots",
                "apps.seo.templatetags.seo_links",
                "apps.seo.templatetags.seo_meta",
                "apps.seo.templatetags.consent",
            ],
            "loaders": [
                "apps.themes.loaders.ThemeLoader",
                (
                    "django.template.loaders.cached.Loader",
                    [
                        "django.template.loaders.filesystem.Loader",
                        "django.template.loaders.app_directories.Loader",
                    ],
                ),
            ],
        },
    },
]

# Frontend themes (THM.1, spec 14): one directory per theme, each with a theme.toml manifest.
# A Wagtail Site's ThemeSettings picks its theme; MPMV_THEME_DEFAULT is the fallback (system
# check themes.E002 fails when it names no registered theme), then `base`.
MPMV_THEMES_DIR = BASE_DIR / "themes"
MPMV_THEME_DEFAULT = env_str("MPMV_THEME_DEFAULT", "") or "base"

# MIG.1 legacy source connector: table prefix of the legacy database. A fake default on purpose;
# the real prefix lives only in the deployment environment, never in versioned files.
MPMV_LEGACY_DB_PREFIX = env_str("MPMV_LEGACY_DB_PREFIX", "") or "legacy_"
# Built theme CSS (THM.2): `make assets` writes themes/<slug>/{tokens,theme}.css here
# (git-ignored); ThemeAssetsFinder serves it to runserver and collectstatic.
MPMV_THEME_BUILD_DIR = BASE_DIR / "build" / "themes"
# Help/contact link shown in the same place in the header and footer of every public page
# (THM.3, WCAG 3.2.6 consistent help); empty = no help link until a contact page exists.
MPMV_HELP_URL = env_str("MPMV_HELP_URL", "")
# The deployed release (OPS.14): baked into the image by the Containerfile (never set in the
# server env file, which would override it), shown to staff only.
MPMV_VERSION = os.environ.get("MPMV_VERSION", "") or "dev"
# The vendor guide the help dialog links on vendor-facing screens (ARC.32); empty = no link.
MPMV_VENDOR_GUIDE_URL = env_str("MPMV_VENDOR_GUIDE_URL", "")

# Origins a video block may embed (THM.14): added to the CSP `frame-src` of a page that renders a
# video, and the block refuses an address whose embed is elsewhere. Comma separated plain https
# origins (cms.E003 refuses anything else); an empty value disables video embeds.
MPMV_VIDEO_EMBED_ORIGINS = env_list(
    "MPMV_VIDEO_EMBED_ORIGINS", "https://www.youtube-nocookie.com,https://player.vimeo.com"
)

# Consent provider (SEO.9, D-10): the name of the consent tool in use. `self-hosted` is our own
# minimal banner; an operator adds another by naming its class in MPMV_CONSENT_PROVIDERS
# ({name: "dotted.path.Class"}) and selecting the name here (docs/dev/consent-providers.md). An
# unknown name fails the seo.E001 system check.
MPMV_CONSENT_PROVIDER = env_str("MPMV_CONSENT_PROVIDER", "self-hosted")
MPMV_CONSENT_PROVIDERS: dict[str, str] = {}

# PostgreSQL is the only datastore (ADR-0001).
DATABASES = {
    "default": dj_database_url.parse(
        env_str("DATABASE_URL"), conn_max_age=60, conn_health_checks=True
    ),
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    # CORE.28: a password found in a breach is refused when set (fails open if the service is down).
    {"NAME": "apps.accounts.breach.BreachedPasswordValidator"},
]

# Breached-password check (CORE.28): Have I Been Pwned range API, k-anonymity (5 hash characters).
BREACH_CHECK_ENABLED = env_bool("MPMV_BREACH_CHECK_ENABLED", default=True)
BREACH_CHECKER = "apps.accounts.breach.HibpRangeChecker"
BREACH_CHECK_URL = env_str("MPMV_BREACH_CHECK_URL", "https://api.pwnedpasswords.com/range/")

# Site languages (spec 09, D-18, I18N.15): MPMV_LANGUAGES, an ordered list of codes; the first is
# the primary (source) language without URL prefix. Default: en,it (DE/FR/ES wait for the
# I18N.19 review). Checked by core.E911.
LANGUAGE_CODE, LANGUAGES = language_settings(env_list("MPMV_LANGUAGES"))
USE_I18N = True
LOCALE_PATHS = [BASE_DIR / "locale"]

# Transactional email (ARC.16, docs/dev/transactional-email.md). Every email goes through the
# outbox (`apps.core.services.enqueue_email`) and the `EmailSender` named here: the console
# backend until ARC.19 adds the EU provider's adapter (provider choice pending, Q-48). The
# provider webhook (`/webhooks/email/`) is off while MPMV_EMAIL_WEBHOOK_SECRET is empty. Empty
# variables mean the defaults below; settings holding live data refuse the console sender and a
# localhost address (system checks core.E501, core.E502).
# Django's own mail layer (OPS.7): set explicitly, because the implicit default mailer goes away
# in Django 2028 (RemovedInDjango2028Warning). Only Wagtail's admin mail uses it (Wagtail email
# management is off); everything we send goes through EMAIL_SENDER. Same backend as the old
# implicit default, so behaviour does not change.
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.smtp.EmailBackend"}}
EMAIL_SENDER = env_str("MPMV_EMAIL_SENDER", "") or "apps.core.mail.ConsoleEmailSender"
DEFAULT_FROM_EMAIL = env_str("MPMV_EMAIL_FROM", "") or "no-reply@localhost"
EMAIL_WEBHOOK_SECRET = env_str("MPMV_EMAIL_WEBHOOK_SECRET", "")
EMAIL_FEEDBACK_PARSER = (
    env_str("MPMV_EMAIL_FEEDBACK_PARSER", "") or "apps.core.mail.SignedJsonFeedback"
)

# Wagtail (CMS.1, spec 10). Page locales follow LANGUAGES: apps.cms creates a Locale row for each
# language after every migrate. The editors' admin is at /admin/ (mpmv/urls.py).
WAGTAIL_SITE_NAME = "MPMV"
WAGTAIL_I18N_ENABLED = True
# Approval publishes the reviewed revision, not a later draft (EVT.3): apps/core/workflows.py.
WAGTAIL_FINISH_WORKFLOW_ACTION = "apps.core.workflows.publish_reviewed_revision"
WAGTAIL_CONTENT_LANGUAGES = LANGUAGES
# The public address of the site, in Wagtail's admin emails and previews. The localhost fallback
# is for a developer machine: `check --deploy` fails on LIVE and STAGE without it (cms.E001).
SITE_BASE_URL = env_str("MPMV_BASE_URL", "") or "http://localhost:8000"
WAGTAILADMIN_BASE_URL = SITE_BASE_URL
# One image model for CMS pages, products (CAT.4), vendor logos and banners (spec 10 §10.2). Set
# before any image exists: the licence and credit fields come with CMS.8.
WAGTAILIMAGES_IMAGE_MODEL = "core.MediaImage"
# Upload limits (SEC.2, apps.core.uploads; values decided on PR #164). Wagtail's form checks the
# size and the pixels; MediaImage checks all of them on every path and re-encodes the stored
# original. A still image decodes at most 60 megapixels (45-60 MP camera originals); above it,
# it is refused. An animation (GIF, WebP, APNG: logos and banners, not photos) decodes at most 16
# megapixels, all its frames together. Both are checked on the headers, before any frame is
# decoded. An original over 40 megapixels is downscaled (same aspect ratio) when re-encoded, so
# stored originals and their renditions stay within 40. 300 frames bound the CPU an animation of
# tiny frames costs (each frame is decoded and re-encoded).
# Memory: Pillow holds 4 bytes a pixel. Measured on PR #164: a 100-megapixel still image peaked
# at about 600 MB of RSS while re-encoded (the decoded original, 400 MB, plus the stored
# 40-megapixel copy, 160 MB), an animated WebP of 100 megapixels at about 1 GB (libwebp keeps
# two full canvases). At these caps that is about 450 MB for a 60-megapixel still image (240 MB
# decoded plus the 160 MB stored copy) and about 160 MB for a 16-megapixel animation: about
# 450 MB per worker process for uploads, WEB_CONCURRENCY times that per host. Production runs
# gunicorn sync workers (one request per process), so the per-process decode lock
# (apps.core.uploads.decode_slot) is never contended there: it guards threaded or async workers
# and management commands, where a second upload waits MPMV_IMAGE_DECODE_WAIT_SECONDS (at most
# 300), then gets a "try again" error, never a server error. Wagtail renditions (up to the
# 40-megapixel stored original, about 160 MB) decode outside the lock.
# CoreConfig.ready sets Pillow's bomb threshold to the still-image cap. Every cap can be set
# from the environment (deploy/server/mpmv.env.example); core.E601/E602 check them at startup,
# and a value that is not a number stops the settings import (ImproperlyConfigured).
# Raster formats are checked and re-encoded (apps.core.uploads); SVG is for logos and icons only,
# in an SvgCollection, and goes through apps.core.svg instead (THM.12). The branch is chosen by
# content, never by the extension, and the extension must agree with the content.
WAGTAILIMAGES_EXTENSIONS = ["avif", "gif", "jpg", "jpeg", "png", "webp", "svg"]
WAGTAILIMAGES_MAX_UPLOAD_SIZE = env_int("MPMV_MAX_IMAGE_UPLOAD_BYTES", 25 * 1024 * 1024)
WAGTAILIMAGES_MAX_IMAGE_PIXELS = env_int("MPMV_MAX_IMAGE_PIXELS", 60_000_000)
MPMV_MAX_ANIMATION_PIXELS = env_int("MPMV_MAX_ANIMATION_PIXELS", 16_000_000)
MPMV_MAX_IMAGE_SIDE = env_int("MPMV_MAX_IMAGE_SIDE", 16_000)
MPMV_MAX_STORED_IMAGE_PIXELS = env_int("MPMV_MAX_STORED_IMAGE_PIXELS", 40_000_000)
MPMV_MAX_IMAGE_FRAMES = env_int("MPMV_MAX_IMAGE_FRAMES", 300)
# CAT.20: how many manual brand proposals one vendor may have waiting for review (feed and
# import proposals are grouped in one batch per run and do not count).
MPMV_BRAND_PENDING_LIMIT = env_int("MPMV_BRAND_PENDING_LIMIT", 20)
# New brands one import run may propose, and how many brands from imports one vendor may have
# waiting for review in all (a vendor cannot fill the shared list through batches).
MPMV_BRAND_BATCH_LIMIT = env_int("MPMV_BRAND_BATCH_LIMIT", 500)
MPMV_BRAND_BATCH_PENDING_LIMIT = env_int("MPMV_BRAND_BATCH_PENDING_LIMIT", 2000)
MPMV_IMAGE_DECODE_WAIT_SECONDS = env_float("MPMV_IMAGE_DECODE_WAIT_SECONDS", 30.0)
# Safe parsing of the upload field (SEC.2) and the SVG refusal in the second step of Wagtail's
# multiple upload (THM.12).
WAGTAILIMAGES_IMAGE_FORM_BASE = "apps.core.forms.MediaImageForm"
# Wagtail documents exist for wagtail-localize only (I18N.3): PDF only, checked by content.
WAGTAILDOCS_EXTENSIONS = ["pdf"]
WAGTAILDOCS_MAX_UPLOAD_SIZE = 10 * 1024 * 1024
WAGTAILDOCS_DOCUMENT_FORM_BASE = "apps.core.document_forms.DocumentForm"
# Documents are served by Wagtail's view (/documents/<id>/<name>), which checks collection
# privacy and page restrictions and sends Content-Disposition attachment and nosniff. Caddy keeps
# answering 404 for /media/documents/ (deploy/caddy/Caddyfile). ARC.15 will switch this to
# "redirect" with short-lived signed URLs.
WAGTAILDOCS_SERVE_METHOD = "serve_view"
# Wagtail shows PDFs inline by default; an empty list makes every document an attachment.
WAGTAILDOCS_INLINE_CONTENT_TYPES: list[str] = []
# Renditions without an explicit format-* go to WebP. GIF is left out: Wagtail turns a still GIF
# into PNG and keeps an animated one as GIF, which WebP conversion would flatten to one frame.
# Templates ask for AVIF, WebP and JPEG explicitly ({% responsive_image %}, apps.core.images).
WAGTAILIMAGES_FORMAT_CONVERSIONS = {
    "png": "webp",
    "jpeg": "webp",
    "bmp": "webp",
    "heic": "webp",
    "webp": "webp",
    "avif": "avif",
}
# wagtail-localize (I18N.3): translations follow their source page; a translator syncs them from
# the source page's "Sync translated pages" action.
WAGTAIL_LOCALIZE_DEFAULT_TRANSLATION_MODE = "synced"
WAGTAILSEARCH_BACKENDS = {"default": {"BACKEND": "wagtail.search.backends.database"}}
# Passwords, email addresses, users and groups are managed where changes are audited (SEC.4),
# not from Wagtail's account and user pages.
WAGTAIL_PASSWORD_MANAGEMENT_ENABLED = False
# Editors' login with autocomplete tokens and the show-password toggle (CMP.9, WCAG 2.2 SC 3.3.8);
# its template (cms/admin/login.html, routed in apps.cms.admin_urls) renders the captcha.
WAGTAILADMIN_USER_LOGIN_FORM = "apps.cms.admin_forms.EditorLoginForm"
WAGTAIL_PASSWORD_RESET_ENABLED = False
WAGTAIL_EMAIL_MANAGEMENT_ENABLED = False
WAGTAILUSERS_PASSWORD_ENABLED = False
# No third-party requests from the admin (CSP, privacy); upgrades come through uv.lock.
WAGTAIL_GRAVATAR_PROVIDER_URL = None
WAGTAIL_ENABLE_UPDATE_CHECK = False

# UTC in the database; the business time zone for schedules and documents (spec 01 conventions).
USE_TZ = True
TIME_ZONE = "UTC"
# ARC.27 (D-31): the bootstrap business time zone, from the environment (owner 2026-11-25: not
# in the code; UTC when unset). It seeds the operator's `business_time_zone` and stands in before
# an operator exists; code and cron schedules read `business_tz()`. STAGE and LIVE set it.
BUSINESS_TIME_ZONE = env_str("MPMV_BUSINESS_TIME_ZONE", "") or "UTC"
# Public holidays (ISO dates) the GPSR article 22 deadlines skip (CMP.3). Empty: working days are
# Monday to Friday, the earliest deadline (owner decision 2026-11-09).
COMPLIANCE_PUBLIC_HOLIDAYS: list[str] = []
# The country -> accepted warnings languages map (CMP.3) is cached per process this long; a staff
# edit drops this process's copy at once, other processes reload within this time.
COMPLIANCE_COUNTRY_LANGUAGES_CACHE_SECONDS = 300
# Days between a notice of termination and the closure of the vendor (P2B art. 4, CMP.5 part 4).
# Never below 30: a lower value is raised to 30 by `compliance.engine.notice_days`.
TERMINATION_NOTICE_DAYS = 30
# CMP.6: the withdrawal period in days from receipt of the goods. The directive grants 14 and the
# code never goes below it; a longer period is a platform choice (open owner question).
WITHDRAWAL_PERIOD_DAYS = 14
# CMP.6: the legal guarantee of conformity shown in the pre-contractual information (24 months,
# the directive's minimum; a country may set a longer one).
LEGAL_GUARANTEE_MONTHS = 24

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
    "apps.themes.finders.ThemeAssetsFinder",  # built theme CSS (THM.2)
]
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Anonymous page cache (SEO.6, docs/dev/page-cache.md), OFF unless MPMV_PAGE_CACHE=1. Cached HTML
# never sits in a web-served folder (MEDIA_ROOT, STATIC_ROOT): own directory
# `<tmp>/mpmv-page-cache` (the production root is read-only; /tmp is a tmpfs, /app is not).
# Files are shared by every gunicorn worker and the task worker, so a global purge
# reaches every process without Redis (ADR-0001). The production volume is part of slice 3.
CACHES: dict[str, dict[str, Any]] = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "pagecache": {
        "BACKEND": "apps.seo.page_cache.LazyFileBasedCache",
        "LOCATION": env_str("MPMV_PAGE_CACHE_DIR", "")
        or str(Path(tempfile.gettempdir()) / "mpmv-page-cache"),
        "OPTIONS": {"MAX_ENTRIES": 500, "CULL_FREQUENCY": 4},
    },
}
PAGE_CACHE_ENABLED = env_bool("MPMV_PAGE_CACHE", default=False)
# Safety net for content that changes without a purge (slice 2 wires the purges).
PAGE_CACHE_SECONDS = env_int("MPMV_PAGE_CACHE_SECONDS", 300)
PAGE_CACHE_MAX_BYTES = 256 * 1024  # 500 entries of at most 256 KiB: about 128 MiB worst case
# Only the Wagtail page tree is cached.
PAGE_CACHE_URL_NAMES = ("home", "wagtail_serve")
# Besides the session and CSRF cookies: flash messages, the consent choice (SEO.5) and the garage
# (FIT.12): a visitor with one of them never reads or fills the cache.
PAGE_CACHE_BYPASS_COOKIES = ("messages", "mpmv_consent", "mpmv_garage")

# HTTP hardening shared by every environment (SEC.1, spec 12 SEC.3). Transport-only settings
# (HSTS, HTTPS redirect, Secure cookies) live in live.py, since dev runs over plain HTTP.
# Strict CSP without 'unsafe-inline': inline code needs the per-request nonce
# ({% csp_nonce_attr %} or {{ csp_nonce }} in templates).
SECURE_CSP: dict[str, list[str] | bool] = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.NONCE],
    "img-src": [CSP.SELF],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "frame-ancestors": [CSP.NONE],
    "form-action": [CSP.SELF],
}

# Client IP for throttles, audit and allow-lists (CORE.5, apps.core.http.client_ip): the header the
# reverse proxy overwrites with the client address, read only from TRUSTED_PROXIES (addresses or
# CIDR networks). Empty: REMOTE_ADDR, right when nothing sits in front of the app.
TRUSTED_PROXY_HEADER = env_str("MPMV_TRUSTED_PROXY_HEADER", "")
TRUSTED_PROXIES = env_list("MPMV_TRUSTED_PROXIES")

# OPS.5 (owner decision Q-18): networks (addresses or CIDR, comma separated) the technical Django
# admin (`/django-admin/`) answers to, judged on client_ip(); everybody else gets a 404. The
# reverse proxy has the same list (deploy/caddy/Caddyfile); this is the second layer. Fail
# closed: empty denies everybody (STAGE and LIVE until the variable is set; `check --deploy`
# hints at it, core.W002). dev.py and test.py list loopback explicitly.
ADMIN_ALLOWED_NETWORKS = env_list("MPMV_ADMIN_ALLOWED_NETWORKS")

# Bot protection on login and registration forms (CORE.5): Cloudflare Turnstile behind
# apps.accounts.captcha.CaptchaVerifier. Off unless explicitly enabled; keys from the environment
# (a system check fails when it is enabled without them).
CAPTCHA_ENABLED = env_bool("MPMV_CAPTCHA_ENABLED", default=False)
CAPTCHA_VERIFIER = "apps.accounts.captcha.TurnstileVerifier"
TURNSTILE_SITE_KEY = env_str("TURNSTILE_SITE_KEY", "")
TURNSTILE_SECRET_KEY = env_str("TURNSTILE_SECRET_KEY", "")
if CAPTCHA_ENABLED:
    _TURNSTILE_ORIGIN = "https://challenges.cloudflare.com"
    SECURE_CSP = {
        **SECURE_CSP,
        "script-src": [*SECURE_CSP["script-src"], _TURNSTILE_ORIGIN],  # type: ignore[misc]
        "frame-src": [_TURNSTILE_ORIGIN],
    }

# Google Merchant API (SEO.24): the account and a bearer token come from the environment, never
# from the repository. `apps.seo.merchant_client.get_merchant_client` builds the client through
# MERCHANT_CLIENT_FACTORY (tests point it at a fake).
MERCHANT_ACCOUNT_ID = env_str("MPMV_MERCHANT_ACCOUNT_ID", "")
MERCHANT_ACCESS_TOKEN = env_str("MPMV_MERCHANT_ACCESS_TOKEN", "")
MERCHANT_CLIENT_FACTORY = "apps.seo.merchant_client.HttpMerchantClient"

# VIES VAT number checks (TAX.5): the EU REST API behind apps.tax.vies.ViesClient, asked once per
# check with a timeout (retries only in the tax.recheck_vat_number job). Valid and invalid answers
# are reused for VIES_CACHE_SECONDS, "VIES down" only for VIES_UNAVAILABLE_CACHE_SECONDS.
VIES_CLIENT = "apps.tax.vies.HttpViesClient"
VIES_API_URL = (
    env_str("MPMV_VIES_API_URL", "")
    or "https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number"
)
VIES_TIMEOUT_SECONDS = 8  # per socket operation (connect, each read), not for the whole check
# Used twice: the lookup cache TTL of VIES answers, and the conservative maximum age of a valid
# answer the goods tax engine trusts (`build_tax_context`): an older one is treated as B2C.
VIES_CACHE_SECONDS = 24 * 60 * 60
VIES_UNAVAILABLE_CACHE_SECONDS = 5 * 60
VIES_INVALID_REQUESTER_CACHE_SECONDS = 60 * 60  # VIES refused the requester: ask again later

# Field-level encryption (SEC.3, docs/dev/field-encryption.md): keys live outside the database,
# in the file named by MPMV_FIELD_ENCRYPTION_KEYS_FILE (one per line) or in
# MPMV_FIELD_ENCRYPTION_KEYS (comma-separated). Each is "<id>:<base64url 32 bytes>", newest first:
# the first encrypts, the others only decrypt until `rotate_field_keys` has moved every value.
# System checks fail without a valid key (core.E301/E302) or when the stored data does not
# decrypt with these keys (core.E303/E304, run by `migrate`).
FIELD_ENCRYPTION_KEYS = env_secret_list("MPMV_FIELD_ENCRYPTION_KEYS")

# Feature flags and kill switches (ARC.8, docs/dev/feature-flags.md): this environment's defaults,
# e.g. MPMV_FEATURE_FLAGS="checkout=off"; staff switches in the admin override them. Each process
# caches the stored switches for FEATURE_FLAGS_CACHE_SECONDS, so a pulled kill switch takes effect
# everywhere within that time (at once in the process that saved it).
FEATURE_FLAGS = env_flags("MPMV_FEATURE_FLAGS")
FEATURE_FLAGS_CACHE_SECONDS = 5

# Server-side geocoding (EVT.12, spec 15): the provider chain in order, each name mapped to its
# adapter. Adding a provider is a new adapter and an entry here. Keyed providers are skipped
# without a key; keys come from the environment only. Nominatim's usage policy: at most one
# request per second for the whole platform (the PostgreSQL limiter) and an identifying
# User-Agent with the operator contact.
GEOCODING_PROVIDERS = env_list("MPMV_GEOCODING_PROVIDERS", "nominatim,photon,locationiq,opencage")
GEOCODING_ADAPTERS = {
    "nominatim": "apps.core.geocoding.adapters.NominatimGeocoder",
    "photon": "apps.core.geocoding.adapters.PhotonGeocoder",
    "locationiq": "apps.core.geocoding.adapters.LocationIQGeocoder",
    "opencage": "apps.core.geocoding.adapters.OpenCageGeocoder",
}
# ING.8: the VAT rate of a supplier gross price comes from the tax engine; ingest may not import
# apps.tax, so it is named here.
INGEST_VAT_RATE_RESOLVER = "apps.tax.prices.supplier_vat_rate"
# Lane-a decision (ING.8): an observation older than this many hours is stale (default 48).
INGEST_STALE_MAX_AGE_HOURS = 48
# ING.17: the product-line words whose change in a supplier title opens an identity review. The
# spec leaves the vocabulary open, so it is empty (the title check is off) until the owner names it.
INGEST_PRODUCT_LINES: tuple[str, ...] = ()

GEOCODING_TRANSPORT = "apps.core.geocoding.adapters.http_get_json"
GEOCODING_CONTACT = env_str("MPMV_GEOCODING_CONTACT", "")
GEOCODING_LOCATIONIQ_KEY = env_str("MPMV_GEOCODING_LOCATIONIQ_KEY", "")
GEOCODING_OPENCAGE_KEY = env_str("MPMV_GEOCODING_OPENCAGE_KEY", "")
GEOCODING_MIN_INTERVALS = {"nominatim": 1.0, "photon": 1.0, "locationiq": 0.5, "opencage": 1.0}
GEOCODING_CALL_TIMEOUT = 3.0  # seconds per provider call
GEOCODING_CHAIN_BUDGET = 10.0  # seconds for the whole chain
GEOCODING_BREAKER_THRESHOLD = 5  # consecutive failures or rate limits that open the circuit
GEOCODING_BREAKER_COOLDOWN = 300  # seconds before an open circuit lets one try through
GEOCODING_CACHE_DAYS = 180
GEOCODING_USER_LIMIT = 10  # "Find coordinates" lookups per user and window
GEOCODING_USER_WINDOW = 60  # seconds
# Who may use "Find coordinates" besides staff: dotted `check(user) -> bool` paths, so that core
# does not import the vendors app.
GEOCODING_ACCESS_POLICIES: list[str] = ["apps.vendors.services.is_vendor_member"]

# AI text enrichment (ING.5, D-13): which `TextEnricher` runs. "fake" (the default, also in tests
# and local runs) never leaves the machine; "gemini" calls the API with the key from the
# environment only. "claude" and "openai" likewise (ING.14); a vendor may bring its own key.
INGEST_ENRICHER = env_str("MPMV_INGEST_ENRICHER", "fake")
INGEST_GEMINI_API_KEY = env_str("MPMV_INGEST_GEMINI_API_KEY", "")
INGEST_GEMINI_MODEL = env_str("MPMV_INGEST_GEMINI_MODEL", "gemini-2.0-flash")
INGEST_CLAUDE_API_KEY = env_str("MPMV_INGEST_CLAUDE_API_KEY", "")
INGEST_CLAUDE_MODEL = env_str("MPMV_INGEST_CLAUDE_MODEL", "claude-haiku-4-5")
INGEST_OPENAI_API_KEY = env_str("MPMV_INGEST_OPENAI_API_KEY", "")
INGEST_OPENAI_MODEL = env_str("MPMV_INGEST_OPENAI_MODEL", "gpt-4o-mini")
INGEST_ENRICH_TIMEOUT = 20.0  # seconds per provider call

# Maps (EVT.13, spec 15 "Maps"): the Leaflet tile URL template, its attribution and the view of
# a map without a point (latitude, longitude, zoom). The tiles come from the EVT.14 proxy on the
# site itself (`/maps/tiles/{z}/{x}/{y}.png`, the default). An absolute https URL is allowed in
# the CSP for that one origin only, and never in tests (no third-party network).
MAP_TILE_URL = env_str("MPMV_MAP_TILE_URL", "") or "/maps/tiles/{z}/{x}/{y}.png"
MAP_TILE_ATTRIBUTION = env_str("MPMV_MAP_TILE_ATTRIBUTION", "") or "© OpenStreetMap contributors"
MAP_TILE_ATTRIBUTION_URL = (
    env_str("MPMV_MAP_TILE_ATTRIBUTION_URL", "") or "https://www.openstreetmap.org/copyright"
)
MAP_DEFAULT_VIEW = (48.0, 10.0, 4)
# Tile proxy (EVT.14, apps.core.maps): the upstream URL template (OpenStreetMap's public tile
# server at launch; a paid EU provider later, by changing this value only), the identifying
# User-Agent (empty: the product, the site URL and the operator contact), the zoom range, the
# per-IP limit, the daily cap of upstream requests (OSM tile usage policy: light use only) and
# the storage alias of the cache. Tiles are cached at least 7 days, longer when the upstream says.
MAP_TILE_UPSTREAM_URL = map_tile_upstream_url(
    env_str("MPMV_MAP_TILE_UPSTREAM_URL", "") or "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
)
MAP_TILE_UPSTREAM = "apps.core.maps.adapters.HttpTileUpstream"
MAP_TILE_USER_AGENT = env_str("MPMV_MAP_TILE_USER_AGENT", "")
MAP_TILE_MIN_ZOOM = 2  # spec 15: tiles from zoom 2 to 18
MAP_TILE_MAX_ZOOM = 18
MAP_TILE_UPSTREAM_TIMEOUT = 5.0  # seconds
MAP_TILE_SINGLE_FLIGHT_WAIT = 8.0  # seconds a request waits for a concurrent fetch of its tile
MAP_TILE_UPSTREAM_DAILY_LIMIT = env_int("MPMV_MAP_TILE_UPSTREAM_DAILY_LIMIT", 100_000)
MAP_TILE_IP_LIMIT = 600  # tiles per IP and window (one map view loads about 20)
MAP_TILE_IP_WINDOW = 60  # seconds
MAP_TILE_BROWSER_MAX_AGE = 7 * 24 * 3600  # Cache-Control max-age for browsers and the CDN
MAP_TILE_CACHE_STORAGE = "default"
_MAP_TILE_ORIGIN = map_tile_origin(MAP_TILE_URL)
if _MAP_TILE_ORIGIN:
    SECURE_CSP = {
        **SECURE_CSP,
        "img-src": [*SECURE_CSP["img-src"], _MAP_TILE_ORIGIN],  # type: ignore[misc]
    }

# Payment provider (PAY.5, owner decision D-09): the registered provider checkout uses, set per
# environment with MPMV_PAYMENT_PROVIDER. Empty means none is configured yet (PAY.1 registers
# Stripe, the only provider at launch). An unknown code fails the system check payments.E001.
# The in-memory fake provider exists only where PAYMENT_ALLOW_FAKE_PROVIDER is True (tests).
PAYMENT_PROVIDER = env_str("MPMV_PAYMENT_PROVIDER", "")
PAYMENT_ALLOW_FAKE_PROVIDER = False
# Stripe (PAY.1, PAY.2): keys come from the environment only and are empty until set; on LIVE and
# STAGE `manage.py check` refuses an empty key while MPMV_PAYMENT_PROVIDER=stripe (payments.E003).
STRIPE_SECRET_KEY = env_str("MPMV_STRIPE_SECRET_KEY", "")
# Public by design: Stripe.js in the browser needs it. Never the secret key.
STRIPE_PUBLISHABLE_KEY = env_str("MPMV_STRIPE_PUBLISHABLE_KEY", "")
STRIPE_WEBHOOK_SECRET = env_str("MPMV_STRIPE_WEBHOOK_SECRET", "")
# Optional second signing secret: the Stripe "Connected accounts" endpoint (account.updated) has
# its own. Empty: ignored. The same URL accepts events signed with either secret.
STRIPE_CONNECT_WEBHOOK_SECRET = env_str("MPMV_STRIPE_CONNECT_WEBHOOK_SECRET", "")
STRIPE_API_VERSION = env_str("MPMV_STRIPE_API_VERSION", "")  # empty: the account's default
STRIPE_WEBHOOK_TOLERANCE_SECONDS = 300  # Stripe's recommended replay window

# The API documentation (Swagger UI and openapi.json) is closed unless a settings module opens it:
# then only a valid API key or a signed-in staff member gets it, anybody else gets 404 (CORE.29,
# owner decision Q-13). The local, dev, test and STAGE modules set it to True; LIVE never does,
# and the system check api.E005 refuses a LIVE that has it on.
API_DOCS_PUBLIC = False

# Per-API-key rate limit (CORE.12, CORE.16, apps.api.engine): fixed windows counted in PostgreSQL,
# so every app process shares one counter per key. API_RATE_LIMIT is the key-wide limit of every
# key, set per environment with MPMV_API_RATE_LIMIT (default 120/minute, owner decision MQ-4);
# API_RATE_LIMIT_SCOPES gives a costly scope its own counter and limit for every key, e.g.
# {"catalog:write": "60/minute"}; API_RATE_LIMIT_CLIENTS replaces the key-wide limit of one key,
# by ApiClient public id. A per-key override that staff set in the admin (ApiClient.rate_limit)
# wins over both. Rates read "<calls>/<second|minute|hour|day>" (system check api.E003).
API_RATE_LIMIT = env_str("MPMV_API_RATE_LIMIT", "") or "120/minute"
API_RATE_LIMIT_SCOPES: dict[str, str] = {}
API_RATE_LIMIT_CLIENTS: dict[str, str] = {}
# Refused API keys (401) per client IP (CORE.20, apps.api.services.record_refused_key): the IP
# (resolved behind TRUSTED_PROXIES, IPv6 by /64) may get API_REFUSED_KEY_RATE_LIMIT refused
# answers in a rolling window; the one that reaches it blocks the IP for
# API_REFUSED_KEY_BLOCK_SECONDS, answered 429 with Retry-After before any key lookup. Valid keys
# never count. Set per environment with MPMV_API_REFUSED_KEY_RATE_LIMIT and
# MPMV_API_REFUSED_KEY_BLOCK_SECONDS (system check api.E004).
# Trade-off: the block covers the whole IP (or /64), valid keys included, so one client behind a
# NAT shared with other API clients can keep them out; and if TRUSTED_PROXY_HEADER or
# TRUSTED_PROXIES is wrong in production every client resolves to the proxy address, and one bad
# client blocks the API for everyone. Check the proxy settings before going live.
API_REFUSED_KEY_RATE_LIMIT = env_str("MPMV_API_REFUSED_KEY_RATE_LIMIT", "") or "30/minute"
API_REFUSED_KEY_BLOCK_SECONDS = int(env_str("MPMV_API_REFUSED_KEY_BLOCK_SECONDS", "") or "300")

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
# Everything is same-origin: no other site embeds our resources (apps.core.middleware).
CROSS_ORIGIN_RESOURCE_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# CORE.24: Django's database backend, which also keeps the per-user session index in step.
SESSION_ENGINE = "apps.accounts.session_store"
SESSION_TOUCH_SECONDS = 300  # how often a request refreshes its session's "last used" time
# CORE.24 part 2: the role-based lifetimes (values on the PlatformOperator, `core.session_policy`).
SESSION_ACTIVITY_SECONDS = 60  # how often a request counts as use for the idle timeout
SESSION_EXPIRY_GRACE_SECONDS = 3600  # the stored session outlives its deadline by this, to explain
# Extra `check(user) -> bool` paths for the staff lifetime, beyond staff, superusers and every role
# in MFA_REQUIRED_POLICIES. Platform staff need not hold `is_staff` (spec 02 Q-34).
SESSION_STAFF_CHECKS: list[str] = ["apps.manager.access.is_platform_staff"]
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
# Powerful browser features are denied until a task needs one (e.g. payment for wallets).
PERMISSIONS_POLICY: dict[str, list[str]] = {
    "accelerometer": [],
    "camera": [],
    "geolocation": [],
    "gyroscope": [],
    "magnetometer": [],
    "microphone": [],
    "payment": [],
    "usb": [],
}

# A secure action link holds its token in the URL path (CORE.15): request logs redact it. The
# filter on `django.request` runs before propagation, so Django's own handlers get it too.
# OPS.2: one JSON line per record with the request id; personal data and secrets are redacted
# before any handler sees the record. `MPMV_LOG_FORMAT=plain` for a human reading a terminal.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "redact_secret_paths": {"()": "mpmv.log_redaction.RedactSecretPaths"},
        "request_id": {"()": "apps.core.observability.RequestIdFilter"},
        "redact_sensitive": {"()": "apps.core.observability.RedactSensitiveData"},
    },
    "formatters": {
        "json": {"()": "apps.core.observability.JsonFormatter"},
        "plain": {"format": "%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["request_id", "redact_secret_paths", "redact_sensitive"],
            "formatter": "plain" if env_str("MPMV_LOG_FORMAT", "json") == "plain" else "json",
        },
        "error_tracker": {
            "class": "apps.core.errortracking.ErrorTrackingHandler",
            "level": "ERROR",
        },
    },
    "loggers": {"django.request": {"filters": ["redact_secret_paths"]}},
    "root": {"handlers": ["console", "error_tracker"], "level": "INFO"},
}

# SEC.13 (apps/core/public_forms.py): URL prefixes the anonymous-POST sweep does not walk, each
# with the reason an anonymous request is refused there. A login form under one of them (the
# admins' sign-in) is declared on its own view and listed in docs/dev/public-forms.md.
PUBLIC_FORM_GATED_PREFIXES = {
    "manager/": "the Manager gate answers 404 to anyone without a space (manager.E001, E002)",
    "admin/": "the editors' admin requires a signed-in editor; its sign-in form is declared",
    "django-admin/": "the staff admin requires a signed-in staff user; its sign-in is declared",
    "api/": "API v1 authenticates every operation (API key or session)",
    "_styleguide/": "staff only (THM.4)",
}

# SEC.14: Wagtail's page view restriction forms (`/_util/...`) take POSTs per 15-minute window:
# per IP bucket on both routes, and per restriction on the password route (apps.cms.middleware).
PAGE_RESTRICTION_IP_LIMIT = 10
PAGE_RESTRICTION_LIMIT = 60


# OPS.2: error tracker adapter (`none` or `log`; no external provider chosen yet) and the
# thresholds of `manage.py check_ops`, which the host runs on a timer. An empty list or file
# setting, or a False flag, skips that check.
ERROR_TRACKER = env_str("MPMV_ERROR_TRACKER", "")
OPS_ALERT_EMAIL = env_str("MPMV_OPS_ALERT_EMAIL", "")  # empty: the operator's support address
OPS_ALERT_REPEAT_HOURS = env_int("MPMV_OPS_ALERT_REPEAT_HOURS", 6)
OPS_DISK_PATHS = env_list("MPMV_OPS_DISK_PATHS")
OPS_DISK_MIN_FREE_PERCENT = env_int("MPMV_OPS_DISK_MIN_FREE_PERCENT", 15)
OPS_WAL_ARCHIVE_CHECK = env_bool("MPMV_OPS_WAL_ARCHIVE_CHECK", default=False)
OPS_WAL_MAX_LAG_SECONDS = env_int("MPMV_OPS_WAL_MAX_LAG_SECONDS", 900)  # RPO 15 min
OPS_BACKUP_STATUS_FILE = env_str("MPMV_OPS_BACKUP_STATUS_FILE", "")
OPS_BACKUP_MAX_AGE_HOURS = env_int("MPMV_OPS_BACKUP_MAX_AGE_HOURS", 26)
# Optional prefix of order numbers, e.g. "MP-" gives "MP-2027-000123" (ORD.2). Empty by default.
# The anonymous garage cookie `mpmv_garage` (D-38 Q-G1, FIT.6): technical, so no consent gate.
# `exempt` stores up to three vehicles in the cookie when the visitor presses Save; `off` never
# writes it (the garage then lasts for the visit only). The lifetime is capped at 12 months
# (365 days) and a larger value fails a system check.
GARAGE_ANON_STORAGE = "exempt"
GARAGE_COOKIE_DAYS = 180

ORDER_NUMBER_PREFIX = ""
# How long `place_order` holds the stock of an order awaiting payment (ORD.4); paying releases it.
ORDER_HOLD_MINUTES = 60

# Months after an order during which its non-fiscal data is kept; then `minimise_order` may
# drop it (D-29). The fiscal snapshot is kept 10 years from the end of the order's year.
ORDER_ACTIVE_PHASE_MONTHS = 24  # can only lengthen the 24-month floor enforced in the database

# CORE.19: account activation and service messages. Messages (links and reminders) a Manager
# send may queue per hour, over every batch; Support prepares at most this many recipients a day.
ACTIVATION_RATE_PER_HOUR = 500
ACTIVATION_SUPPORT_LIMIT = 20
# Self-service path: links per typed address an hour (spec 02: 3), and requests (or set-password
# attempts) per IP in 15 minutes. A limited request gets the same neutral answer.
ACTIVATION_EMAIL_LIMIT = 3
ACTIVATION_IP_LIMIT = 10
