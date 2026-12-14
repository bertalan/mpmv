"""SHP.11 + SHP.14: the Merchant export never publishes a price below checkout in a special area.

A surcharged area is an entry of its own at the surcharged net price; an area the method does not
offer (quote-only, unavailable, blocked) is listed as not deliverable; what Merchant cannot show
faithfully (a province-only area, overlapping areas) is skipped
for that country with the reason. Each case is also compared with `quote_shipping` (checkout).
"""

from dataclasses import replace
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


WEIGHTS = {7: (D("2"), D("12"))}  # a product in each band


def export(m: MethodSnap, *areas: SpecialAreaSnap) -> engine.MerchantExport:
    return merchant_shipping([m], currency="EUR", ship_from="IT", areas=areas, weights=WEIGHTS)


def checkout_net(
    m: MethodSnap,
    areas: tuple[SpecialAreaSnap, ...],
    postcode: str,
    kg: str,
    goods: str = "10.00",
) -> D:
    """The net shipping checkout charges for `kg` of goods worth `goods` gross to `postcode`."""
    cfg = ShippingConfigSnap(methods=(m,), areas=areas)
    gross = D(goods)
    net = (gross / D("1.22")).quantize(D("0.01"))
    package = VendorPackage(7, (PackageLine(D(kg), 1, net, gross),))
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
    assert island[0].free_above is None  # checkout still charges the surcharge when free
    assert country[0].free_above == D("100.00")
    assert island[0].patterns == tuple(ISLAND.parsed_patterns)
    assert checkout_net(m, (ISLAND,), "07100", "1") == D("17.00")
    assert checkout_net(m, (ISLAND,), "07100", "10") == D("22.00")


def test_a_percent_surcharge_follows_the_band_cost() -> None:
    result = export(method({"isl": PERCENT}), ISLAND)
    assert [e.price_net for e in result.entries if e.area_code] == [D("11.00"), D("16.50")]


def test_a_per_kg_surcharge_is_priced_at_the_product_weight_like_checkout() -> None:
    m = method({"isl": PER_KG})
    entries = [e for e in export(m, ISLAND).entries if e.area_code]
    assert [e.price_net for e in entries] == [D("11.00"), D("21.00")]  # 10+0.5*2, 15+0.5*12
    for kg, entry in (("2", entries[0]), ("12", entries[1])):
        assert checkout_net(m, (ISLAND,), "07100", kg) == entry.price_net


def test_a_per_kg_surcharge_over_an_unbounded_band_is_priced_at_the_weight() -> None:
    open_band = (BandSnap(D("0"), None, D("10.00")),)
    m = method({"isl": PER_KG}, bands=open_band)
    result = export(m, ISLAND)
    assert result.skipped == ()
    assert [e.price_net for e in result.entries if e.area_code] == [D("11.00"), D("16.00")]
    assert checkout_net(m, (ISLAND,), "07100", "12") == D("16.00")


def test_a_quote_only_area_is_listed_as_not_deliverable() -> None:
    m = method({"isl": QUOTE_ONLY})
    result = export(m, ISLAND)
    assert {e.not_deliverable_postal_codes for e in result.entries} == {("07*", "08*")}
    assert all(not e.area_code and e.postal_codes == () for e in result.entries)
    cfg = ShippingConfigSnap(methods=(m,), areas=(ISLAND,))
    package = VendorPackage(7, (PackageLine(D("1"), 1, D("10.00"), D("12.20")),))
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


def quote_outcome(m: MethodSnap, areas: tuple[SpecialAreaSnap, ...], postcode: str) -> object:
    cfg = ShippingConfigSnap(methods=(m,), areas=areas)
    package = VendorPackage(7, (PackageLine(D("1"), 1, D("10.00"), D("12.20")),))
    return engine.quote_shipping(package, Destination("IT", postcode), cfg)


def test_an_area_without_a_treatment_is_not_deliverable_like_the_default_quote() -> None:
    m = method({})
    result = export(m, ISLAND, LAGOON)
    assert {e.not_deliverable_postal_codes for e in result.entries} == {
        ("07*", "08*", "30121", "30122")
    }
    assert [e.price_net for e in result.entries] == [D("10.00"), D("15.00")]
    for postcode in ("07100", "30121"):  # checkout asks for a quote, it does not price it
        assert isinstance(quote_outcome(m, (ISLAND, LAGOON), postcode), engine.IndicativeRates)


def test_an_explicit_indicative_treatment_is_not_a_price() -> None:
    m = method({"isl": AreaTreatment(engine.INDICATIVE, engine.FIXED, D("5.00"))})
    result = export(m, ISLAND)
    assert {e.not_deliverable_postal_codes for e in result.entries} == {("07*", "08*")}
    assert {e.area_code for e in result.entries} == {""}
    assert isinstance(quote_outcome(m, (ISLAND,), "07100"), engine.IndicativeRates)


