"""SHP.11 + SHP.14: the Merchant export never publishes a price below checkout in a special area.

A surcharged area is an entry of its own at the surcharged net price; an area the method does not
offer (quote-only, unavailable, blocked) is listed as not deliverable; what Merchant cannot show
faithfully (a province-only area, an unbounded per-kg surcharge, overlapping areas) is skipped
for that country with the reason. Each case is also compared with `quote_shipping` (checkout).
"""

from decimal import Decimal

from apps.shipping import engine
from apps.shipping.engine import (
    AreaTreatment,
    BandSnap,
    Destination,
    MethodSnap,
    PackageLine,
    ShippingConfigSnap,
    SpecialAreaSnap,
    VendorPackage,
    ZoneSnap,
    merchant_shipping,
)

D = Decimal
BANDS = (BandSnap(D("0"), D("5"), D("10.00")), BandSnap(D("5"), D("20"), D("15.00")))
ISLAND = SpecialAreaSnap("isl", engine.ISLAND, frozenset({"IT"}), ("07*", "08*"), ("SS",))
LAGOON = SpecialAreaSnap("lag", engine.REMOTE, frozenset({"IT"}), ("30121", "30122"))
BY_PROVINCE = SpecialAreaSnap("prov", engine.ISLAND, frozenset({"IT"}), (), ("NU",))
OVERLAP = SpecialAreaSnap("ovl", engine.REMOTE, frozenset({"IT"}), ("08100..08199",))
FIXED = AreaTreatment(engine.SURCHARGE, engine.FIXED, D("7.00"), extra_days=2)
PERCENT = AreaTreatment(engine.SURCHARGE, engine.PERCENT, D("10"))
PER_KG = AreaTreatment(engine.SURCHARGE, engine.PER_KG, D("0.50"))
QUOTE_ONLY = AreaTreatment(engine.QUOTE_ONLY)
UNAVAILABLE = AreaTreatment(engine.UNAVAILABLE)
BLOCKED = AreaTreatment(engine.BLOCKED)


def method(treatments: dict[str, AreaTreatment], *, bands: tuple[BandSnap, ...] = BANDS, **zone):  # type: ignore[no-untyped-def]
    values = {"code": "z", "priority": 10, "countries": frozenset({"IT"})}
    values.update(zone)
    return MethodSnap(
        key="std",
        name="Standard",
        vendor_id=7,
        zone=ZoneSnap(**values),  # type: ignore[arg-type]
        carrier_code="main",
        bands=bands,
        min_delivery_days=2,
        max_delivery_days=5,
        free_shipping_threshold=D("100.00"),
        treatments=treatments,
    )


def export(m: MethodSnap, *areas: SpecialAreaSnap) -> engine.MerchantExport:
    return merchant_shipping([m], currency="EUR", ship_from="IT", areas=areas)


def checkout_net(m: MethodSnap, areas: tuple[SpecialAreaSnap, ...], postcode: str, kg: str) -> D:
    """The net shipping checkout charges for a package of `kg` goods worth 10.00 to `postcode`."""
    cfg = ShippingConfigSnap(methods=(m,), areas=areas)
    package = VendorPackage(7, (PackageLine(D(kg), 1, D("10.00")),))
    outcome = engine.quote_shipping(package, Destination("IT", postcode), cfg)
    assert isinstance(outcome, engine.Rates)
    return outcome.rates[0].net


def test_a_fixed_surcharge_area_is_an_entry_of_its_own_at_the_surcharged_price() -> None:
    m = method({"isl": FIXED})
    result = export(m, ISLAND)
    country = [e for e in result.entries if not e.area_code]
    island = [e for e in result.entries if e.area_code == "isl"]
    assert [e.price_net for e in country] == [D("10.00"), D("15.00")]
    assert [(e.price_net, e.postal_codes) for e in island] == [
        (D("17.00"), ("07*", "08*")),
        (D("22.00"), ("07*", "08*")),
    ]
    assert island[0].min_transit_days == 4
    assert island[0].max_transit_days == 7
    assert island[0].free_above_net is None  # checkout still charges the surcharge when free
    assert country[0].free_above_net == D("100.00")
    assert island[0].patterns == tuple(ISLAND.parsed_patterns)
    assert checkout_net(m, (ISLAND,), "07100", "1") == D("17.00")
    assert checkout_net(m, (ISLAND,), "07100", "10") == D("22.00")


def test_a_percent_surcharge_follows_the_band_cost() -> None:
    result = export(method({"isl": PERCENT}), ISLAND)
    assert [e.price_net for e in result.entries if e.area_code] == [D("11.00"), D("16.50")]


def test_a_per_kg_surcharge_is_priced_at_the_top_of_the_band_never_below_a_package() -> None:
    m = method({"isl": PER_KG})
    entries = [e for e in export(m, ISLAND).entries if e.area_code]
    assert [e.price_net for e in entries] == [D("12.50"), D("25.00")]  # 10+0.5*5, 15+0.5*20
    for kg, entry in (("5", entries[0]), ("20", entries[1]), ("3", entries[0]), ("12", entries[1])):
        assert checkout_net(m, (ISLAND,), "07100", kg) <= entry.price_net


