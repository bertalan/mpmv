"""SEO.4: the Meta catalog feed, pure parts. No Django, no ORM.

Maps the SEO.21 `FeedItem`s of one (country, language) pair to Meta's catalog fields and writes an
RSS 2.0 file in the `g:` namespace (Meta accepts CSV, TSV, RSS XML and Atom XML; XML is what the
Google item writer already produces). The items are the Google items: same price, currency, link
and exclusions, so nothing is decided here. Rules (Meta commerce catalog fields,
https://developers.facebook.com/docs/commerce-platform/catalog/fields):

- `price` is `9.99 EUR`: a number with a period, a space, an ISO 4217 code; one currency per feed.
- `availability` is `in stock`, `out of stock` or `preorder` (spaces, not Google's underscores).
  Preorder is only for eligible integrations, so a backorder item is sent as `out of stock`.
- `condition` is `new`: the marketplace sells new goods only.
- `brand` is sent when known; an item with no gtin, mpn or brand sends `identifier_exists` `no`
  (the Meta rule), as the Google item does.
- `shipping` is the one string `Country:Region:Service:Price` per entry (region empty), joined by
  commas; Meta has no postal-code groups, so entries equal but for the postcode are sent once.
- `additional_image_link` is one comma-separated list; `item_group_id` is shared by the variants.
"""

import re
from collections.abc import Iterable
from xml.sax.saxutils import escape

from .feed_engine import NAMESPACE, FeedItem, FeedShipping, money

MAX_ID = 100
MAX_TITLE = 200
MAX_DESCRIPTION = 9999
MAX_BRAND = 100
MAX_MPN = 100
AVAILABILITY = {
    "in_stock": "in stock",
    "out_of_stock": "out of stock",
    "backorder": "out of stock",
}
CONDITION = "new"
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def availability(google_value: str) -> str:
    """Meta's availability for a Google one; anything unknown is `out of stock`."""
    return AVAILABILITY.get(google_value, "out of stock")


def shipping_value(entries: Iterable[FeedShipping]) -> str:
    """`IT::Standard:9.90 EUR,...`: country, empty region, service, price; no duplicates."""
    seen: list[str] = []
    for e in entries:
        service = e.service.replace(",", " ").replace(":", " ")
        value = f"{e.country}::{service}:{money(e.price, e.currency)}"
        if value not in seen:
            seen.append(value)
    return ",".join(seen)


def fields(item: FeedItem) -> list[tuple[str, str]]:
    """The Meta field names and values of one item, in feed order; an empty optional is absent."""
    out: list[tuple[str, str]] = [
        ("id", item.id[:MAX_ID]),
        ("title", item.title[:MAX_TITLE]),
        ("description", item.description[:MAX_DESCRIPTION]),
        ("availability", availability(item.availability)),
        ("condition", CONDITION),
        ("price", item.price),
        ("link", item.link),
        ("image_link", item.image_link),
    ]
    if item.additional_images:
        out.append(("additional_image_link", ",".join(item.additional_images)))
    if item.brand:
        out.append(("brand", item.brand[:MAX_BRAND]))
    if item.gtin:
        out.append(("gtin", item.gtin))
    if item.mpn:
        out.append(("mpn", item.mpn[:MAX_MPN]))
    if not item.identifier_exists:
        out.append(("identifier_exists", "no"))
    if item.item_group_id:
        out.append(("item_group_id", item.item_group_id[:MAX_ID]))
    out += list(item.attributes)
    if item.google_category_id is not None:
        out.append(("google_product_category", str(item.google_category_id)))
    if item.shipping:
        out.append(("shipping", shipping_value(item.shipping)))
    return out


def _text(value: object) -> str:
    return escape(_ILLEGAL.sub("", str(value)))


def _item_xml(item: FeedItem) -> str:
    parts = []
    for name, value in fields(item):
        tag = name if name in ("title", "description", "link") else f"g:{name}"
        parts.append(f"<{tag}>{_text(value)}</{tag}>")
    return "<item>" + "".join(parts) + "</item>"


def feed_xml(items: Iterable[FeedItem], *, title: str, link: str, language: str) -> str:
    body = "".join(_item_xml(item) for item in items)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<rss version="2.0" xmlns:g="{NAMESPACE}"><channel>'
        f"<title>{_text(title)}</title><link>{_text(link)}</link>"
        f"<language>{_text(language)}</language>{body}</channel></rss>"
    )
