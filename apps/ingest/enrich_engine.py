"""ING.5: pure schema validation and policy checks for enriched texts. No ORM, no I/O."""

import html
import re
import unicodedata
from collections.abc import Mapping
from typing import Final, NamedTuple

from apps.ingest.enrichment import HARD_MAX_LENGTHS, TEXT_FIELDS, EnrichedText, TextPolicy

# Markup is never allowed (no sanitiser backs it): a tag, a comment, a processing instruction, a
# script URL or a markdown link, also when entity-encoded (``&lt;b&gt;``) or hidden with
# whitespace. The text is unescaped twice before the check.
_MARKUP = re.compile(r"<\s*[/!?a-zA-Z]|javascript\s*:|vbscript\s*:|data\s*:\s*text/html")
# Markdown links are found by a linear scan (``_has_md_link``), not one regex: an unbounded
# ``[^\]]*`` or ``\s*`` retried from every offset is quadratic on 100 KB of ``[`` (SEC.5 nightly).
_BRACKET = re.compile(r"[\[\]]")
_PAREN_OPEN = re.compile(r"\s*\(")
_REF_LINE_START = re.compile(r"^[^\S\n]*\[", re.MULTILINE)
_REF_TAIL = re.compile(r":\s*\S")
# No bounded repeats: the match is only ever used as a yes or no, so each branch needs one
# character of context and a scan retried at each offset stays linear (it may over-flag, e.g.
# "-.com", which is the safe side).
_URL = re.compile(
    r"(?:https?://|www\.)\S+"  # with a scheme or www
    r"|[\w.+-]@[\w-]+\.[\w-]"  # an e-mail address, whatever the label lengths
    r"|[a-z0-9-]\.(?:com|net|org|eu|it|de|fr|es|io|co|uk|info|shop|store|biz|ru|cn)\b",
    re.IGNORECASE,
)
_SINGLE_LINE = ("title", "seo_title", "seo_description")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# ECGT (directive (EU) 2024/825): generic environmental claims are never generated (CMP.8 note).
_ENV_CLAIMS = (
    "eco-friendly", "eco friendly", "environmentally friendly", "environment friendly",
    "green product", "sustainable", "climate neutral", "carbon neutral", "planet-friendly",
    "earth-friendly", "nature-friendly", "biodegradable", "eco-conscious",
)  # fmt: skip
# A wrong fitment claim makes customers buy parts that do not fit (spec 17): never generated.
_FITMENT_CLAIMS = (
    "fits all", "fits every", "universal fit", "compatible with", "fits the", "suitable for all",
)  # fmt: skip
_PLACEHOLDERS = ("lorem ipsum", "as an ai", "as a language model", "[insert", "tbd", "todo")


def _fold(value: str) -> str:
    """NFKC, case-folded, without invisible format characters (zero-width and the like), so a
    term cannot be hidden with fullwidth letters or a zero-width space."""
    text = unicodedata.normalize("NFKC", value).casefold()
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def _word(term: str) -> re.Pattern[str]:
    """The term as whole words: spaces match any whitespace, and a letter or digit may not
    touch either end ("tbd" is not in "matchbd", "sustainable" is not in "unsustainable")."""
    body = r"\s+".join(re.escape(part) for part in term.split())
    return re.compile(rf"(?<![^\W_]){body}(?![^\W_])")


_ENV_RES = tuple((t, _word(t)) for t in _ENV_CLAIMS)
_FITMENT_RES = tuple((t, _word(t)) for t in _FITMENT_CLAIMS)
_PLACEHOLDER_RES = tuple((t, _word(t)) for t in _PLACEHOLDERS)


def _has_md_link(text: str) -> bool:
    """An inline link or image ``[text](target)`` (any text length, blanks allowed before the
    parenthesis, a closing parenthesis somewhere after) or a reference definition ``[id]: url``
    at the start of a line. One pass over the brackets: linear in the text."""
    last_close = text.rfind(")")
    ref_starts = {m.end() - 1 for m in _REF_LINE_START.finditer(text)}
    first_open = first_ref_open = -1
    for match in _BRACKET.finditer(text):
        i = match.start()
        if text[i] == "[":
            if first_open < 0:
                first_open = i
            if first_ref_open < 0 and i in ref_starts:
                first_ref_open = i
            continue
        if first_open >= 0:
            paren = _PAREN_OPEN.match(text, i + 1)
            if paren and last_close >= paren.end():
                return True
            if 0 <= first_ref_open < i - 1 and _REF_TAIL.match(text, i + 1):
                return True
        first_open = first_ref_open = -1
    return False


