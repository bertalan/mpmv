"""SEO.3: the Google Merchant product feed, pure parts. No Django, no ORM.

`build_items` turns product snapshots (gathered by `apps.seo.feed`) into feed items and drops what
must not be listed: a product that is not published, not sold online (on request, Q-31, or
catalogue only, Q-33) or without a price the tax engine decided. The price in a snapshot is the
gross consumer price; the engine never computes tax. The MPN is the product's own `mpn` field,
never the vendor SKU. A product without an image is left out (Merchant rejects it). A variant is
its own snapshot with `item_group_id` (the parent's public id) and Google attributes.
`feed_xml` writes an RSS 2.0 feed with the `g:` namespace; every value goes
through `escape` and characters XML cannot hold are removed.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from xml.sax.saxutils import escape

from apps.shipping.engine import unit_weight_kg

PUBLISHED = "published"
BUY = "buy"
AVAILABILITY = {
    "in_stock": "in_stock",
    "out_of_stock": "out_of_stock",
    "on_backorder": "backorder",
}
MAX_TITLE = 150  # the Merchant limits
MAX_DESCRIPTION = 5000
MAX_ADDITIONAL_IMAGES = 10  # the Merchant limit
NAMESPACE = "http://base.google.com/ns/1.0"
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class FeedShipping:
    """One gross shipping entry of the vendor, priced for one item weight (SHP.11: what checkout
    charges for that item alone, not a weight band's top)."""

    country: str
    service: str
    price: Decimal
    currency: str
    weight_kg: Decimal  # the unit weight priced, kg to 3 decimals as checkout rounds it
    postal_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class FeedProduct:
    """What the feed needs of a product in one language; the service fills it."""

    public_id: str  # the product's public UUID, never the pk
    language: str
    status: str
    sales_mode: str
    stock_status: str
    title: str
    description: str
    link: str
    price_gross: Decimal | None  # consumer price with VAT, None when the tax engine cannot decide
    currency: str
    legacy_id: int | None = None  # the legacy post id of this language
    image_link: str = ""
    additional_images: tuple[str, ...] = ()
    item_group_id: str = ""  # a variant: the parent product's public id
    attributes: tuple[tuple[str, str], ...] = ()  # Google names (size, color...) and values
    gtin: str = ""
    mpn: str = ""
    brand: str = ""
    google_category_id: int | None = None
    weight_kg: Decimal | None = None
    shipping: tuple[FeedShipping, ...] = ()
    vendor_id: int = 0
    vendor_public_id: str = ""  # SEO.21: the Merchant `external_seller_id`
    country_prices: tuple[tuple[str, Decimal | None], ...] = ()  # gross per target country


@dataclass(frozen=True)
class FeedItem:
    id: str
    title: str
    description: str
    link: str
    image_link: str
    additional_images: tuple[str, ...]
    item_group_id: str
    attributes: tuple[tuple[str, str], ...]
    availability: str
    price: str  # "12.20 EUR"
    gtin: str
    mpn: str
    brand: str
    google_category_id: int | None
    identifier_exists: bool
    shipping: tuple[FeedShipping, ...]
    external_seller_id: str = ""  # SEO.21: the vendor's public id, the same in every pair
    feed_label: str = ""  # SEO.21: the pair's country
    content_language: str = ""  # SEO.21: the pair's language


def item_id(product: FeedProduct) -> str:
    """The legacy post id of the language when there is one (it keeps the old item's history),
    else `mpmv-<public_id>` (never the pk, which leaks the sequence); one feed per language."""
    return str(product.legacy_id) if product.legacy_id else f"mpmv-{product.public_id}"


def money(amount: Decimal, currency: str) -> str:
    return f"{amount.quantize(_CENT)} {currency}"


def applicable_shipping(
    entries: Iterable[FeedShipping], weight_kg: Decimal | None
) -> tuple[FeedShipping, ...]:
    """The entries priced for this item's weight (the weight as checkout rounds it); none for an
    item without weight."""
    if weight_kg is None:
        return ()
    weight = unit_weight_kg(weight_kg)
    return tuple(e for e in entries if e.weight_kg == weight)


def listed(product: FeedProduct) -> bool:
    return (
        product.status == PUBLISHED
        and product.sales_mode == BUY
        and product.price_gross is not None
        and product.price_gross > 0
        and bool(product.title.strip())
        and bool(product.link)
        and bool(product.image_link)
    )


def build_item(product: FeedProduct) -> FeedItem | None:
    if not listed(product) or product.price_gross is None:
        return None
    return FeedItem(
        id=item_id(product),
        title=product.title.strip()[:MAX_TITLE],
        description=product.description.strip()[:MAX_DESCRIPTION],
        link=product.link,
        image_link=product.image_link,
        additional_images=product.additional_images[:MAX_ADDITIONAL_IMAGES],
        item_group_id=product.item_group_id,
        attributes=product.attributes,
        availability=AVAILABILITY.get(product.stock_status, "out_of_stock"),
        price=money(product.price_gross, product.currency),
        gtin=product.gtin,
        mpn=product.mpn,
        brand=product.brand,
        google_category_id=product.google_category_id,
        identifier_exists=bool(product.gtin or (product.mpn and product.brand)),
        shipping=applicable_shipping(product.shipping, product.weight_kg),
    )


def build_items(products: Iterable[FeedProduct]) -> list[FeedItem]:
    return [item for item in map(build_item, products) if item is not None]


def _text(value: object) -> str:
    return escape(_ILLEGAL.sub("", str(value)))


def _tag(name: str, value: object) -> str:
    return f"<g:{name}>{_text(value)}</g:{name}>"


def _shipping(entry: FeedShipping) -> str:
    codes = entry.postal_codes or ("",)
    return "".join(
        "<g:shipping>"
        + _tag("country", entry.country)
        + (_tag("postal_code", code) if code else "")
        + _tag("service", entry.service)
        + _tag("price", money(entry.price, entry.currency))
        + "</g:shipping>"
        for code in codes
    )


def _item_xml(item: FeedItem) -> str:
    parts = [
        _tag("id", item.id),
        f"<title>{_text(item.title)}</title>",
        f"<description>{_text(item.description)}</description>",
        f"<link>{_text(item.link)}</link>",
    ]
    if item.image_link:
        parts.append(_tag("image_link", item.image_link))
    parts += [_tag("additional_image_link", url) for url in item.additional_images]
    parts += [_tag("availability", item.availability), _tag("price", item.price)]
    parts.append(_tag("condition", "new"))
    if item.item_group_id:
        parts.append(_tag("item_group_id", item.item_group_id))
    parts += [_tag(name, value) for name, value in item.attributes]
    if item.brand:
        parts.append(_tag("brand", item.brand))
    if item.gtin:
        parts.append(_tag("gtin", item.gtin))
    if item.mpn:
        parts.append(_tag("mpn", item.mpn))
    if not item.identifier_exists:
        parts.append(_tag("identifier_exists", "no"))
    if item.google_category_id is not None:
        parts.append(_tag("google_product_category", item.google_category_id))
    if item.external_seller_id:
        parts.append(_tag("external_seller_id", item.external_seller_id))
    parts += [_shipping(entry) for entry in item.shipping]
    return "<item>" + "".join(parts) + "</item>"


def feed_xml(items: Iterable[FeedItem], *, title: str, link: str, language: str) -> str:
    body = "".join(_item_xml(item) for item in items)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<rss version="2.0" xmlns:g="{NAMESPACE}"><channel>'
        f"<title>{_text(title)}</title><link>{_text(link)}</link>"
        f"<language>{_text(language)}</language>{body}</channel></rss>"
    )
