"""The public Google feed of a language (SEO.3): `/feeds/google-<language>.xml`.

No sign-in: the Merchant Center fetches it. It is rate limited per address (a counter in the
cache, so a GET writes no row), never indexed (`X-Robots-Tag`), and every URL in it comes from
`SITE_BASE_URL`, never from the request host.
"""

from django.core.cache import cache
from django.http import Http404, HttpRequest, HttpResponse
from django.views.decorators.http import require_safe

from apps.core.http import client_ip
from apps.core.i18n import configured_languages
from apps.core.throttling import ip_bucket

from . import feed

RATE_LIMIT = 30  # requests per address per window
RATE_WINDOW = 60  # seconds


def _over_limit(request: HttpRequest) -> bool:
    key = f"seo:feed:rate:{ip_bucket(client_ip(request)) or 'unknown'}"
    cache.add(key, 0, RATE_WINDOW)
    try:
        return int(cache.incr(key)) > RATE_LIMIT
    except ValueError:  # the window ended between add and incr
        cache.set(key, 1, RATE_WINDOW)
        return False


@require_safe
def google_feed(request: HttpRequest, language: str) -> HttpResponse:
    if language not in configured_languages():
        raise Http404("No such feed.")
    if _over_limit(request):
        return HttpResponse("Too many requests.", status=429, headers={"Retry-After": "60"})
    response = HttpResponse(feed.cached_feed_xml(language), content_type="application/xml")
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response