def _unescaped(value: str) -> str:
    text = unicodedata.normalize("NFKC", value)
    for _ in range(2):
        text = html.unescape(text)
    return text


def validate_schema(raw: Mapping[str, object], lang: str) -> tuple[EnrichedText | None, list[str]]:
    """Accept a provider answer only if every key is known and present, every value is a string
    and none is above its hard length ceiling.
    Returns the typed text, or ``None`` with the list of schema errors."""
    errors = [f"unknown field: {key}" for key in raw if key not in TEXT_FIELDS]
    values: dict[str, str] = {}
    for name in TEXT_FIELDS:
        if name not in raw:
            errors.append(f"{name}: missing")
            continue
        value = raw[name]
        if not isinstance(value, str):
            errors.append(f"{name}: expected text, got {type(value).__name__}")
        elif len(value.strip()) > HARD_MAX_LENGTHS[name]:
            errors.append(f"{name}: longer than the hard limit of {HARD_MAX_LENGTHS[name]}")
        else:
            values[name] = value.strip()
    if errors:
        return None, errors
    return EnrichedText(lang=lang, **values), []


def check_policy(text: EnrichedText, policy: TextPolicy) -> list[str]:
    """The policy violations of a schema-valid text; an empty list means it is in policy."""
    violations: list[str] = []
    if text.lang not in policy.languages:
        violations.append(f"language not allowed: {text.lang}")
    for name in policy.required:
        if not getattr(text, name):
            violations.append(f"{name}: required")
    for name in TEXT_FIELDS:
        value = getattr(text, name)
        limit = min(policy.max_lengths.get(name, HARD_MAX_LENGTHS[name]), HARD_MAX_LENGTHS[name])
        if len(value) > limit:
            violations.append(f"{name}: longer than {limit} characters")
        if len(value) > HARD_MAX_LENGTHS[name]:
            # The hard ceiling holds on the raw value before any scan. NFKC in _unescaped can
            # expand it up to 18x (U+FDFA), which is harmless: every scan below is linear.
            continue
        decoded = _unescaped(value)
        if _MARKUP.search(_fold(decoded)) or _has_md_link(decoded):
            violations.append(f"{name}: contains HTML or a markup link")
        if not policy.allow_urls and _URL.search(decoded):
            violations.append(f"{name}: contains a URL")
        if name in _SINGLE_LINE and _CONTROL.search(value):
            violations.append(f"{name}: contains a line break or control character")
        lowered = _fold(decoded)
        for term in policy.banned_terms:
            if _fold(term) in lowered:  # a banned term is a plain substring, by design
                violations.append(f"{name}: banned term {term!r}")
        for term, pattern in _ENV_RES:
            if pattern.search(lowered):
                violations.append(f"{name}: generic environmental claim {term!r}")
        for term, pattern in _FITMENT_RES:
            if pattern.search(lowered):
                violations.append(f"{name}: unverified fitment claim {term!r}")
        for term, pattern in _PLACEHOLDER_RES:
            if pattern.search(lowered):
                violations.append(f"{name}: placeholder or model boilerplate {term!r}")
    return violations


ACCEPTED: Final = "accepted"
SCHEMA_INVALID: Final = "schema_invalid"
OUT_OF_POLICY: Final = "out_of_policy"


class GateResult(NamedTuple):
    """The verdict of `gate`. ``text`` is set whenever the schema held (also out of policy);
    only the ``accepted`` outcome may be used."""

    text: EnrichedText | None
    outcome: str
    violations: list[str]


def gate(raw: Mapping[str, object], lang: str, policy: TextPolicy) -> GateResult:
    """The one gate every AI text passes: schema first, then policy.

    Whatever stores, publishes or copies a provider's text (the enrichment service, the ING.14
    providers, the publish path, I18N.4) calls this and uses the text only on ``accepted``;
    calling `validate_schema` or `check_policy` alone would skip half of the gate.
    """
    text, errors = validate_schema(raw, lang)
    if text is None:
        return GateResult(None, SCHEMA_INVALID, errors)
    violations = check_policy(text, policy)
    return GateResult(text, OUT_OF_POLICY if violations else ACCEPTED, violations)


def can_write_language(lang: str, policy: TextPolicy, existing: Mapping[str, object]) -> bool:
    """The enricher writes only an allowed language (EN until I18N.8) and never over a language
    that already has texts, which is how the MIG.3 Italian texts stay untouched (Q-71)."""
    return lang in policy.languages and not existing.get(lang)
