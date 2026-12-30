"""Pure rules of the fitment CSV (FIT.4, spec 17 §17.3.3). No Django, no database.

The header is `sku;mode;<level codes of the scheme>;year_from;year_to;exclude`, so the format is
the same in every sector. This module reads and checks the header and the rows and writes the
same format back; matching names to nodes, staging and the write path belong to the services.
Every refusal is a message that names the line (the header is line 1) and the reason.
"""

import csv
import io
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from apps.fitment.engine import SPECIFIC, UNIVERSAL

# Translation without Django (ARC.18: the engine stays pure). The messages are English until the
# fitment app installs Django's `gettext` at start-up (`FitmentConfig.ready`); the catalog tool
# extracts the `_()` calls below like any other.
_translate: Callable[[str], str] = str


def install_translation(translate: Callable[[str], str]) -> None:
    """Make the messages follow the active language (set once, at start-up)."""
    global _translate  # one start-up hook
    _translate = translate


def _(message: str) -> str:
    return _translate(message)


DELIMITER = ";"
REPLACE = "replace"
ADD = "add"
LOAD_MODES = (REPLACE, ADD)
DEFAULT_LOAD_MODE = REPLACE

MAX_ROWS = 500_000
# Under the 26 MiB request body cap of the proxy (deploy/caddy/Caddyfile, SEC.2), which leaves
# room for the multipart form around the file. Spec 17 §17.3.3 matches (owner decision).
MAX_BYTES = 25 * 1024 * 1024

SKU = "sku"
MODE = "mode"
YEAR_FROM = "year_from"
YEAR_TO = "year_to"
EXCLUDE = "exclude"
FIXED_COLUMNS = (SKU, MODE, YEAR_FROM, YEAR_TO, EXCLUDE)
_REQUIRED_FIXED = (SKU, MODE)
_FILE_MODES = (SPECIFIC, UNIVERSAL)  # an undeclared product has no row to write
_TRUE = ("1", "true", "yes")
_FALSE = ("", "0", "false", "no")
# A spreadsheet runs a cell that starts with one of these as a formula. Export prefixes such a
# text cell with `'`; a cell that really starts with `'` gets one more, so import strips exactly
# one `'` and the round trip is exact.
_ESCAPED_LEAD = ("=", "+", "-", "@", "\t", "\r", "'")
_ESCAPE = "'"


@dataclass(frozen=True)
class CsvRow:
    """One valid row: the node names from the top level down, an optional year range."""

    line: int
    sku: str
    mode: str
    names: tuple[str, ...] = ()
    year_from: int | None = None
    year_to: int | None = None
    is_exclusion: bool = False

    def content(self) -> tuple[object, ...]:
        """Everything but the line number: what a round trip must keep."""
        return (
            self.sku,
            self.mode,
            self.names,
            self.year_from,
            self.year_to,
            self.is_exclusion,
        )


@dataclass
class ParsedCsv:
    rows: list[CsvRow] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    rows_read: int = 0

    @property
    def rows_rejected(self) -> int:
        return self.rows_read - len(self.rows)

    def by_sku(self) -> dict[str, list[CsvRow]]:
        """The rows of each SKU in file order: what a `replace` swaps as a whole."""
        grouped: dict[str, list[CsvRow]] = {}
        for row in self.rows:
            grouped.setdefault(row.sku, []).append(row)
        return grouped


def load_mode_error(load_mode: str) -> str | None:
    if load_mode in LOAD_MODES:
        return None
    return _("Unknown load mode %(mode)s: use %(first)s or %(second)s.") % {
        "mode": repr(load_mode),
        "first": LOAD_MODES[0],
        "second": LOAD_MODES[1],
    }


def header_for(level_codes: Sequence[str]) -> list[str]:
    return [SKU, MODE, *level_codes, YEAR_FROM, YEAR_TO, EXCLUDE]