def test_a_zone_inside_an_area_without_a_treatment_stays_at_the_normal_price() -> None:
    m = method({}, postcode_patterns=("07100", "07200"))
    result = export(m, ISLAND)
    assert [(e.price_net, e.not_deliverable_postal_codes) for e in result.entries] == [
        (D("10.00"), ()),
        (D("15.00"), ()),
    ]
    assert checkout_net(m, (ISLAND,), "07100", "1") == D("10.00")


def test_a_zone_pattern_inside_an_untreated_area_is_priced_beside_a_pattern_apart() -> None:
    m = method({}, postcode_patterns=("07*", "20*"))
    result = export(m, ISLAND)
    assert all(e.not_deliverable_postal_codes == () for e in result.entries)
    assert checkout_net(m, (ISLAND,), "07100", "1") == D("10.00")


def test_a_zone_pattern_overlapping_an_untreated_area_stays_not_deliverable() -> None:
    m = method({}, postcode_patterns=("07*", "0*"))
    result = export(m, ISLAND)
    assert result.entries
    assert all(e.not_deliverable_postal_codes for e in result.entries)


def test_a_zone_inside_an_extra_vat_area_without_a_treatment_is_not_exported() -> None:
    campione = SpecialAreaSnap("cam", engine.EXTRA_VAT, frozenset({"IT"}), ("22060",))
    m = method({}, postcode_patterns=("22060",))
    result = export(m, campione)
    assert result.entries == ()
    assert [s.reason for s in result.skipped] == [engine.SKIP_AREA_NOT_OFFERED]


def test_a_mixed_zone_with_an_untreated_extra_vat_area_publishes_the_rest_not_the_area() -> None:
    campione = SpecialAreaSnap("cam", engine.EXTRA_VAT, frozenset({"IT"}), ("22060",))
    m = method({}, postcode_patterns=("22060", "20*"))
    result = export(m, campione)
    assert result.skipped == ()
    shown = [(e.price_net, e.postal_codes, e.not_deliverable_postal_codes) for e in result.entries]
    assert shown == [
        (D("10.00"), ("22060", "20*"), ("22060",)),
        (D("15.00"), ("22060", "20*"), ("22060",)),
    ]
    assert checkout_net(m, (campione,), "20100", "1") == D("10.00")
    assert not isinstance(quote_outcome(m, (campione,), "22060"), engine.Rates)


def test_a_province_only_area_without_a_treatment_skips_the_country() -> None:
    result = export(method({}), BY_PROVINCE)
    assert result.entries == ()
    assert [s.reason for s in result.skipped] == [engine.SKIP_AREA_PROVINCE]


def test_a_zero_surcharge_changes_nothing_unless_it_adds_days() -> None:
    zero = AreaTreatment(engine.SURCHARGE, engine.FIXED)
    same = export(method({"isl": zero}), ISLAND)
    assert [(e.price_net, e.area_code) for e in same.entries] == [
        (D("10.00"), ""),
        (D("15.00"), ""),
    ]
    slower = AreaTreatment(engine.SURCHARGE, engine.FIXED, extra_days=3)
    result = export(method({"isl": slower}), ISLAND)
    island = [e for e in result.entries if e.area_code == "isl"]
    assert [(e.price_net, e.min_transit_days, e.max_transit_days) for e in island] == [
        (D("10.00"), 5, 8),
        (D("15.00"), 5, 8),
    ]


def test_a_priced_area_under_a_quote_area_that_wins_at_checkout_is_skipped() -> None:
    # `ovl` is remote, `isl` an island: the island wins on 08100..08199, and it is a quote.
    m = method({"isl": QUOTE_ONLY, "ovl": PERCENT})
    result = export(m, ISLAND, OVERLAP)
    assert result.entries == ()
    assert [(s.reason, s.country) for s in result.skipped] == [(engine.SKIP_AREA_OVERLAP, "IT")]
    assert quote_outcome(m, (ISLAND, OVERLAP), "08150") is not None
    assert not isinstance(quote_outcome(m, (ISLAND, OVERLAP), "08100"), engine.Rates)
    assert not isinstance(quote_outcome(m, (ISLAND, OVERLAP), "08150"), engine.Rates)


def test_a_priced_area_over_a_default_quote_area_is_skipped() -> None:
    result = export(method({"ovl": PERCENT}), ISLAND, OVERLAP)
    assert result.entries == ()
    assert [s.reason for s in result.skipped] == [engine.SKIP_AREA_OVERLAP]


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