def test_a_per_kg_surcharge_over_an_unbounded_band_is_skipped_for_the_country() -> None:
    open_band = (BandSnap(D("0"), None, D("10.00")),)
    result = export(method({"isl": PER_KG}, bands=open_band), ISLAND)
    assert result.entries == ()
    assert [(s.reason, s.country) for s in result.skipped] == [(engine.SKIP_AREA_UNBOUNDED, "IT")]


def test_a_quote_only_area_is_listed_as_not_deliverable() -> None:
    m = method({"isl": QUOTE_ONLY})
    result = export(m, ISLAND)
    assert {e.not_deliverable_postal_codes for e in result.entries} == {("07*", "08*")}
    assert all(not e.area_code and e.postal_codes == () for e in result.entries)
    cfg = ShippingConfigSnap(methods=(m,), areas=(ISLAND,))
    package = VendorPackage(7, (PackageLine(D("1"), 1, D("10.00")),))
    assert isinstance(
        engine.quote_shipping(package, Destination("IT", "07100"), cfg), engine.NeedsQuote
    )


def test_an_unavailable_and_a_blocked_area_are_not_deliverable_too() -> None:
    for treatment in (UNAVAILABLE, BLOCKED):
        result = export(method({"isl": treatment, "lag": FIXED}), ISLAND, LAGOON)
        country = [e for e in result.entries if not e.area_code]
        assert {e.not_deliverable_postal_codes for e in country} == {("07*", "08*")}
        assert {e.area_code for e in result.entries} == {"", "lag"}  # the lagoon stays priced


def test_a_zone_wholly_inside_a_refused_area_is_not_exported() -> None:
    m = method({"isl": QUOTE_ONLY}, postcode_patterns=("07100", "07200"))
    result = export(m, ISLAND)
    assert result.entries == ()
    assert [(s.reason, s.country) for s in result.skipped] == [(engine.SKIP_AREA_NOT_OFFERED, "IT")]


def test_a_zone_wholly_inside_a_surcharged_area_is_priced_with_the_surcharge() -> None:
    m = method({"isl": FIXED}, postcode_patterns=("07100", "07200"))
    entries = export(m, ISLAND).entries
    assert [(e.price_net, e.postal_codes) for e in entries][:1] == [
        (D("17.00"), ("07100", "07200"))
    ]
    assert checkout_net(m, (ISLAND,), "07100", "1") == D("17.00")


def test_a_zone_partly_inside_a_surcharged_area_is_skipped() -> None:
    m = method({"isl": FIXED}, postcode_patterns=("07*", "10*"))
    result = export(m, ISLAND)
    assert result.entries == ()
    assert [(s.reason, s.country) for s in result.skipped] == [(engine.SKIP_AREA_OVERLAP, "IT")]


def test_a_zone_apart_from_the_surcharged_area_is_not_touched() -> None:
    m = method({"isl": FIXED}, postcode_patterns=("10*",))
    result = export(m, ISLAND)
    assert [(e.price_net, e.area_code) for e in result.entries] == [
        (D("10.00"), ""),
        (D("15.00"), ""),
    ]


def test_a_province_only_area_that_changes_the_price_is_skipped_never_published_low() -> None:
    for treatment in (FIXED, QUOTE_ONLY):
        result = export(method({"prov": treatment}), BY_PROVINCE)
        assert result.entries == ()
        assert [(s.reason, s.country) for s in result.skipped] == [
            (engine.SKIP_AREA_PROVINCE, "IT")
        ]


def test_an_area_without_a_treatment_or_at_the_normal_price_changes_nothing() -> None:
    plain = export(method({}), ISLAND, LAGOON, BY_PROVINCE)
    same = export(
        method({"isl": AreaTreatment(), "lag": AreaTreatment(engine.SURCHARGE, engine.FIXED)}),
        ISLAND,
        LAGOON,
    )
    assert [(e.price_net, e.area_code, e.not_deliverable_postal_codes) for e in plain.entries] == [
        (D("10.00"), "", ()),
        (D("15.00"), "", ()),
    ]
    assert [e.price_net for e in same.entries] == [D("10.00"), D("15.00")]


def test_priced_areas_that_overlap_are_skipped_for_the_country() -> None:
    result = export(method({"isl": FIXED, "ovl": PERCENT}), ISLAND, OVERLAP)
    assert result.entries == ()
    assert [(s.reason, s.country) for s in result.skipped] == [(engine.SKIP_AREA_OVERLAP, "IT")]


def test_areas_of_another_country_are_left_alone_and_order_does_not_matter() -> None:
    m = method({"isl": FIXED, "lag": FIXED}, countries=frozenset({"IT", "DE"}))
    first = export(m, ISLAND, LAGOON)
    assert first == export(m, LAGOON, ISLAND)
    assert {e.country for e in first.entries if e.area_code} == {"IT"}
    assert [e.area_code for e in first.entries if e.country == "IT"][-4:] == ["isl"] * 2 + [
        "lag"
    ] * 2


def test_the_skip_record_names_the_country() -> None:
    result = export(method({"isl": FIXED}, countries=frozenset({"IT"})), ISLAND)
    assert engine.SkippedMethod(7, "x", "r").country == ""
    assert result.skipped == ()
