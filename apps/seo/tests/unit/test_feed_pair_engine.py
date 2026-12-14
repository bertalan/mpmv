"""Feed pair rules without a database (SEO.20)."""

from apps.core.countries import OFFICIAL_LANGUAGES
from apps.seo import feed_pair_engine as engine
from apps.seo.feed_pair_engine import PairSpec


def _propose(
    destinations: list[str], site: list[str], gated: list[str] | None = None
) -> list[PairSpec]:
    return engine.propose(
        destinations, site_languages=site, gated=gated or [], official=OFFICIAL_LANGUAGES
    )


def test_own_language_is_on_and_english_is_off() -> None:
    assert _propose(["IT", "DE", "NL"], ["en", "it", "de"]) == [
        PairSpec("DE", "de", True),
        PairSpec("DE", "en", False),
        PairSpec("IT", "en", False),
        PairSpec("IT", "it", True),
        PairSpec("NL", "en", False),
    ]


def test_a_gated_language_is_not_proposed_on() -> None:
    pairs = _propose(["DE"], ["en", "it", "de"], gated=["de"])
    assert pairs == [PairSpec("DE", "en", False)]


def test_a_non_eu_destination_is_not_proposed() -> None:
    assert _propose(["CH", "GB", "US"], ["en", "it"]) == []


def test_english_speaking_country_has_one_pair() -> None:
    assert _propose(["IE"], ["en", "it"]) == [PairSpec("IE", "en", True)]


def test_refusals() -> None:
    kw = {"site_languages": ["en", "it", "de"], "gated": ["de"]}
    assert engine.refusals(PairSpec("IT", "it", True), **kw) == []
    assert engine.refusals(PairSpec("DE", "de", False), **kw) == []
    assert engine.refusals(PairSpec("DE", "de", True), **kw) == [
        engine.Refusal(engine.GATED_LANGUAGE, "DE", "de")
    ]
    assert engine.refusals(PairSpec("CH", "en"), **kw) == [
        engine.Refusal(engine.NOT_EU, "CH", "en")
    ]
    assert engine.refusals(PairSpec("IT", "fr"), **kw) == [
        engine.Refusal(engine.UNKNOWN_LANGUAGE, "IT", "fr")
    ]
