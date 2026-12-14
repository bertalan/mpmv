"""Find visible bare text in Django templates (I18N.5 2/3).

A template in the translated scopes must put every visible word inside `{% translate %}` or
`{% blocktranslate %}`. The scan tokenizes with Django's own Lexer, replaces every template tag
and variable by a marker, then reads the result as HTML: text nodes and the user-visible attributes
(`alt`, `title`, `placeholder`, `aria-label`) are checked, everything else is ignored.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

from django.template.base import Lexer, TokenType

MARK = "\x00"
VISIBLE_ATTRS = frozenset({"alt", "title", "placeholder", "aria-label", "aria-description"})
SKIPPED_ELEMENTS = frozenset({"script", "style"})
# Two letters or more; an all-capitals word (MPMV, EUR, RSS, ICS) is a brand, a code or an acronym.
_WORD = re.compile(r"(?![A-Z]+\b)[^\W\d_]{2,}")
_OPEN = re.compile(r"(?:translate|trans|blocktranslate|blocktrans|comment|verbatim)\b")


def _flatten(source: str) -> str:
    """Template source with tags, variables and comments replaced by a marker (translate blocks too)."""
    out: list[str] = []
    skip_until: str | None = None
    for token in Lexer(source).tokenize():
        if token.token_type == TokenType.BLOCK:
            name = token.contents.split(None, 1)[0] if token.contents.strip() else ""
            if skip_until:
                if name == skip_until:
                    skip_until = None
                continue
            if _OPEN.match(token.contents) and name in {
                "blocktranslate",
                "blocktrans",
                "comment",
                "verbatim",
            }:
                skip_until = "end" + name
            out.append(MARK)
        elif skip_until:
            continue
        elif token.token_type == TokenType.TEXT:
            out.append(token.contents)
        elif token.token_type == TokenType.VAR:
            out.append(MARK)
    return "".join(out)


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hits: list[str] = []
        self._skip = 0

    def _check(self, text: str) -> None:
        text = text.replace(MARK, " ")
        match = _WORD.search(text)
        if match:
            self.hits.append(match.group(0))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SKIPPED_ELEMENTS:
            self._skip += 1
        for name, value in attrs:
            if name in VISIBLE_ATTRS and value:
                self._check(value)

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIPPED_ELEMENTS and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._check(data)


def bare_text(path: Path) -> list[str]:
    """The first visible word of every bare text run in the template (empty when clean)."""
    collector = _Collector()
    collector.feed(_flatten(path.read_text(encoding="utf-8")))
    collector.close()
    return collector.hits
