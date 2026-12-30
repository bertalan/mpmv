"""SEO.4: the Meta catalog feed of one enabled (country, language) pair (spec 10). Reads only.

Built from the SEO.21 items (`merchant_items`), so the price, currency, link and every leave-out
reason are the Google feed's. The Merchant API sync is SEO.24, not here. There is no public route
yet: like the Google XML, the file is a staff preview until a route is planned.
"""

from django.utils import translation
from django.utils.translation import gettext as _

from apps.core.site_url import site_root_url

from .merchant_items import Pair, PairItems, merchant_items
from .meta_catalog_engine import feed_xml


def meta_catalog_feed(pair: Pair, *, report: PairItems | None = None, title: str = "") -> str:
    """The Meta feed XML of `pair`; pass an already computed `report` to reuse it."""
    report = report or merchant_items(pair)
    with translation.override(pair.language):
        channel_title = title or str(_("Products"))
    return feed_xml(report.items, title=channel_title, link=site_root_url(), language=pair.language)
