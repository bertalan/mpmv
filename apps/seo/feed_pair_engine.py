"""Feed pairs (SEO.20, spec 10): which (target country, language) pairs the Google feed offers.

Pure functions, no ORM. A pair is a country the marketplace ships to and the language the
items are written in. v1 pairs are EU countries only (D-59): no price rule exists yet for a
country outside the EU. English is the source language of every item (`SOURCE_LANGUAGE`).
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from apps.core.countries import EU_MEMBER_STATES

SOURCE_LANGUAGE = "en"


class StepUpRequired(PermissionError):
    """Staff change the feed pairs only right after a second-factor verification (ARC.24)."""


@dataclass(frozen=True, order=True)
class PairSpec:
    country: str
    language: str
    enabled: bool = False

    @property
    def key(self) -> str:
        return f"{self.country}-{self.language}"


NOT_EU = "not_eu"
UNKNOWN_LANGUAGE = "unknown_language"
GATED_LANGUAGE = "gated_language"


@dataclass(frozen=True)
class Refusal:
    """Why a pair is refused: a code and the pair's parts, turned into text by the service."""

    code: str
    country: str
    language: str


def refusals(
    spec: PairSpec, *, site_languages: Collection[str], gated: Collection[str]
) -> list[Refusal]:
    """Why `spec` cannot be a feed pair; empty when it can."""
    reasons: list[Refusal] = []
    if spec.country not in EU_MEMBER_STATES:
        reasons.append(Refusal(NOT_EU, spec.country, spec.language))
    if spec.language not in site_languages and spec.language != SOURCE_LANGUAGE:
        reasons.append(Refusal(UNKNOWN_LANGUAGE, spec.country, spec.language))
    elif spec.enabled and spec.language in gated:
        reasons.append(Refusal(GATED_LANGUAGE, spec.country, spec.language))
    return reasons


def propose(
    destinations: Iterable[str],
    *,
    site_languages: Sequence[str],
    gated: Collection[str],
    official: Mapping[str, tuple[str, ...]],
) -> list[PairSpec]:
    """The default pairs for the shipping destinations (EU only), sorted.

    The country's own language is on when it is a site language that is not gated (the first
    official language that is); English is always proposed, off. A country with no usable
    language gets English only, off.
    """
    usable = [code for code in site_languages if code not in gated]
    pairs: list[PairSpec] = []
    for country in sorted(set(destinations) & EU_MEMBER_STATES):
        own = next((c for c in official.get(country, ()) if c in usable), None)
        if own is not None:
            pairs.append(PairSpec(country, own, True))
        if own != SOURCE_LANGUAGE:
            pairs.append(PairSpec(country, SOURCE_LANGUAGE, False))
    return sorted(pairs)
