"""Settings for the automated test suite."""

import os
import secrets
import tempfile
from pathlib import Path

from apps.core.crypto import generate_key

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-insecure-key")
os.environ.setdefault("DATABASE_URL", "postgres://mpmv@127.0.0.1:55432/mpmv")
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "testserver")
# A field encryption key generated for this process only (SEC.3): never written anywhere.
os.environ.setdefault("MPMV_PRIVACY_PEPPER", secrets.token_urlsafe(32))
os.environ.setdefault("MPMV_FIELD_ENCRYPTION_KEYS", generate_key("test"))
# ARC.27: the tests run in the configured platform zone, the one the order triggers use.
os.environ.setdefault("MPMV_BUSINESS_TIME_ZONE", "Europe/Rome")

# I18N.19: production serves only en,it until the DE/FR/ES review; the suite tests all five unless
# a CI job exports its own MPMV_LANGUAGES. The default itself is tested in test_language_settings.
if not os.environ.get("MPMV_LANGUAGES", "").strip():
    os.environ["MPMV_LANGUAGES"] = "en,it,de,fr,es"

from .base import *  # noqa: F403

# OPS.5: the technical admin from loopback only, as the test client connects (empty denies all).
ADMIN_ALLOWED_NETWORKS = ["127.0.0.1/32", "::1/128"]

# Product cards keep their links in the existing tests; the production default (no CAT.7 page yet,
# so no link) is tested in apps/catalog/tests/integration/test_no_dead_links.py.
PRODUCT_PAGES_ROUTED = True

# Feature flags: the code defaults, whatever the shell exports, read from the database on every
# check (tests roll back their writes, so a cached value could leak into the next test).
PAYMENT_ALLOW_FAKE_PROVIDER = True  # the in-memory provider (PAY.5)
ALLOW_SEED = True  # the `demo_seed` fixture (ARC.10)
FEATURE_FLAGS = {}
FEATURE_FLAGS_CACHE_SECONDS = 0
COMPLIANCE_COUNTRY_LANGUAGES_CACHE_SECONDS = 0  # the same reason: tests roll back
# VIES (TAX.5): the suite never leaves the machine. A check without a fake fails the test, and the
# URL is the local discard port in case a test builds the real HTTP client from these settings.
VIES_CLIENT = "apps.tax.tests.fakes.RefusingViesClient"
# SEO.24: no test reaches the Merchant API; the fake records the calls.
MERCHANT_CLIENT_FACTORY = "apps.seo.tests.merchant_fake.current"
VIES_API_URL = "http://127.0.0.1:9/"
# CORE.28: the suite never reaches the breach API; tests use the fake (accounts tests fakes).
BREACH_CHECKER = "apps.accounts.tests.fakes.FakeBreachChecker"
BREACH_CHECK_URL = "http://127.0.0.1:9/"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # fast hashing in tests only

# Parallel runs (several agents or worktrees) each get their own test database.
DATABASES["default"]["TEST"] = {"NAME": os.environ.get("MPMV_TEST_DB_NAME", "test_mpmv")}  # noqa: F405

# EVT.12: no test reaches a geocoding provider. Adapters built without an explicit transport get
# one that refuses; tests use FakeGeocoder or a recording transport.
GEOCODING_TRANSPORT = "apps.core.geocoding.adapters.refuse_network"
INGEST_ENRICHER = "fake"  # no test reaches an AI provider
MAP_TILE_UPSTREAM = "apps.core.maps.adapters.RefuseNetworkUpstream"
GEOCODING_LOCATIONIQ_KEY = ""
GEOCODING_OPENCAGE_KEY = ""

# Uploaded images and their renditions (I18N.3) go to a directory of this test process only.
MEDIA_ROOT = Path(tempfile.mkdtemp(prefix="mpmv-test-media-"))

# SEO.6: the page cache of this test process only, off unless a test turns it on.
CACHES["pagecache"]["LOCATION"] = tempfile.mkdtemp(prefix="mpmv-test-pagecache-")  # noqa: F405
PAGE_CACHE_ENABLED = False

# Transactional email (ARC.16): the in-memory backend, and the templates of the outbox tests.
EMAIL_SENDER = "apps.core.mail.MemoryEmailSender"
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}  # OPS.7
TEMPLATES[0]["DIRS"] = [*TEMPLATES[0]["DIRS"], BASE_DIR / "apps" / "core" / "tests" / "templates"]  # noqa: F405

# I18N.18: absolute URLs come from WAGTAILADMIN_BASE_URL; in tests it matches the default Wagtail
# Site (`http://localhost`), so canonical, hreflang and sitemap expectations stay on one root.
SITE_BASE_URL = "http://localhost"
WAGTAILADMIN_BASE_URL = SITE_BASE_URL

# The API documentation is open locally (CORE.29).
API_DOCS_PUBLIC = True
