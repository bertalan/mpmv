"""THM.23: the seeded English is British and the seeded German is standard German (no database).

Done-when: "the seeded English texts use British spelling (for example colour, catalogue) and the
German texts standard German, with no regional variant". The walk covers every text of the seed
data and of the demo home, blog and pages: `{language: text}` dicts, and any plain string (a
street name is not under a language key).
"""

import re
from collections.abc import Iterator
from dataclasses import fields, is_dataclass
from types import ModuleType
from typing import Any

from apps.seed import data, demo_home, demo_pages

MODULES: tuple[ModuleType, ...] = (data, demo_home, demo_pages)

# American-only spellings; stems end at a word boundary. Deliberately absent: -ize words
# (valid Oxford British spelling) and "tire" (valid British as a verb). -yze stays: British
# English only writes -yse.
AMERICAN = re.compile(
    r"\b(colors?|colored|colorful|catalogs?|centers?|favorites?|gray|neighbors?|jewelry|"
    r"honors?|flavors?|behaviors?|theaters?|labor|aluminum|analy[z]\w*|plow|skeptic\w*)\b",
    re.IGNORECASE,
)
# Swiss spelling (ss for ß, German strings only) and words that are Swiss or Austrian only.
SWISS_SS = re.compile(r"\w*(strasse|gross|grosse|fuss|maass)\b", re.IGNORECASE)
REGIONAL_WORDS = re.compile(
    r"\b(velo|trottoir|jänner|paradeiser|erdäpfel|rüebli|znüni|parkieren|billett)\b",
    re.IGNORECASE,
)
SWISS_QUOTES = re.compile("[«»]")


def walk(value: Any, language: str | None = None) -> Iterator[tuple[str | None, str]]:
    """Yield `(language, text)` for every string in `value`, descending through containers."""
    if isinstance(value, str):
        yield language, value
    elif isinstance(value, dict):
        for key, item in value.items():
            nested = key if isinstance(key, str) and len(key) == 2 else language
            yield from walk(item, nested)
    elif isinstance(value, list | tuple | set | frozenset):
        for item in value:
            yield from walk(item, language)
    elif is_dataclass(value) and not isinstance(value, type):
        for field in fields(value):
            yield from walk(getattr(value, field.name), language)


def seed_texts() -> list[tuple[str | None, str]]:
    found: list[tuple[str | None, str]] = []
    for module in MODULES:
        for name, value in vars(module).items():
            if name.startswith("_") or isinstance(value, ModuleType | type):
                continue
            found.extend(walk(value))
    return found


def test_the_walk_finds_english_and_german_texts() -> None:
    languages = {language for language, _ in seed_texts()}
    assert {"en", "de"} <= languages


def test_the_seeded_english_uses_british_spelling() -> None:
    bad = {text for language, text in seed_texts() if language == "en" and AMERICAN.search(text)}
    assert not bad, f"American spelling in the seeded English: {sorted(bad)[:5]}"


def test_the_seeded_english_names_colour_and_catalogue_the_british_way() -> None:
    english = " ".join(text for language, text in seed_texts() if language == "en").lower()
    assert "colour" in english
    assert "catalogue" in english


def test_the_seeded_german_is_standard_german_without_swiss_spelling() -> None:
    bad = {text for language, text in seed_texts() if language == "de" and SWISS_SS.search(text)}
    assert not bad, f"Swiss ss spelling (standard German writes ß): {sorted(bad)[:5]}"


def test_the_seeded_german_has_no_regional_words_or_quotes() -> None:
    bad = {
        text
        for language, text in seed_texts()
        if language == "de" and (REGIONAL_WORDS.search(text) or SWISS_QUOTES.search(text))
    }
    assert not bad, f"regional German in the seed: {sorted(bad)[:5]}"
