"""FIT.4: the CSV engine's messages are translated in the active language, placeholders filled."""

import pytest
from django.utils import translation

from apps.fitment import csv_engine

CODES = ["make", "model", "variant"]
HEADER = "sku;mode;make;model;variant;year_from;year_to;exclude"


def _errors(text: str) -> list[str]:
    return csv_engine.parse_csv(text, CODES).errors


def test_a_row_error_is_italian_with_its_line_and_value() -> None:
    with translation.override("it"):
        errors = _errors(f"{HEADER}\nB;specific;M;;;;;0\nA;fits;M;;;;;0\n")
    assert len(errors) == 1
    assert errors[0].startswith("Riga 3: ")
    assert "'fits'" in errors[0]
    assert "%(" not in errors[0]
    assert "Line" not in errors[0]


@pytest.mark.parametrize("language", ["it", "de", "fr", "es"])
def test_every_message_kind_differs_from_english_and_fills_every_placeholder(
    language: str,
) -> None:
    with translation.override("en"):
        english = [
            csv_engine.load_mode_error("merge"),
            csv_engine.file_size_error(csv_engine.MAX_BYTES + 1),
            *_errors("sku;mode;make;model;variant;make;colour\nA;specific;M;;;;\n"),
            *_errors(""),
            *_errors(f"{HEADER}\nA;specific;M\nA;specific;M;;;2022;2020;0\nA;universal;;;;;;0\n"),
            *csv_engine.parse_csv(f"{HEADER}\nA;specific;M;;;;;0\n", CODES, max_rows=0).errors,
        ]
    with translation.override(language):
        translated = [
            csv_engine.load_mode_error("merge"),
            csv_engine.file_size_error(csv_engine.MAX_BYTES + 1),
            *_errors("sku;mode;make;model;variant;make;colour\nA;specific;M;;;;\n"),
            *_errors(""),
            *_errors(f"{HEADER}\nA;specific;M\nA;specific;M;;;2022;2020;0\nA;universal;;;;;;0\n"),
            *csv_engine.parse_csv(f"{HEADER}\nA;specific;M;;;;;0\n", CODES, max_rows=0).errors,
        ]
    assert len(english) == len(translated) >= 8
    for plain, text in zip(english, translated, strict=True):
        assert plain
        assert text
        assert text != plain
        assert "%(" not in (text or "")


def test_the_size_message_shows_the_limit_in_italian() -> None:
    with translation.override("it"):
        message = csv_engine.file_size_error(csv_engine.MAX_BYTES + 1) or ""
    assert f"{csv_engine.MAX_BYTES // (1024 * 1024)} MiB" in message
    assert "file" in message.lower()
    assert "over" not in message