def test_a_zone_inside_two_surcharged_areas_is_priced_like_the_area_checkout_picks() -> None:
    north = SpecialAreaSnap("a-north", engine.ISLAND, frozenset({"IT"}), ("07*",))
    other = AreaTreatment(engine.SURCHARGE, engine.FIXED, D("10.00"))
    m = method({"isl": FIXED, "a-north": other}, postcode_patterns=("07*",))
    areas = (ISLAND, north)
    entries = [e for e in export(m, *areas).entries if e.postal_codes == ("07*",)]
    assert entries
    # same kind: the lowest code (a-north, +10.00) wins at checkout, not the last one (isl, +7.00)
    assert checkout_net(m, areas, "07100", "1") == D("20.00")
    assert entries[0].price_net == D("20.00")
    assert export(m, *reversed(areas)) == export(m, *areas)


def test_a_priced_area_that_partly_overlaps_the_zone_skips_the_country() -> None:
    narrow = SpecialAreaSnap("a-narrow", engine.ISLAND, frozenset({"IT"}), ("07100",))
    m = method({"isl": FIXED, "a-narrow": PERCENT}, postcode_patterns=("07100", "07200"))
    result = export(m, ISLAND, narrow)
    assert result.entries == ()
    assert [s.reason for s in result.skipped] == [engine.SKIP_AREA_OVERLAP]


def test_an_area_the_zone_never_reaches_never_drops_the_country() -> None:
    m = method({"isl": PER_KG}, postcode_patterns=("00*",))
    result = export(m, ISLAND)
    assert result.skipped == ()
    assert [(e.price_net, e.area_code) for e in result.entries] == [
        (D("10.00"), ""),
        (D("15.00"), ""),
    ]


def test_a_zone_prefix_shorter_than_a_range_area_takes_the_surcharge_of_the_area() -> None:
    sicily = SpecialAreaSnap("it-sicily", engine.ISLAND, frozenset({"IT"}), ("90000..98999",))
    plus_five = AreaTreatment(engine.SURCHARGE, engine.FIXED, D("5.00"))
    one = (BandSnap(D("0"), D("30"), D("10.00")),)
    m = method({"it-sicily": plus_five}, bands=one, postcode_patterns=("91*",))
    entries = [e for e in export(m, sicily).entries if e.postal_codes == ("91*",)]
    assert checkout_net(m, (sicily,), "91100", "1") == D("15.00")
    assert [e.price_net for e in entries] == [D("15.00")] * 2  # one per weight, same band


def test_goods_at_the_threshold_ship_free_and_a_surcharged_area_charges_the_surcharge_alone() -> (
    None
):
    """Free shipping (SEO.3 review): once the goods' net value reaches the method's threshold,
    checkout charges 0.00, and in a surcharged area the surcharge on a base of 0.00. Every entry
    carries that price and the threshold, so the feed can show what checkout charges an item."""
    cases = ((FIXED, ("7.00", "7.00")), (PERCENT, ("0.00", "0.00")), (PER_KG, ("1.00", "6.00")))
    for treatment, island_free in cases:
        m = method({"isl": treatment})
        result = export(m, ISLAND)
        country = [e for e in result.entries if not e.area_code]
        island = [e for e in result.entries if e.area_code == "isl"]
        assert {e.goods_threshold for e in result.entries} == {D("100.00")}
        assert [e.price_net_free for e in country] == [D("0.00"), D("0.00")]
        assert [e.price_net_free for e in island] == [D(v) for v in island_free]
        for kg, plain, area in zip(("2", "12"), country, island, strict=True):
            assert checkout_net(m, (ISLAND,), "00100", kg, goods="100.00") == plain.price_net_free
            assert checkout_net(m, (ISLAND,), "00100", kg, goods="99.99") == plain.price_net
            assert checkout_net(m, (ISLAND,), "07100", kg, goods="100.00") == area.price_net_free
            assert checkout_net(m, (ISLAND,), "07100", kg, goods="99.99") == area.price_net


def test_a_method_without_a_threshold_has_no_free_price() -> None:
    m = replace(method({"isl": FIXED}), free_shipping_threshold=None)
    entries = export(m, ISLAND).entries
    assert {(e.goods_threshold, e.price_net_free) for e in entries} == {(None, None)}


def test_free_shipping_applies_from_the_threshold_on_the_gross_goods_like_checkout() -> None:
    assert engine.free_shipping_applies(D("100.00"), D("100.00"))
    assert not engine.free_shipping_applies(D("100.00"), D("99.99"))
    assert not engine.free_shipping_applies(None, D("1000.00"))
