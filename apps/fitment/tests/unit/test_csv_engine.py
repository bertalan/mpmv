"""FIT.4: the pure CSV header and row rules, and the round trip (no database)."""

import pytest

from apps.fitment import csv_engine
from apps.fitment.csv_engine import CsvRow

pytestmark = pytest.mark.usefixtures("english_interface")

CODES = ["make", "model", "variant"]
HEADER = "sku;mode;make;model;variant;year_from;year_to;exclude"


def _parse(*lines: str, **kwargs: object) -> csv_engine.ParsedCsv:
    return csv_engine.parse_csv("\n".join([HEADER, *lines]) + "\n", CODES, **kwargs)  # type: ignore[arg-type]


def test_the_spec_example_parses() -> None:
    result = _parse(
        "A-100;specific;Make One;Model A;;2016;2021;0",
        "A-100;specific;Make One;Model A;Variant 2;;;1",
        "A-200;universal;;;;;;",
    )
    assert result.errors == []
    assert [row.content() for row in result.rows] == [
        ("A-100", "specific", ("Make One", "Model A"), 2016, 2021, False),
        ("A-100", "specific", ("Make One", "Model A", "Variant 2"), None, None, True),
        ("A-200", "universal", (), None, None, False),
    ]
    assert [row.line for row in result.rows] == [2, 3, 4]
    assert list(result.by_sku()) == ["A-100", "A-200"]


def test_the_header_comes_from_the_level_codes_and_the_column_order_is_free() -> None:
    assert csv_engine.header_for(CODES) == HEADER.split(";")
    assert csv_engine.header_errors(HEADER.split(";"), CODES) == []
    shuffled = ["mode", "sku", "variant", "model", "make"]
    assert csv_engine.header_errors(shuffled, CODES) == []


def test_a_bom_and_header_case_are_tolerated() -> None:
    text = "﻿SKU;Mode;MAKE;model;variant\nA;specific;M;;\n"
    result = csv_engine.parse_csv(text, CODES)
    assert result.errors == []
    assert result.rows[0].names == ("M",)


@pytest.mark.parametrize(
    ("header", "message"),
    [
        ("sku;make;model;variant", "'mode' is missing"),
        ("sku;mode;make;model", "'variant' is missing"),
        ("sku;mode;make;model;variant;colour", "unknown column 'colour'"),
        ("sku;mode;make;model;variant;sku", "'sku' appears more than once"),
    ],
)
def test_a_bad_header_refuses_the_file(header: str, message: str) -> None:
    result = csv_engine.parse_csv(f"{header}\nA;specific;M;;\n", CODES)
    assert result.rows == []
    assert any(message in error and error.startswith("Line 1:") for error in result.errors)


def test_an_empty_file_is_refused() -> None:
    assert csv_engine.parse_csv("", CODES).errors == ["The file is empty."]


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (";specific;M;;;;;0", "the sku is empty"),
        ("A;fits;M;;;;;0", "the mode 'fits' must be"),
        ("A;undeclared;;;;;;0", "the mode 'undeclared' must be"),
        ("A;specific;;;;;;0", "needs at least the first level"),
        ("A;specific;M;;V;;;0", "filled below an empty level"),
        ("A;universal;M;;;;;0", "universal row takes no node"),
        ("A;universal;;;;2020;;0", "universal row takes no node"),
        ("A;universal;;;;;;1", "cannot be an exclusion"),
        ("A;specific;M;;;20x0;;0", "year_from '20x0' is not a year"),
        ("A;specific;M;;;-5;;0", "year_from '-5' is not a year"),
        ("A;specific;M;;;2022;2020;0", "first year is after the last year"),
        ("A;specific;M;;;;;maybe", "exclude 'maybe' must be 0 or 1"),
        ("A;specific;M", "3 columns instead of 8"),
    ],
)
def test_a_bad_row_is_rejected_with_its_line_and_reason(line: str, message: str) -> None:
    result = _parse("B;specific;M;;;;;0", line)
    assert [row.sku for row in result.rows] == ["B"]
    assert result.rows_read == 2
    assert result.rows_rejected == 1
    assert len(result.errors) == 1
    assert result.errors[0].startswith("Line 3: ")
    assert message in result.errors[0]


def test_years_are_refused_when_the_scheme_has_no_year() -> None:
    result = _parse("A;specific;M;;;2020;;0", years_enabled=False)
    assert "does not use a year" in result.errors[0]
    assert _parse("A;specific;M;;;;;0", years_enabled=False).errors == []


def test_a_sku_cannot_be_universal_and_specific() -> None:
    result = _parse("A;universal;;;;;;", "a;specific;M;;;;;0")
    assert len(result.rows) == 1
    assert "already given as universal" in result.errors[0]


def test_blank_lines_are_skipped_and_the_row_limit_refuses_the_file() -> None:
    result = _parse("", "A;specific;M;;;;;0", ";;;;;;;", "B;specific;M;;;;;0")
    assert result.rows_read == 2
    over = _parse("A;specific;M;;;;;0", "B;specific;M;;;;;0", max_rows=1)
    assert over.rows == []
    assert over.errors == ["The file has more than 1 rows."]


