"""TAX.14: the vendor's territory in `TaxContext` (D-26.3, CMP.28). Pure engine, no ORM.

A vendor established in a territory with rates of its own (Madeira) sells at those rates
wherever the vendor-country rate applies (at home, `domestic_only`, D-26.1). Territories outside
the VAT area, `special` ones and codes the table does not know stay blocking (fail closed).
"""

import dataclasses
from decimal import Decimal
from typing import Any

import pytest

from apps.tax import engine
from apps.tax.tests.unit.test_goods_tax import DOMESTIC, FLAT, OSS, b2b, ctx

D = Decimal

MADEIRA = "PT-MA"
RATES = engine.RateTable(
    {
        ("IT", engine.STANDARD): D("22"),
        ("IT", engine.REDUCED): D("10"),
        ("PT", engine.STANDARD): D("23"),
        ("PT", engine.REDUCED): D("13"),
        (MADEIRA, engine.STANDARD): D("21"),  # a test value, distinct from every other rate
        ("PT-AZ", engine.STANDARD): D("16"),
        ("XI", engine.STANDARD): D("20"),
    }
)
TERRITORIES = (
    engine.territory_rule(MADEIRA, "PT", engine.OWN_RATES, ["9000..9499"]),
    engine.territory_rule("PT-AZ", "PT", engine.OWN_RATES, ["9500..9999"]),
    engine.territory_rule("ES-CN", "ES", engine.OUTSIDE_VAT_AREA, ["35*", "38*"]),
    engine.territory_rule("ES-X", "ES", engine.SPECIAL, ["07*"]),
)


def madeira(*, vendor_territory: str | None = MADEIRA, **kwargs: Any) -> engine.TaxContext:
    return dataclasses.replace(
        ctx(vendor="PT", rates=RATES, **kwargs),
        territories=TERRITORIES,
        vendor_territory=vendor_territory,
    )


def italian(**kwargs: Any) -> engine.TaxContext:
    """An Italian mainland vendor delivering to a Portuguese address."""
    return dataclasses.replace(
        ctx(vendor="IT", destination="PT", rates=RATES, **kwargs), territories=TERRITORIES
    )


def decide(c: engine.TaxContext, category: str = engine.STANDARD) -> engine.TaxDecision:
    return engine.resolve_goods_tax(c, category)


def test_the_context_has_no_vendor_territory_by_default() -> None:
    assert ctx().vendor_territory is None


# Done when: a vendor established in Madeira selling to mainland Portugal gets its own rates
@pytest.mark.parametrize("profile", [OSS, DOMESTIC])
def test_a_madeira_vendor_selling_to_mainland_portugal_charges_the_madeira_rate(
    profile: engine.VendorTaxProfileSnapshot,
) -> None:
    d = decide(madeira(destination="PT", postcode="1000-001", profile=profile))
    assert (d.rate, d.reason, d.country_of_taxation) == (
        D("21"),
        "domestic_vendor_country",
        "PT",
    )


def test_a_madeira_vendor_selling_in_madeira_charges_the_madeira_rate() -> None:
    d = decide(madeira(destination="PT", postcode="9050-100"))
    assert (d.rate, d.reason) == (D("21"), "domestic_vendor_country")


def test_a_madeira_vendor_selling_to_the_azores_charges_its_own_rate() -> None:
    """The vendor's territory wins over the delivery territory inside its own country."""
    d = decide(madeira(destination="PT", postcode="9500-101"))
    assert (d.rate, d.reason) == (D("21"), "domestic_vendor_country")


# Owner decision 8 Dec 2026: a domestic Portuguese supply with transport is taxed at the rate of
# the place where the goods are when transport starts (art. 32), symmetric to the cases above.
@pytest.mark.parametrize("profile", [OSS, DOMESTIC])
@pytest.mark.parametrize("postcode", ["9050-100", "9500-101"])  # Madeira, the Azores
def test_a_mainland_vendor_selling_into_an_own_rates_territory_charges_the_mainland_rate(
    profile: engine.VendorTaxProfileSnapshot, postcode: str
) -> None:
    d = decide(madeira(vendor_territory=None, destination="PT", postcode=postcode, profile=profile))
    assert (d.rate, d.reason, d.country_of_taxation) == (
        D("23"),
        "domestic_vendor_country",
        "PT",
    )


# Done when: ... and to Italy
def test_a_madeira_oss_vendor_selling_to_an_italian_consumer_charges_the_italian_rate() -> None:
    d = decide(madeira(destination="IT"))
    assert (d.rate, d.reason, d.country_of_taxation) == (D("22"), "standard_destination", "IT")


def test_a_madeira_domestic_only_vendor_selling_to_italy_charges_the_madeira_rate() -> None:
    d = decide(madeira(destination="IT", profile=DOMESTIC))
    assert (d.rate, d.reason, d.country_of_taxation) == (
        D("21"),
        "domestic_vendor_country",
        "PT",
    )