def file_size_error(size: int) -> str | None:
    if size > MAX_BYTES:
        return _("The file is over %(mb)s MiB.") % {"mb": MAX_BYTES // (1024 * 1024)}
    return None


def header_errors(cells: Sequence[str], level_codes: Sequence[str]) -> list[str]:
    """The reasons a header cannot be used; empty when it can. The column order is free."""
    names = [cell.strip().lstrip("﻿").casefold() for cell in cells]
    level_codes = [code.casefold() for code in level_codes]  # the header cells are folded too
    errors: list[str] = []
    allowed = {*FIXED_COLUMNS, *level_codes}
    for name in dict.fromkeys(names):
        if names.count(name) > 1:
            errors.append(
                _("Line 1: the column %(name)s appears more than once.") % {"name": repr(name)}
            )
        if name not in allowed:
            errors.append(_("Line 1: unknown column %(name)s.") % {"name": repr(name)})
    expected = [*_REQUIRED_FIXED, *level_codes]
    for name in expected:
        if name not in names:
            errors.append(_("Line 1: the column %(name)s is missing.") % {"name": repr(name)})
    return errors


def _neutralise(text: str) -> str:
    """Make a text cell safe to open in a spreadsheet (see `_ESCAPED_LEAD`)."""
    return _ESCAPE + text if text.startswith(_ESCAPED_LEAD) else text


def _restore(text: str) -> str:
    """Undo `_neutralise`: drop one leading `'`."""
    return text[1:] if text.startswith(_ESCAPE) else text


def _year(text: str, name: str) -> int | None:
    if not text:
        return None
    if not (text.isascii() and text.isdigit()):
        raise ValueError(
            _("%(column)s %(value)s is not a year.") % {"column": name, "value": repr(text)}
        )
    return int(text)


def _flag(text: str) -> bool:
    folded = text.casefold()
    if folded in _TRUE:
        return True
    if folded in _FALSE:
        return False
    raise ValueError(_("exclude %(value)s must be 0 or 1.") % {"value": repr(text)})


def _row_from(
    line: int, record: dict[str, str], level_codes: Sequence[str], years_enabled: bool
) -> CsvRow:
    """Build one row, or raise `ValueError` with the reason."""
    sku = " ".join(_restore(record.get(SKU, "")).split())
    if not sku:
        raise ValueError(_("the sku is empty."))
    mode = record.get(MODE, "").strip().casefold()
    if mode not in _FILE_MODES:
        raise ValueError(
            _("the mode %(mode)s must be %(specific)s or %(universal)s.")
            % {"mode": repr(mode), "specific": SPECIFIC, "universal": UNIVERSAL}
        )
    cells = [" ".join(_restore(record.get(code, "")).split()) for code in level_codes]
    filled = [bool(cell) for cell in cells]
    depth = sum(filled)
    if depth and not all(filled[:depth]):
        raise ValueError(_("a level is filled below an empty level."))
    names = tuple(cells[:depth])
    year_from = _year(record.get(YEAR_FROM, "").strip(), YEAR_FROM)
    year_to = _year(record.get(YEAR_TO, "").strip(), YEAR_TO)
    is_exclusion = _flag(record.get(EXCLUDE, "").strip())
    if year_from is not None and year_to is not None and year_from > year_to:
        raise ValueError(_("the first year is after the last year."))
    if (year_from is not None or year_to is not None) and not years_enabled:
        raise ValueError(_("this scheme does not use a year."))
    if mode == UNIVERSAL and (names or year_from is not None or year_to is not None):
        raise ValueError(_("a universal row takes no node and no year."))
    if mode == UNIVERSAL and is_exclusion:
        raise ValueError(_("a universal row cannot be an exclusion."))
    if mode == SPECIFIC and not names:
        raise ValueError(_("a specific row needs at least the first level."))
    return CsvRow(line, sku, mode, names, year_from, year_to, is_exclusion)


def parse_csv(
    text: str,
    level_codes: Sequence[str],
    *,
    years_enabled: bool = True,
    max_rows: int = MAX_ROWS,
) -> ParsedCsv:
    """Read a file: the header first, then every row. Bad rows are listed, good rows are kept.

    A bad header, an empty file or more than `max_rows` rows refuse the whole file (no rows).
    A SKU that mixes `universal` and `specific` rows is refused from the second row on. Blank
    lines are skipped and not counted.
    """
    result = ParsedCsv()
    level_codes = [code.casefold() for code in level_codes]
    reader = csv.reader(io.StringIO(text), delimiter=DELIMITER)
    try:
        header = next(reader)
    except StopIteration:
        result.errors.append(_("The file is empty."))
        return result
    problems = header_errors(header, level_codes)
    if problems:
        result.errors.extend(problems)
        return result
    names = [cell.strip().lstrip("﻿").casefold() for cell in header]
    modes: dict[str, str] = {}
    for cells in reader:
        line = reader.line_num
        if not any(cell.strip() for cell in cells):
            continue
        result.rows_read += 1
        if result.rows_read > max_rows:
            result.errors.append(_("The file has more than %(max)s rows.") % {"max": max_rows})
            return ParsedCsv(errors=result.errors, rows_read=result.rows_read)
        if len(cells) != len(names):
            result.errors.append(
                _("Line %(line)s: %(found)s columns instead of %(expected)s.")
                % {"line": line, "found": len(cells), "expected": len(names)}
            )
            continue
        try:
            row = _row_from(line, dict(zip(names, cells, strict=True)), level_codes, years_enabled)
            earlier = modes.get(row.sku.casefold())
            if earlier is not None and earlier != row.mode:
                raise ValueError(_("the sku was already given as %(mode)s.") % {"mode": earlier})
        except ValueError as exc:
            result.errors.append(_("Line %(line)s: %(reason)s") % {"line": line, "reason": exc})
            continue
        modes[row.sku.casefold()] = row.mode
        result.rows.append(row)
    return result


def render_csv(rows: Iterable[CsvRow], level_codes: Sequence[str]) -> str:
    """The rows in the format `parse_csv` reads: header first, `\\n` line ends, `;` delimiter."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=DELIMITER, lineterminator="\n")
    writer.writerow(header_for(level_codes))
    depth = len(level_codes)
    for row in rows:
        if row.mode not in _FILE_MODES or len(row.names) > depth:
            raise ValueError(f"The row of {row.sku!r} cannot be written.")
        padded = [*row.names, *([""] * (depth - len(row.names)))]
        writer.writerow(
            [
                _neutralise(row.sku),
                row.mode,
                *(_neutralise(name) for name in padded),
                "" if row.year_from is None else row.year_from,
                "" if row.year_to is None else row.year_to,
                1 if row.is_exclusion else 0,
            ]
        )
    return out.getvalue()


__all__ = [
    "ADD",
    "DEFAULT_LOAD_MODE",
    "LOAD_MODES",
    "REPLACE",
    "CsvRow",
    "ParsedCsv",
    "header_errors",
    "header_for",
    "load_mode_error",
    "parse_csv",
    "render_csv",
]
