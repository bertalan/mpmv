"""ORD.42: the province of an address never overrides its postcode.

The shipping price follows where the parcel goes. Where the platform has a postcode-to-province
table (Italy), a province code the postcode contradicts is never used to match a zone or a special
area. Zones and special areas follow one rule: the postcode, else an agreeing province.
"""

import pytest

from apps.shipping import engine, provinces
from apps.shipping.engine import Destination, SpecialAreaSnap, ZoneSnap

SARDINIA = SpecialAreaSnap(
    code="it-sardinia",
    kind=engine.ISLAND,
    countries=frozenset({"IT"}),
    postcode_patterns=("07*", "08*", "09*"),
    states=("SS", "NU", "OR", "CA", "SU"),
)
NUORO_ONLY = SpecialAreaSnap(
    code="prov-only", kind=engine.REMOTE, countries=frozenset({"IT"}), states=("NU",)
)


# --- The table


@pytest.mark.parametrize(
    ("postcode", "state", "contradicts"),
    [
        ("20100", "SS", True),  # Milan with the Sassari province: refused
        ("07100", "SS", False),  # Sassari
        ("07100", "MI", True),  # a Sardinian postcode with a mainland province
        ("07100", "ss", False),  # compared upper case
        ("07100", "IT-SS", False),  # ISO 3166-2 form
        ("07100", "IT-MI", True),
        ("20900", "MB", False),  # Monza: a province carved out of the prefix 20
        ("20121", "MI", False),
        ("26900", "LO", False),
        ("08020", "SS", False),  # Budoni / San Teodoro: Sardinian codes move between provinces
        ("09170", "OR", False),  # Oristano, prefix 09
        ("32047", "UD", False),  # Sappada moved from Belluno to Udine, kept its postcode
        ("32100", "UD", True),  # Belluno itself is not Udine
        ("33012", "UD", False),  # Sappada's new postcode
        ("12071", "SV", False),  # Massimino (SV) uses a Cuneo-area postcode
        ("18025", "CN", False),  # Briga Alta (CN) uses an Imperia-area postcode
        ("23806", "BG", False),  # Torre de' Busi moved from Lecco to Bergamo in 2018
        ("23806", "LC", False),
        ("12072", "SV", True),  # the exception is one postcode, not the prefix
        ("61016", "RN", False),  # Alta Valmarecchia: an old 610xx postcode of a town now in RN
        ("61016", "PU", False),
        ("61014", "RN", False),  # Montecopiolo (moved in 2021), old postcode
        ("47868", "RN", False),  # Montecopiolo, new postcode
        ("47868", "PU", True),  # prefix 47 never belongs to Pesaro e Urbino
        ("00100", "", False),  # no province: nothing to check
        ("00100", "Roma", False),  # not a province code: informative only
        ("0010", "SS", False),  # not an Italian postcode: the postcode rules elsewhere
        ("49100", "SS", False),  # a prefix no province uses: no data
    ],
)
def test_an_italian_province_code_is_checked_against_the_postcode(
    postcode: str, state: str, contradicts: bool
) -> None:
    assert provinces.contradicts("IT", postcode, state) is contradicts


def test_a_country_without_a_table_is_never_contradicted() -> None:
    assert provinces.provinces_for("DE", "10115") is None
    assert provinces.contradicts("DE", "10115", "SS") is False
    assert provinces.contradicts("ES", "07001", "M") is False


def test_every_province_in_the_table_is_a_known_code() -> None:
    # The table names only official codes, so a typo in it cannot refuse a real address.
    for allowed in (*provinces.IT_BY_PREFIX.values(), *provinces.IT_EXCEPTIONS.values()):
        assert allowed <= provinces.IT_PROVINCE_CODES


# --- Special areas


@pytest.mark.parametrize(
    ("dest", "expected"),
    [
        (Destination("IT", "20100", "SS"), None),  # Milan: never Sardinia by its province
        (Destination("IT", "07100", "SS"), engine.Specificity.POSTCODE),
        (Destination("IT", "07100", "MI"), engine.Specificity.POSTCODE),  # the postcode rules
        (Destination("IT", "", "SS"), engine.Specificity.PROVINCE),  # no postcode: province
        (Destination("IT", "7100", "SS"), engine.Specificity.PROVINCE),  # unchecked: province
    ],
)
def test_a_special_area_with_postcodes_follows_the_postcode(
    dest: Destination, expected: engine.Specificity | None
) -> None:
    assert engine.area_match(SARDINIA, dest) is expected


def test_a_province_only_area_matches_only_when_the_postcode_agrees() -> None:
    assert engine.area_match(NUORO_ONLY, Destination("IT", "08100", "NU")) is (
        engine.Specificity.PROVINCE
    )
    assert engine.area_match(NUORO_ONLY, Destination("IT", "20100", "NU")) is None


def test_a_country_without_a_table_keeps_matching_by_province() -> None:
    area = SpecialAreaSnap(
        code="es-x", kind=engine.REMOTE, countries=frozenset({"ES"}), states=("PM",)
    )
    assert engine.area_match(area, Destination("ES", "28001", "PM")) is (
        engine.Specificity.PROVINCE
    )


def test_a_postcode_list_of_another_country_does_not_hide_a_province_match() -> None:
    area = SpecialAreaSnap(
        code="mixed",
        kind=engine.REMOTE,
        countries=frozenset({"IT", "PT"}),
        postcode_patterns=("PT:9000..9999",),
        states=("IT:NU",),
    )
    assert engine.area_match(area, Destination("IT", "08100", "NU")) is (
        engine.Specificity.PROVINCE
    )


def test_the_special_area_never_comes_from_a_contradicting_province() -> None:
    milan = Destination("IT", "20100", "SS")
    assert engine.resolve_special_area((SARDINIA, NUORO_ONLY), milan) is None


# --- Zones


def test_a_zone_never_matches_by_a_contradicting_province() -> None:
    zone = ZoneSnap(code="it-islands", priority=0, countries=frozenset({"IT"}), states=("SS",))
    assert engine.zone_match(zone, Destination("IT", "07100", "SS")) is engine.Specificity.PROVINCE
    assert engine.zone_match(zone, Destination("IT", "20100", "SS")) is None
    assert engine.zone_match(zone, Destination("IT", "", "SS")) is engine.Specificity.PROVINCE


@pytest.mark.parametrize(
    "dest",
    [
        Destination("IT", "07100", "SS"),
        Destination("IT", "07100", "MI"),
        Destination("IT", "20100", "SS"),
        Destination("IT", "20100", ""),
        Destination("IT", "7100", "SS"),  # a lost leading zero: not checkable, the province decides
        Destination("IT", "49100", "SS"),  # unused prefix: not checkable
        Destination("IT", "", "SS"),
        Destination("IT", "", ""),
    ],
)
def test_zones_and_special_areas_follow_the_same_rule(dest: Destination) -> None:
    zone = ZoneSnap(
        code="sardinia",
        priority=0,
        countries=frozenset({"IT"}),
        postcode_patterns=SARDINIA.postcode_patterns,
        states=SARDINIA.states,
    )
    assert engine.zone_match(zone, dest) is engine.area_match(SARDINIA, dest)