def test_names_are_trimmed_and_the_boolean_words_are_read() -> None:
    result = _parse("  A  1 ;specific;  Make   One ;;;;;true")
    assert result.rows[0].sku == "A 1"
    assert result.rows[0].names == ("Make One",)
    assert result.rows[0].is_exclusion is True


def test_load_modes_and_file_size() -> None:
    assert csv_engine.DEFAULT_LOAD_MODE == csv_engine.REPLACE
    assert csv_engine.load_mode_error("replace") is None
    assert csv_engine.load_mode_error("add") is None
    assert "Unknown load mode 'merge'" in (csv_engine.load_mode_error("merge") or "")
    assert csv_engine.file_size_error(csv_engine.MAX_BYTES) is None
    assert csv_engine.file_size_error(csv_engine.MAX_BYTES + 1) is not None


def test_render_then_parse_gives_the_same_rows() -> None:
    rows = [
        CsvRow(0, "A-100", "specific", ("Make; One", 'Model "A"'), 2016, 2021),
        CsvRow(0, "A-100", "specific", ("Make; One", 'Model "A"', "Var 2"), None, 2020, True),
        CsvRow(0, "A-100", "specific", ("Make One",), 2019),
        CsvRow(0, "A-200", "universal"),
    ]
    text = csv_engine.render_csv(rows, CODES)
    assert text.splitlines()[0] == HEADER
    again = csv_engine.parse_csv(text, CODES)
    assert again.errors == []
    assert [row.content() for row in again.rows] == [row.content() for row in rows]
    assert csv_engine.render_csv(again.rows, CODES) == text


def test_render_refuses_a_row_it_cannot_write() -> None:
    with pytest.raises(ValueError, match="cannot be written"):
        csv_engine.render_csv([CsvRow(0, "A", "undeclared")], CODES)
    with pytest.raises(ValueError, match="cannot be written"):
        csv_engine.render_csv([CsvRow(0, "A", "specific", ("a", "b", "c", "d"))], CODES)


def _round_trip(sku: str, names: tuple[str, ...]) -> tuple[str, csv_engine.CsvRow]:
    text = csv_engine.render_csv([CsvRow(0, sku, "specific", names)], CODES)
    parsed = csv_engine.parse_csv(text, CODES)
    assert parsed.errors == []
    return text, parsed.rows[0]


@pytest.mark.parametrize("lead", ["=", "+", "-", "@"])
def test_formula_leading_cells_are_neutralised_and_restored(lead: str) -> None:
    sku = f"{lead}SUM(A1)"
    name = f"{lead}cmd|' /C calc'!A0"
    text, row = _round_trip(sku, (name, f"{lead}Model"))
    body = text.splitlines()[1].split(";")
    assert body[0] == "'" + sku
    assert body[2] == "'" + name
    assert body[3] == "'" + f"{lead}Model"
    assert row.sku == sku
    assert row.names == (name, f"{lead}Model")


def test_a_negative_number_like_value_round_trips() -> None:
    text, row = _round_trip("-5", ("-1.5", "+3"))
    assert text.splitlines()[1].startswith("'-5;specific;'-1.5;'+3;")
    assert row.sku == "-5"
    assert row.names == ("-1.5", "+3")


def test_a_value_starting_with_a_quote_round_trips_without_colliding() -> None:
    _, row = _round_trip("'=x", ("'Make", "'"))
    assert row.sku == "'=x"
    assert row.names == ("'Make", "'")
    plain = csv_engine.render_csv([CsvRow(0, "'a", "specific", ("M",))], CODES)
    neutral = csv_engine.render_csv([CsvRow(0, "=a", "specific", ("M",))], CODES)
    assert plain.splitlines()[1].split(";")[0] == "''a"
    assert neutral.splitlines()[1].split(";")[0] == "'=a"


def test_plain_cells_are_left_alone() -> None:
    text, row = _round_trip("A-100", ("Make One",))
    assert text.splitlines()[1].startswith("A-100;specific;Make One;")
    assert row.sku == "A-100"


@pytest.mark.parametrize("lead", ["\t", "\r"])
def test_tab_and_carriage_return_leading_cells_are_neutralised(lead: str) -> None:
    import csv
    import io

    text = csv_engine.render_csv([CsvRow(0, f"{lead}x", "specific", (f"{lead}Make",))], CODES)
    cells = next(iter(list(csv.reader(io.StringIO(text), delimiter=";"))[1:]))
    assert cells[0] == "'" + f"{lead}x"
    assert cells[2] == "'" + f"{lead}Make"


def test_level_codes_are_casefolded_like_the_header_cells() -> None:
    codes = ["Make", "MODEL", "Variant"]
    assert csv_engine.header_errors(HEADER.split(";"), codes) == []
    result = csv_engine.parse_csv(HEADER + "\nA;specific;M;N;;;;\n", codes)
    assert result.errors == []
    assert result.rows[0].names == ("M", "N")
