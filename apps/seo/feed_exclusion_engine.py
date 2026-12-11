"""Which products stay out of the Google feed, and why (SEO.27, spec 10). Pure: no Django, no ORM.

Staff can keep a product, or a whole category with its descendants, out of the feed for good
("never": a category Google bans from Shopping) or only in some countries ("countries":
restricted products). A setting on the product replaces the settings of its categories; of the
categories, the nearest one to the product wins (a child overrides its parent). The mode
"allow" on a product clears an inherited exclusion.

A cover image smaller than 500x500 pixels (original size, never upscaled) leaves the item out
from 31 January 2027 and is reported before that date. Both numbers are to be checked at SEO.29
against Google's own text; change them here only.
"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

NEVER = "never"
COUNTRIES = "countries"
ALLOW = "allow"
MODES = (NEVER, COUNTRIES, ALLOW)

# To be checked at SEO.29 (the date Google starts to refuse small images, and the size).
IMAGE_FLOOR_PX = 500
IMAGE_FLOOR_FROM = dt.date(2027, 1, 31)

REASON_NEVER = "never_in_feed"
REASON_RESTRICTED = "restricted_in_country"
REASON_IMAGE_FLOOR = "cover_below_image_floor"
NOTICE_IMAGE_FLOOR = "cover_below_image_floor_from_deadline"


@dataclass(frozen=True)
class Rule:
    mode: str
    countries: frozenset[str] = frozenset()


@dataclass(frozen=True)
class FeedFacts:
    """What the exclusion needs of a product: its own rule, the rules of its category chain
    (nearest first, only categories that have one) and the pixel size of its cover."""

    product_rule: Rule | None = None
    category_rules: Sequence[Rule] = ()
    cover_size: tuple[int, int] | None = None


def effective_rule(facts: FeedFacts) -> Rule | None:
    if facts.product_rule is not None:
        return facts.product_rule
    return facts.category_rules[0] if facts.category_rules else None


def cover_below_floor(cover_size: tuple[int, int] | None) -> bool:
    """True when the cover is known and either side is under the floor; no cover is a different
    problem (the feed already needs an image) and is not reported here."""
    return cover_size is not None and min(cover_size) < IMAGE_FLOOR_PX


def feed_exclusion(facts: FeedFacts, country: str, today: dt.date) -> str | None:
    """The reason the product is left out of the feed of `country`, or None."""
    rule = effective_rule(facts)
    if rule is not None:
        if rule.mode == NEVER:
            return REASON_NEVER
        if rule.mode == COUNTRIES and country.upper() in rule.countries:
            return REASON_RESTRICTED
    if today >= IMAGE_FLOOR_FROM and cover_below_floor(facts.cover_size):
        return REASON_IMAGE_FLOOR
    return None


def image_floor_notice(facts: FeedFacts, today: dt.date) -> str | None:
    """Before the deadline, a cover under the floor is reported: it will leave the feed."""
    if today < IMAGE_FLOOR_FROM and cover_below_floor(facts.cover_size):
        return NOTICE_IMAGE_FLOOR
    return None
