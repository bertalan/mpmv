"""`next_boundary` refuses anything but a timezone-aware datetime (SEO.6 2b fix check)."""

import datetime as dt

import pytest

from apps.core import public_cache


def test_the_earliest_aware_datetime_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    soon = dt.datetime(2099, 1, 1, tzinfo=dt.UTC)
    later = dt.datetime(2099, 6, 1, tzinfo=dt.UTC)
    providers = [lambda now: later, lambda now: soon, lambda now: None]
    monkeypatch.setattr(public_cache, "_boundaries", providers)
    assert public_cache.next_boundary(dt.datetime(2090, 1, 1, tzinfo=dt.UTC)) == soon


@pytest.mark.parametrize("bad", [dt.datetime(2098, 1, 1), dt.date(2098, 1, 1)])
def test_a_naive_datetime_or_a_date_is_refused(
    monkeypatch: pytest.MonkeyPatch, bad: object
) -> None:
    monkeypatch.setattr(public_cache, "_boundaries", [lambda now: bad])
    with pytest.raises(TypeError):
        public_cache.next_boundary(dt.datetime(2090, 1, 1, tzinfo=dt.UTC))