# Advisor answer (8 Dec 2026): a vendor under the EUR 10,000 threshold stays taxable in the Member
# State of departure (art. 59c Directive 2006/112/EC), at the rate of the place where the goods
# leave (art. 32); above it (OSS) the destination's rate applies.
def test_an_italian_domestic_only_vendor_to_a_madeira_consumer_charges_italian_vat() -> None:
    d = decide(italian(postcode="9050-100", profile=DOMESTIC))
    assert (d.rate, d.reason, d.country_of_taxation) == (
        D("22"),
        "domestic_vendor_country",
        "IT",
    )


def test_an_italian_domestic_only_vendor_to_an_azores_consumer_charges_italian_vat() -> None:
    d = decide(italian(postcode="9500-101", profile=DOMESTIC))
    assert (d.rate, d.reason, d.country_of_taxation) == (
        D("22"),
        "domestic_vendor_country",
        "IT",
    )


def test_an_italian_oss_vendor_selling_to_a_madeira_consumer_charges_the_madeira_rate() -> None:
    """Destination principle, declared through the OSS under Portugal."""
    d = decide(italian(postcode="9050-100", profile=OSS))
    assert (d.rate, d.reason, d.country_of_taxation) == (
        D("21"),
        "standard_destination",
        "PT",
    )


def test_a_madeira_vendor_selling_to_an_italian_business_is_reverse_charge() -> None:
    d = decide(madeira(destination="IT", customer=b2b("IT")))
    assert (d.rate, d.reason, d.nature_code) == (D("0"), "reverse_charge", "N3.2")


def test_d26_a_portuguese_number_delivered_to_italy_pays_the_madeira_rate() -> None:
    d = decide(madeira(destination="IT", customer=b2b("PT")))
    assert (d.rate, d.reason, d.country_of_taxation) == (
        D("21"),
        "domestic_vendor_country",
        "PT",
    )


def test_a_madeira_domestic_only_vendor_selling_to_northern_ireland_charges_its_own_rate() -> None:
    d = decide(madeira(destination="GB", postcode="BT1 1AA", profile=DOMESTIC))
    assert (d.rate, d.reason) == (D("21"), "domestic_vendor_country")


def test_a_madeira_vendor_selling_outside_the_eu_is_an_export() -> None:
    assert decide(madeira(destination="US")).reason == "export"


def test_a_madeira_vendor_selling_to_the_canary_islands_is_outside_the_vat_territory() -> None:
    d = decide(madeira(destination="ES", postcode="35001"))
    assert (d.rate, d.reason) == (D("0"), "outside_vat_territory")


def test_an_exempt_madeira_vendor_is_still_exempt() -> None:
    d = decide(madeira(destination="PT", postcode="1000-001", profile=FLAT))
    assert (d.rate, d.reason) == (D("0"), "flat_rate_vendor")


def test_t6_a_missing_madeira_rate_blocks_and_never_falls_back_to_the_mainland_rate() -> None:
    with pytest.raises(engine.MissingTaxRate, match=MADEIRA):
        decide(madeira(destination="PT", postcode="1000-001"), engine.REDUCED)


def test_a_mainland_portuguese_vendor_keeps_the_country_rate() -> None:
    d = decide(madeira(destination="PT", postcode="1000-001", vendor_territory=None))
    assert d.rate == D("23")


# Fail closed: what TAX.14 does not support still blocks the sale (CMP.28 gates these vendors)
@pytest.mark.parametrize(
    ("vendor", "code"),
    [("ES", "ES-CN"), ("ES", "ES-X"), ("PT", "PT-XX"), ("IT", MADEIRA)],
    ids=["outside-vat-area", "special", "unknown-code", "another-countrys-territory"],
)
def test_an_unsupported_vendor_territory_blocks_the_sale(vendor: str, code: str) -> None:
    c = dataclasses.replace(
        ctx(vendor=vendor, destination="IT", rates=RATES),
        territories=TERRITORIES,
        vendor_territory=code,
    )
    with pytest.raises(engine.UnresolvedTerritory, match=code):
        decide(c)


def test_the_vendor_territory_is_a_code_of_the_territory_table() -> None:
    """The service reads it from the vendor's registered office against the territory table."""
    assert engine.vendor_territory("PT", "9050-100", TERRITORIES) == MADEIRA
    assert engine.vendor_territory("PT", "1000-001", TERRITORIES) is None
    assert engine.vendor_territory("PT", "", TERRITORIES) is None
    assert engine.vendor_territory("PT", "9050-100", ()) is None


def test_the_consumer_context_carries_the_vendor_territory() -> None:
    c = engine.consumer_context(
        "PT",
        OSS,
        destination_country="PT",
        destination_postcode="1000-001",
        rates=RATES,
        on=ctx().on,
        platform_country="IT",
        territories=TERRITORIES,
        vendor_territory=MADEIRA,
    )
    assert c.vendor_territory == MADEIRA
    assert decide(c).rate == D("21")
