"""SEO.27: the pure feed exclusion predicate and the image floor."""

import datetime as dt

from apps.seo import feed_exclusion_engine as engine
from apps.seo.feed_exclusion_engine import FeedFacts, Rule

BEFORE = dt.date(2027, 1, 30)
FROM = dt.date(2027, 1, 31)
BIG = (800, 800)


def facts(
    product: Rule | None = None, *categories: Rule, cover: tuple[int, int] | None = BIG
) -> FeedFacts:
    return FeedFacts(product_rule=product, category_rules=categories, cover_size=cover)


def test_no_rule_and_a_good_cover_is_in_every_country() -> None:
    assert engine.feed_exclusion(facts(), "IT", FROM) is None


def test_a_banned_category_is_out_everywhere() -> None:
    f = facts(None, Rule(engine.NEVER))
    assert engine.feed_exclusion(f, "IT", BEFORE) == engine.REASON_NEVER
    assert engine.feed_exclusion(f, "DE", BEFORE) == engine.REASON_NEVER


def test_restricted_in_germany_is_out_for_germany_only() -> None:
    f = facts(Rule(engine.COUNTRIES, frozenset({"DE"})))
    assert engine.feed_exclusion(f, "IT", BEFORE) is None
    assert engine.feed_exclusion(f, "DE", BEFORE) == engine.REASON_RESTRICTED


def test_the_product_rule_overrides_the_category_rule() -> None:
    banned = Rule(engine.NEVER)
    assert engine.feed_exclusion(facts(Rule(engine.ALLOW), banned), "IT", BEFORE) is None
    restricted = Rule(engine.COUNTRIES, frozenset({"DE"}))
    assert engine.feed_exclusion(facts(restricted, banned), "IT", BEFORE) is None


def test_the_nearest_category_wins() -> None:
    child_allows_nothing_new = Rule(engine.COUNTRIES, frozenset({"FR"}))
    f = facts(None, child_allows_nothing_new, Rule(engine.NEVER))
    assert engine.feed_exclusion(f, "IT", BEFORE) is None
    assert engine.feed_exclusion(f, "FR", BEFORE) == engine.REASON_RESTRICTED


def test_a_480_by_640_cover_is_reported_before_the_deadline_and_left_out_from_it() -> None:
    f = facts(cover=(480, 640))
    assert engine.feed_exclusion(f, "IT", BEFORE) is None
    assert engine.image_floor_notice(f, BEFORE) == engine.NOTICE_IMAGE_FLOOR
    assert engine.feed_exclusion(f, "IT", FROM) == engine.REASON_IMAGE_FLOOR
    assert engine.image_floor_notice(f, FROM) is None


def test_exactly_500_by_500_passes_and_a_missing_cover_is_not_a_floor_case() -> None:
    assert engine.feed_exclusion(facts(cover=(500, 500)), "IT", FROM) is None
    assert engine.feed_exclusion(facts(cover=None), "IT", FROM) is None
    assert engine.image_floor_notice(facts(cover=(499, 900)), BEFORE) is not None
