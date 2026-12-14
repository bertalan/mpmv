"""ARC.40: cache generations live in PostgreSQL, so a bump in one process reaches every process.

Done when (slice 1): the generation is a database row bumped with `F() + 1` in the caller's
transaction; a rolled-back change leaves it alone; reads are memoised per process for a few
seconds only, and the bumping process sees its own bump at once.
"""

import pytest
from django.db import connection, transaction
from django.db.models import F
from django.test.utils import CaptureQueriesContext

from apps.core import cache_generations
from apps.core.models import CacheGeneration
from apps.core.tests.factories import CacheGenerationFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    now = [1000.0]
    monkeypatch.setattr("apps.core.cache_generations.time.monotonic", lambda: now[0])
    return now


def test_an_unknown_generation_is_zero_and_the_first_bump_makes_it_one() -> None:
    assert cache_generations.generation("test.a") == 0
    cache_generations.bump("test.a")
    assert cache_generations.generation("test.a") == 1
    assert CacheGeneration.objects.get(name="test.a").value == 1


def test_bumps_add_one_and_names_are_independent() -> None:
    cache_generations.bump("test.a")
    cache_generations.bump("test.a")
    cache_generations.bump("test.b")
    assert cache_generations.generation("test.a") == 2
    assert cache_generations.generation("test.b") == 1


def test_an_existing_row_is_bumped_in_place() -> None:
    CacheGenerationFactory.create(name="test.a", value=7)
    cache_generations.bump("test.a")
    assert cache_generations.generation("test.a") == 8
    assert CacheGeneration.objects.filter(name="test.a").count() == 1


def test_a_rolled_back_change_leaves_the_generation_alone() -> None:
    cache_generations.bump("test.a")

    def change_that_fails() -> None:
        with transaction.atomic():
            cache_generations.bump("test.a")
            raise RuntimeError("the change fails")

    with pytest.raises(RuntimeError):
        change_that_fails()
    cache_generations.forget()
    assert cache_generations.generation("test.a") == 1


def test_a_read_is_memoised_for_a_few_seconds(clock: list[float]) -> None:
    cache_generations.generation("test.a")
    with CaptureQueriesContext(connection) as queries:
        cache_generations.generation("test.a")
    assert len(queries) == 0
    clock[0] += cache_generations.MEMO_SECONDS + 0.1
    with CaptureQueriesContext(connection) as queries:
        cache_generations.generation("test.a")
    assert len(queries) == 1


def test_the_bumping_process_sees_its_bump_at_once(clock: list[float]) -> None:
    assert cache_generations.generation("test.a") == 0
    cache_generations.bump("test.a")
    assert cache_generations.generation("test.a") == 1


def test_a_bump_made_by_another_process_shows_once_the_memo_expires(clock: list[float]) -> None:
    """Another process's bump is a committed row update this process was not told about."""
    cache_generations.bump("test.a")
    assert cache_generations.generation("test.a") == 1
    CacheGeneration.objects.filter(name="test.a").update(value=F("value") + 1)  # elsewhere
    assert cache_generations.generation("test.a") == 1  # stale for at most MEMO_SECONDS
    clock[0] += cache_generations.MEMO_SECONDS + 0.1
    assert cache_generations.generation("test.a") == 2
