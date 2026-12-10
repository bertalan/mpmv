"""CMP.15: pure rules of the Swiss small-consignment counter (article 20a of the Swiss VAT act)."""

import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.compliance import engine

D = Decimal
ZONE = ZoneInfo("Europe/Rome")
RATES = engine.SwissRates(eur_chf=D("0.9400"), import_vat_percent=D("8.1"))


def test_the_spec_defaults() -> None:
    assert {"CH", "LI"} == engine.SWISS_COUNTRIES
    assert D("5.00") == engine.SMALL_CONSIGNMENT_TAX_LIMIT_CHF
    assert D("100000.00") == engine.DEEMED_SUPPLIER_THRESHOLD_CHF
    assert engine.DEFAULT_ALERT_LEVELS == (70, 90)
    assert RATES.tax_limit_chf == D("5.00")


@pytest.mark.parametrize(
    ("eur", "rate", "chf"),
    [
        (D("100.00"), D("0.9400"), D("94.00")),
        (D("10.005"), D("1"), D("10.01")),  # half up, never banker's rounding
        (D("65.69"), D("0.9400"), D("61.75")),  # 61.7486 rounds up
        (D("0"), D("0.9400"), D("0.00")),
    ],
)
def test_eur_amounts_convert_to_chf_at_the_published_rate(eur: D, rate: D, chf: D) -> None:
    assert engine.to_chf(eur, rate) == chf


@pytest.mark.parametrize(
    ("value_eur", "value_chf", "tax_chf", "small"),
    [
        (D("50.00"), D("47.00"), D("3.81"), True),
        (D("65.66"), D("61.72"), D("5.00"), True),  # 5.00 is still "CHF 5 or less"
        (D("65.80"), D("61.85"), D("5.01"), False),
        (D("500.00"), D("470.00"), D("38.07"), False),
    ],
)
def test_a_consignment_is_small_when_its_import_tax_is_chf_5_or_less(
    value_eur: D, value_chf: D, tax_chf: D, small: bool
) -> None:
    assessed = engine.assess_swiss_consignment(value_eur, RATES)
    assert (assessed.value_chf, assessed.import_tax_chf, assessed.small) == (
        value_chf,
        tax_chf,
        small,
    )


def test_the_tax_limit_is_data() -> None:
    strict = engine.SwissRates(eur_chf=D("1"), import_vat_percent=D("8.1"), tax_limit_chf=D("1"))
    assert not engine.assess_swiss_consignment(D("20.00"), strict).small


@pytest.mark.parametrize(
    ("moment", "year"),
    [
        (dt.datetime(2026, 12, 31, 22, 59, tzinfo=dt.UTC), 2026),  # 23:59 in Rome
        (dt.datetime(2026, 12, 31, 23, 0, tzinfo=dt.UTC), 2027),  # midnight in Rome
        (dt.datetime(2027, 6, 30, 12, 0, tzinfo=dt.UTC), 2027),
    ],
)
def test_the_counter_year_restarts_on_1_january_in_the_business_zone(
    moment: dt.datetime, year: int
) -> None:
    assert engine.swiss_counter_year(moment, ZONE) == year


def test_the_year_bounds_are_local_midnights() -> None:
    start, end = engine.swiss_year_bounds(2027, ZONE)
    assert start == dt.datetime(2026, 12, 31, 23, 0, tzinfo=dt.UTC)
    assert end == dt.datetime(2027, 12, 31, 23, 0, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    ("total", "reached"),
    [
        (D("0.00"), ()),
        (D("69999.99"), ()),
        (D("70000.00"), (70,)),
        (D("89999.99"), (70,)),
        (D("90000.00"), (70, 90)),
        (D("150000.00"), (70, 90)),
    ],
)
def test_levels_reached_are_shares_of_the_threshold(total: D, reached: tuple[int, ...]) -> None:
    assert engine.swiss_levels_reached(total, D("100000.00"), (90, 70)) == reached


@pytest.mark.parametrize(
    ("total", "sent", "due"),
    [
        (D("75000.00"), (), (70,)),
        (D("75000.00"), (70,), ()),  # once per level and year
        (D("95000.00"), (70,), (90,)),
        (D("95000.00"), (), (70, 90)),  # a jump past both levels sends both
        (D("95000.00"), (70, 90), ()),
    ],
)
def test_alerts_are_due_once_per_level(
    total: D, sent: tuple[int, ...], due: tuple[int, ...]
) -> None:
    assert engine.swiss_alerts_due(total, D("100000.00"), (70, 90), sent) == due


@pytest.mark.parametrize(
    ("levels", "problem"),
    [
        ((70, 90), None),
        ((50,), None),
        ((), "at least one"),
        ((0, 90), "between 1 and 100"),
        ((70, 101), "between 1 and 100"),
        ((70, 70), "twice"),
    ],
)
def test_alert_levels_are_checked(levels: tuple[int, ...], problem: str | None) -> None:
    found = engine.swiss_alert_level_problem(levels)
    assert (found is None) if problem is None else (problem in (found or ""))


def test_the_tally_counts_only_small_consignments() -> None:
    assessed = [
        engine.assess_swiss_consignment(D("50.00"), RATES),
        engine.assess_swiss_consignment(D("500.00"), RATES),
        engine.assess_swiss_consignment(D("60.00"), RATES),
    ]
    counter = engine.swiss_tally(2027, assessed, threshold_chf=D("100000.00"))
    assert counter.year == 2027
    assert counter.consignments == 3
    assert counter.small_consignments == 2
    assert counter.total_chf == D("47.00") + D("56.40")
    assert counter.share_percent == D("0.10")
