"""VEN.37: the pure rules for a vendor's new slug (spec 04)."""

import pytest

from apps.vendors import engine


@pytest.mark.parametrize("slug", ["rossi-ceramics", "a", "shop-2", "x" * engine.SLUG_MAX_LENGTH])
def test_a_well_formed_slug_has_no_error(slug: str) -> None:
    assert engine.slug_error(slug, taken=frozenset()) is None


@pytest.mark.parametrize(
    "slug",
    ["", "Rossi", "rossi ceramics", "-rossi", "rossi-", "rossi--x", "x" * 81, "caffè", "a/b"],
)
def test_a_malformed_slug_is_refused(slug: str) -> None:
    assert engine.slug_error(slug, taken=frozenset()) is not None


@pytest.mark.parametrize("slug", sorted(engine.RESERVED_SLUGS))
def test_a_reserved_word_is_refused(slug: str) -> None:
    assert engine.slug_error(slug, taken=frozenset()) is not None


def test_the_reserved_words_cover_the_routes_a_shop_slug_could_shadow() -> None:
    assert {"admin", "api", "shop", "manager", "new"} <= engine.RESERVED_SLUGS


def test_a_taken_slug_is_refused() -> None:
    assert engine.slug_error("rossi", taken={"rossi"}) is not None
