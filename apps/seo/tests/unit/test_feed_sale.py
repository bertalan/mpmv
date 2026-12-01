"""SEO.3: the sale price of a feed item, pure rules. A sale never reaches the feed expired,
equal to or above the regular price, or without a window Google can read."""

import datetime as dt
from dataclasses import replace
from decimal import Decimal

from apps.seo import feed_engine as engine
from apps.seo.tests.unit.test_feed_engine import product

D = Decimal
NOW = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.UTC)
START = NOW - dt.timedelta(days=1)
END = NOW + dt.timedelta(days=2)


def _item(**kwargs: object) -> engine.FeedItem:
    found = engine.build_item(replace(product(), **kwargs), now=NOW)  # type: ignore[arg-type]
    assert found is not None
    return found


def test_an_active_sale_has_a_price_and_an_iso_window() -> None:
    item = _item(sale_price_gross=D("9.76"), sale_from=START, sale_to=END)
    assert item.sale_price == "9.76 EUR"
    assert item.sale_window == "2026-11-30T12:00+0000/2026-12-03T12:00+0000"
    xml = engine.feed_xml([item], title="t", link="https://x.example/", language="en")
    assert "<g:sale_price>9.76 EUR</g:sale_price>" in xml
    assert "<g:sale_price_effective_date>2026-11-30T12:00+0000/" in xml


def test_a_finished_sale_is_dropped() -> None:
    assert _item(sale_price_gross=D("9"), sale_from=START, sale_to=NOW).sale_price == ""


def test_a_sale_not_below_the_regular_price_is_dropped() -> None:
    assert _item(sale_price_gross=D("12.2"), sale_from=START, sale_to=END).sale_price == ""


def test_an_upcoming_sale_with_both_dates_is_listed_with_its_window() -> None:
    item = _item(sale_price_gross=D("9"), sale_from=END, sale_to=END + dt.timedelta(days=1))
    assert item.sale_price == "9.00 EUR"
    assert item.sale_window


def test_an_open_ended_sale_that_has_started_has_no_window() -> None:
    item = _item(sale_price_gross=D("9"), sale_from=START, sale_to=None)
    assert item.sale_price == "9.00 EUR"
    assert item.sale_window == ""


def test_an_upcoming_open_ended_sale_is_dropped_until_it_starts() -> None:
    assert _item(sale_price_gross=D("9"), sale_from=END, sale_to=None).sale_price == ""


def test_a_sale_that_ends_starts_now_when_it_has_no_start() -> None:
    item = _item(sale_price_gross=D("9"), sale_from=None, sale_to=END)
    assert item.sale_window.startswith("2026-12-01T12:00+0000/")
