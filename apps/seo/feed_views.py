"""The public Google feed of a language (SEO.3): `/feeds/google-<language>.xml`.

No sign-in: the Merchant Center fetches it. It is rate limited per address with the core
`Throttle` counter (one shared count for every worker; the cache is per process), never indexed
(`X-Robots-Tag`), and every URL in it comes from `SITE_BASE_URL`, never from the request host.
"""

import datetime as dt
import math

from django.http import Http404, HttpRequest, HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_safe

from apps.core.http import client_ip
from apps.core.i18n import configured_languages
from apps.core.services import consume_rate_limit
from apps.core.throttling import ip_bucket

from . import feed

MAX_AGE = 300  # seconds a proxy may keep the feed
RATE_LIMIT = 30  # requests per address per window
RATE_WINDOW = 60  # seconds


def _retry_after(request: HttpRequest) -> int:
    """Seconds until the address may fetch again; zero when this request is allowed and counted."""
    key = f"seo-feed:ip:{ip_bucket(client_ip(request)) or 'unknown'}"
    wait = consume_rate_limit(key, limit=RATE_LIMIT, window=dt.timedelta(seconds=RATE_WINDOW))
    return math.ceil(wait.total_seconds())


@require_safe
def google_feed(request: HttpRequest, language: str) -> HttpResponse:
    if language not in configured_languages():
        raise Http404("No such feed.")
    wait = _retry_after(request)
    if wait:
        return HttpResponse(
            "Too many requests.",
            status=429,
            headers={"Retry-After": str(wait), "X-Robots-Tag": "noindex, nofollow"},
        )
    response = HttpResponse(feed.cached_feed_xml(language), content_type="application/xml")
    response["X-Robots-Tag"] = "noindex, nofollow"
    # A shared proxy never holds it past the next sale edge: the age is cut like the cache TTL.
    response["Cache-Control"] = (
        f"public, max-age={min(MAX_AGE, feed.cache_seconds(timezone.now()))}"
    )
    return response
