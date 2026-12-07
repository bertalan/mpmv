"""SHP.11: `engine.merchant_shipping`, the shipping tables as Google Merchant `shipping` entries.
The feed carries no rate of its own: every price below comes from a method's bands."""

from decimal import Decimal

from apps.shipping import engine
from apps.shipping.engine import BandSnap, MethodSnap, ZoneSnap, merchant_shipping

D = Decimal
BANDS = (BandSnap(D("0"), D("5"), D("9.90")), BandSnap(D("5"), None, D("14.90"), D("1.10")))


def method(zone: ZoneSnap, **kwargs: object) -> MethodSnap:
    values: dict[str, object] = {
        "key": "std",
        "name": "Standard",
        "vendor_id": 7,
        "zone": zone,
        "carrier_code": "main",
        "bands": BANDS,
        "min_delivery_days": 2,
        "max_delivery_days": 5,
    }
    values.update(kwargs)
    return MethodSnap(**values)  # type: ignore[arg-type]


def zone(**kwargs: object) -> ZoneSnap:
    values: dict[str, object] = {"code": "z", "priority": 10, "countries": frozenset({"IT"})}
    values.update(kwargs)
    return ZoneSnap(**values)  # type: ignore[arg-type]


WEIGHTS = {7: (D("2"), D("10")), 3: (D("2"), D("10"))}  # a light and a heavy one


def export(
    *methods: MethodSnap, weights: dict[int, tuple[Decimal, ...]] | None = None
) -> engine.MerchantExport:
    return merchant_shipping(
        methods, currency="EUR", ship_from="IT", weights=WEIGHTS if weights is None else weights
    )


def test_one_entry_per_country_and_product_weight_with_the_price_of_its_band() -> None:
    result = export(method(zone(countries=frozenset({"IT", "FR"}))))
    assert [(e.country, e.weight_kg, e.max_weight_kg, e.price_net) for e in result.entries] == [
        ("FR", D("2.000"), D("5"), D("9.90")),
        ("FR", D("10.000"), None, D("16.00")),
        ("IT", D("2.000"), D("5"), D("9.90")),
        ("IT", D("10.000"), None, D("16.00")),
    ]
    first = result.entries[0]
    assert (first.currency, first.ship_from, first.vendor_id) == ("EUR", "IT", 7)
    assert (first.service, first.min_transit_days, first.max_transit_days) == ("std", 2, 5)
    assert all(isinstance(e.price_net, Decimal) for e in result.entries)


def test_group_countries_are_expanded() -> None:
    result = export(method(zone(countries=frozenset(), group_countries=frozenset({"DE", "AT"}))))
    assert {e.country for e in result.entries} == {"AT", "DE"}


def test_postcode_patterns_become_merchant_postal_code_groups() -> None:
    patterns = ("07*", "09100..09199", "07100", "FR:75*")
    result = export(method(zone(postcode_patterns=patterns)))
    assert {e.country for e in result.entries} == {"IT"}
    assert result.entries[0].postal_codes == ("07*", "09100-09199", "07100")


def test_a_qualified_pattern_keeps_only_its_own_country() -> None:
    z = zone(countries=frozenset({"PT", "ES"}), postcode_patterns=("PT:9000..9999",))
    result = export(method(z))
    assert {e.country for e in result.entries} == {"PT"}
    assert result.entries[0].postal_codes == ("9000-9999",)


def test_a_method_without_postcode_patterns_covers_the_whole_country() -> None:
    assert export(method(zone())).entries[0].postal_codes == ()


def test_the_free_shipping_threshold_is_carried_not_applied() -> None:
    result = export(method(zone(), free_shipping_threshold=D("120.00")))
    assert {e.free_above_net for e in result.entries} == {D("120.00")}
    assert result.entries[0].price_net == D("9.90")


def test_what_cannot_be_expressed_is_reported_never_silently_dropped() -> None:
    world = method(zone(code="w", countries=frozenset({"*"})), key="world")
    states = method(zone(code="s", states=("IT:SS",)), key="prov")
    off = method(zone(), key="off", carrier_active=False)
    bare = method(zone(), key="bare", bands=())
    result = export(world, states, off, bare)
    assert result.entries == ()
    assert {s.method_key: s.reason for s in result.skipped} == {
        "world": engine.SKIP_WORLD,
        "prov": engine.SKIP_PROVINCES,
        "off": engine.SKIP_CARRIER_INACTIVE,
        "bare": engine.SKIP_NO_BANDS,
    }


def test_a_light_product_in_a_wide_band_is_priced_like_checkout_not_at_the_band_top() -> None:
    wide = (BandSnap(D("0"), D("30"), D("12.81")),)
    result = export(method(zone(), bands=wide), weights={7: (D("0.350"),)})
    assert [(e.weight_kg, e.price_net) for e in result.entries] == [(D("0.350"), D("12.81"))]


def test_the_weight_a_product_has_is_the_key_of_the_entry_as_checkout_rounds_it() -> None:
    result = export(method(zone()), weights={7: (D("0.3504"), D("0.3496"), D("0.3500"))})
    assert [e.weight_kg for e in result.entries] == [D("0.350")]


def test_a_weight_no_band_prices_gets_no_entry_and_the_country_is_reported() -> None:
    capped = (BandSnap(D("0"), D("5"), D("9.90")),)
    for policy in ("", engine.QUOTE, engine.BLOCK):
        result = export(method(zone(), bands=capped, over_max_weight=policy))
        assert [e.weight_kg for e in result.entries] == [D("2.000")], policy
        assert [(s.reason, s.country) for s in result.skipped] == [
            (engine.SKIP_WEIGHT_NOT_PRICED, "IT")
        ], policy


def test_the_last_band_policy_prices_a_heavy_product_at_the_last_band_like_checkout() -> None:
    capped = (BandSnap(D("0"), D("5"), D("9.90")),)
    result = export(method(zone(), bands=capped, over_max_weight=engine.LAST_BAND))
    assert [(e.weight_kg, e.price_net) for e in result.entries] == [
        (D("2.000"), D("9.90")),
        (D("10.000"), D("9.90")),
    ]
    assert result.skipped == ()


def test_a_missing_or_zero_weight_is_not_priced() -> None:
    assert export(method(zone()), weights={7: (D("0"),)}).entries == ()
    assert export(method(zone()), weights={}).entries == ()


def test_the_export_is_stable_across_input_order() -> None:
    a, b = method(zone(code="a"), key="a"), method(zone(code="b"), key="b", vendor_id=3)
    assert export(a, b) == export(b, a)
